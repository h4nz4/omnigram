//! One connection to Telegram, and what is asked over it.
use std::sync::{Arc, Mutex};
use std::time::Duration;

use grammers_client::client::{LoginToken, PasswordToken};
use grammers_client::peer::User;
use grammers_client::{Client, SignInError};
use grammers_mtproto::mtp::DeserializeError;
use grammers_mtproto::transport::Error::BadStatus;
use grammers_mtsender::{ConnectionParams, InvocationError, NoRetries, SenderPool, SenderPoolHandle};
use grammers_session::storages::{ErasedSession, MemorySession};
use grammers_session::updates::UpdatesLike;
use serde::{Deserialize, Serialize};
use tokio::sync::mpsc::Receiver;
use tokio::task::AbortHandle;

use crate::login::Login;
use crate::proxy::{Proxy, Relay};

/// A proxy can accept a connection and pass nothing on, and the library would then wait forever.
const PATIENCE: Duration = Duration::from_secs(25);

/// Which app Telegram sees. The default is Telegram Desktop's published pair, as AyuGram uses; Settings can replace it
/// with one from my.telegram.org.
#[derive(Clone, Serialize, Deserialize)]
pub struct Api {
    pub id: i32,
    pub hash: String,
}

pub struct Person {
    pub user_id: i64,
    pub name: String,
    pub username: String,
    pub phone: String,
}

impl From<User> for Person {
    fn from(user: User) -> Self {
        Person {
            user_id: user.id().bare_id().unwrap_or(0),
            name: user.full_name(),
            username: user.username().unwrap_or_default().into(),
            phone: user.phone().unwrap_or_default().into(),
        }
    }
}

impl Default for Api {
    fn default() -> Self {
        Api { id: 2040, hash: "b18441a1ff607e10a989891a5462e627".into() }
    }
}

/// Why it didn't work, in words for the user. `out` = Telegram ended this login, so trying again can't help.
#[derive(Debug)]
pub struct Trouble {
    pub out: bool,
    pub why: String,
}

impl From<String> for Trouble {
    fn from(why: String) -> Self {
        Trouble { out: false, why }
    }
}

#[allow(clippy::large_enum_variant)] // one of these exists at a time
pub enum Step {
    In(Person, Login),
    /// It has a second password. The hint is the one its owner wrote.
    Password(String),
}

/// Dropping it closes the connection.
pub struct Link {
    pub client: Client,
    pub handle: SenderPoolHandle,
    pub session: Arc<ErasedSession>,
    updates: Mutex<Option<Receiver<UpdatesLike>>>,
    relay: Option<Relay>,
    runner: AbortHandle,
}

impl Drop for Link {
    fn drop(&mut self) {
        self.stop();
    }
}

impl Link {
    /// `proxy: None` connects from this computer's own address. Only `Engine::route` may decide that.
    ///
    /// The login is a copy in memory: the library replaces a key Telegram doesn't know with a new, empty one, and the
    /// saved login must survive that.
    pub async fn open(api: &Api, login: Option<&Login>, proxy: Option<Proxy>) -> Result<Link, String> {
        let relay = match proxy {
            Some(proxy) => Some(Relay::open(proxy).await.map_err(|e| format!("Omnigram couldn't use the proxy: {e}"))?),
            None => None,
        };
        let session = Arc::new(MemorySession::from(login.map(Login::session).unwrap_or_default()));
        let params = ConnectionParams {
            app_version: env!("CARGO_PKG_VERSION").into(),
            proxy_url: relay.as_ref().map(|r| r.url.clone()),
            retry_policy: Box::new(NoRetries),
            ..Default::default()
        };
        let SenderPool { runner, handle, updates } = SenderPool::with_configuration(session, api.id, params);
        let (thin, session) = (handle.thin.clone(), Arc::clone(&handle.session));
        let client = Client::new(handle);
        Ok(Link { client, handle: thin, session, updates: Mutex::new(Some(updates)), relay, runner: tokio::spawn(runner.run()).abort_handle() })
    }

    pub fn stop(&self) {
        self.runner.abort();
    }

    /// The library's side can end by itself, when it panics.
    pub fn alive(&self) -> bool {
        !self.runner.is_finished()
    }

    /// What Telegram sends by itself, for the one who listens.
    pub fn updates(&self) -> Option<Receiver<UpdatesLike>> {
        self.updates.lock().unwrap().take()
    }

    pub async fn within<T>(&self, work: impl Future<Output = T>) -> Result<T, Trouble> {
        tokio::time::timeout(PATIENCE, work).await.map_err(|_| {
            let maybe = if self.relay.is_some() { " The proxy may not be passing anything on." } else { "" };
            format!("Telegram didn't answer within {} seconds.{maybe}", PATIENCE.as_secs()).into()
        })
    }

    pub fn trouble(&self, error: InvocationError) -> Trouble {
        use InvocationError::{Deserialize, Rpc, Transport};
        match error {
            Rpc(rpc) => return explain(rpc.code, &rpc.name, rpc.value),
            // Telegram's servers say 404 for a key they don't know, in two wrappings (seen live).
            Transport(BadStatus { status: 404 }) | Deserialize(DeserializeError::Transport(BadStatus { status: 404 })) => {
                return explain(401, "AUTH_KEY_UNREGISTERED", None);
            }
            _ => {}
        }
        match self.relay.as_ref().and_then(Relay::problem) {
            Some(why) => why.into(),
            None if self.relay.is_some() => "The connection through the proxy broke off.".to_string().into(),
            None => "Telegram can't be reached. Check your internet connection.".to_string().into(),
        }
    }

    pub async fn me(&self) -> Result<Person, Trouble> {
        self.within(self.client.get_me()).await?.map(Person::from).map_err(|e| self.trouble(e))
    }

    /// Where Telegram places this connection, as two letters; empty if it doesn't say. None = nothing came back, so the
    /// connection is of no use. Needs no login.
    pub async fn country(&self) -> Option<String> {
        let ask = grammers_tl_types::functions::help::GetNearestDc {};
        match self.within(self.client.invoke(&ask)).await.ok()? {
            Ok(grammers_tl_types::enums::NearestDc::Dc(dc)) => Some(dc.country.to_uppercase()).filter(|c| c.len() == 2 && c.is_ascii()).or(Some(String::new())),
            Err(InvocationError::Rpc(_)) => Some(String::new()),
            Err(_) => None,
        }
    }

    pub async fn send_code(&self, api: &Api, phone: &str) -> Result<LoginToken, Trouble> {
        self.within(self.client.request_login_code(phone, &api.hash)).await?.map_err(|e| self.trouble(e))
    }

    pub async fn sign_in(&self, token: &LoginToken, code: &str, password: &mut Option<PasswordToken>) -> Result<Step, Trouble> {
        let answer = self.within(self.client.sign_in(token, code)).await?;
        self.step(answer, password)
    }

    pub async fn check_password(&self, given: &str, password: &mut Option<PasswordToken>) -> Result<Step, Trouble> {
        let token = password.take().ok_or_else(|| "Start the login again.".to_string())?;
        let answer = self.within(self.client.check_password(token, given.as_bytes())).await?;
        self.step(answer, password)
    }

    fn step(&self, answer: Result<User, SignInError>, password: &mut Option<PasswordToken>) -> Result<Step, Trouble> {
        match answer {
            Ok(user) => {
                let login = self.login().ok_or_else(|| "Telegram's answer makes no sense.".to_string())?;
                Ok(Step::In(user.into(), login))
            }
            Err(SignInError::PasswordRequired(token)) => {
                let hint = token.hint().unwrap_or_default().to_string();
                *password = Some(token);
                Ok(Step::Password(hint))
            }
            Err(SignInError::InvalidPassword(token)) => {
                *password = Some(token);
                Err("That password isn't right.".to_string().into())
            }
            Err(SignInError::InvalidCode) => Err("That code is wrong or too old.".to_string().into()),
            Err(SignInError::SignUpRequired) => Err("No Telegram account uses this number yet.".to_string().into()),
            Err(SignInError::Other(e)) => Err(self.trouble(e)),
        }
    }

    fn login(&self) -> Option<Login> {
        let dc = self.session.home_dc_id().ok()?;
        Some(Login { dc, key: self.session.dc_option(dc).ok()??.auth_key? })
    }

    /// Ends the login at Telegram, for one that couldn't be saved here.
    pub async fn sign_out(&self) {
        let _ = self.within(self.client.sign_out()).await;
    }
}

fn explain(code: i32, name: &str, value: Option<u32>) -> Trouble {
    let out = code == 401 || name == "AUTH_KEY_DUPLICATED";
    let why = match name {
        "AUTH_KEY_DUPLICATED" => "Telegram ended this login because it was used from two places at once.".into(),
        "USER_DEACTIVATED" | "USER_DEACTIVATED_BAN" => "Telegram closed this account.".into(),
        "SESSION_REVOKED" | "SESSION_EXPIRED" | "AUTH_KEY_UNREGISTERED" | "AUTH_KEY_INVALID" => "Telegram ended this login.".into(),
        "API_ID_INVALID" | "API_ID_PUBLISHED_FLOOD" => "Telegram doesn't accept the API ID and hash. Check them in Settings.".into(),
        "PHONE_NUMBER_INVALID" => "Telegram doesn't know this number. Write it with the country code.".into(),
        "PHONE_NUMBER_BANNED" => "Telegram has banned this number.".into(),
        "PHONE_NUMBER_FLOOD" | "PHONE_PASSWORD_FLOOD" => "Telegram got too many login attempts for this number. Try again tomorrow.".into(),
        "FLOOD_WAIT" | "FLOOD_PREMIUM_WAIT" => format!("Telegram asks you to wait {} before trying again.", span(value.unwrap_or(60))),
        "SLOWMODE_WAIT" => format!("This group is in slow mode. You can write again in {}.", span(value.unwrap_or(60))),
        "PEER_FLOOD" => "Telegram has limited this account: for now it can only write to people who wrote to it first.".into(),
        "CHAT_WRITE_FORBIDDEN" | "CHAT_SEND_PLAIN_FORBIDDEN" | "CHAT_GUEST_SEND_FORBIDDEN" => "This account may not write here.".into(),
        "CHAT_SEND_MEDIA_FORBIDDEN" | "CHAT_SEND_PHOTOS_FORBIDDEN" | "CHAT_SEND_VIDEOS_FORBIDDEN" | "CHAT_SEND_DOCS_FORBIDDEN" => "This group doesn't allow files like this.".into(),
        "CHAT_SEND_STICKERS_FORBIDDEN" | "CHAT_SEND_GIFS_FORBIDDEN" => "This group doesn't allow stickers and GIFs.".into(),
        "USER_BANNED_IN_CHANNEL" => "Telegram doesn't let this account write in public groups for now.".into(),
        "CHAT_ADMIN_REQUIRED" | "MESSAGE_AUTHOR_REQUIRED" | "MESSAGE_DELETE_FORBIDDEN" => "This account doesn't have the right to do that here.".into(),
        "CHANNEL_PRIVATE" | "CHAT_FORBIDDEN" => "This account can't see this chat any more.".into(),
        "USER_IS_BLOCKED" => "This person has blocked the account.".into(),
        "YOU_BLOCKED_USER" => "You blocked this person. Unblock them first.".into(),
        "USER_PRIVACY_RESTRICTED" | "PRIVACY_PREMIUM_REQUIRED" => "This person's privacy settings don't allow it.".into(),
        "ALLOW_PAYMENT_REQUIRED" => "This person asks for stars for each message. Omnigram can't pay them.".into(),
        "PREMIUM_ACCOUNT_REQUIRED" => "That needs Telegram Premium.".into(),
        "MESSAGE_NOT_MODIFIED" => "Nothing changed.".into(),
        "MESSAGE_EDIT_TIME_EXPIRED" => "This message is too old to edit.".into(),
        "MESSAGE_ID_INVALID" | "MSG_ID_INVALID" => "This message is gone.".into(),
        "MESSAGE_TOO_LONG" | "MEDIA_CAPTION_TOO_LONG" => "The text is too long.".into(),
        "REACTION_INVALID" | "REACTIONS_TOO_MANY" => "This reaction isn't possible here.".into(),
        "CHAT_FORWARDS_RESTRICTED" => "Messages from this chat can't be forwarded.".into(),
        "USERNAME_NOT_OCCUPIED" | "USERNAME_INVALID" => "Nobody uses this name on Telegram.".into(),
        "INVITE_HASH_EXPIRED" | "INVITE_HASH_INVALID" | "INVITE_HASH_EMPTY" => "This invite link doesn't work any more.".into(),
        "INVITE_REQUEST_SENT" => "Asked to join. An admin has to accept it.".into(),
        "CHANNELS_TOO_MUCH" => "This account is in too many groups and channels.".into(),
        "PINNED_DIALOGS_TOO_MUCH" => "No more chats can be pinned.".into(),
        "PHOTO_INVALID_DIMENSIONS" | "PHOTO_EXT_INVALID" | "IMAGE_PROCESS_FAILED" => "Telegram can't show this picture. Send it as a file.".into(),
        _ => format!("Telegram refused: {name} ({code})."),
    };
    Trouble { out, why }
}

fn span(seconds: u32) -> String {
    match seconds {
        0..120 => format!("{seconds} seconds"),
        120..7200 => format!("{} minutes", seconds.div_ceil(60)),
        _ => format!("{} hours", seconds.div_ceil(3600)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_lost_login_is_told_from_a_passing_problem() {
        assert!(explain(401, "AUTH_KEY_UNREGISTERED", None).out && explain(406, "AUTH_KEY_DUPLICATED", None).out);
        let wait = explain(420, "FLOOD_WAIT", Some(7200));
        assert!(!wait.out && wait.why.contains("2 hours"));
        assert!(explain(500, "SOMETHING_NEW", None).why.contains("SOMETHING_NEW"));
    }
}
