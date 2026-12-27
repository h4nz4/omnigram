//! An account whose chats are open: one connection that stays, everything asked over it, and what Telegram tells by itself.
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::pin::Pin;
use std::sync::{Arc, Mutex, MutexGuard};
use std::task::{Context, Poll};
use std::time::Duration;

use base64::Engine as _;
use base64::prelude::BASE64_STANDARD as B64;
use grammers_mtsender::{InvocationError, UpdatesConfiguration, UpdatesReceiver};
use grammers_session::types::{PeerAuth, PeerInfo, UpdateState, UpdatesState};
use grammers_tl_types::{RemoteCall, enums as e, functions as f, types as t};
use serde::Deserialize;
use serde_json::{Value, json};
use tokio::io::{AsyncRead, AsyncWriteExt, ReadBuf};
use tokio::sync::Semaphore;
use tokio::task::AbortHandle;

use crate::files;
use crate::rows::{Book, Spot, entities, key, pack, reactions, results, seen, until};
use crate::telegram::{Link, Trouble};

/// Telegram gives files in pieces of at most this size.
const PIECE: usize = 512 * 1024;
/// Files up to this size are kept on the disk; larger ones (videos) are streamed.
const KEEP: usize = 10 * 1024 * 1024;

/// Text with its formatting, as the page has it: `t` kind, `o` offset, `l` length, `v` value.
#[derive(Deserialize)]
pub struct Mark {
    t: String,
    o: i32,
    l: i32,
    v: Option<String>,
}

/// Everything the page can ask of an account's chats.
#[derive(Deserialize)]
#[serde(tag = "do", rename_all = "camelCase")]
pub enum Ask {
    Dialogs { archive: bool, date: i32, id: i32, peer: Option<String> },
    Dialog { peers: Vec<String> },
    Folders,
    /// From `id` back; `add` moves the window, -n shows n newer ones.
    History { peer: String, id: i32, add: i32, limit: i32 },
    Messages { peer: String, ids: Vec<i32> },
    Search { peer: String, q: String, only: String, id: i32 },
    SearchAll { q: String },
    Resolve { name: String },
    Contacts,
    Send { peer: String, text: String, marks: Vec<Mark>, reply: Option<i32>, silent: bool, at: Option<i32>, id: String },
    SendAgain { peer: String, file: String, reply: Option<i32>, id: String },
    Edit { peer: String, id: i32, text: String, marks: Vec<Mark> },
    Delete { peer: String, ids: Vec<i32>, all: bool },
    Forward { peer: String, ids: Vec<i32>, to: String, silent: bool, hide: bool },
    Read { peer: String, id: i32 },
    ReadMentions { peer: String },
    Heard { peer: String, ids: Vec<i32> },
    React { peer: String, id: i32, with: Vec<String> },
    Reactions,
    Pin { peer: String, id: i32, on: bool, silent: bool },
    PinChat { peer: String, on: bool },
    Mark { peer: String, on: bool },
    Mute { peer: String, until: i32 },
    Archive { peer: String, on: bool },
    Typing { peer: String, on: bool },
    Draft { peer: String, text: String, marks: Vec<Mark>, reply: Option<i32> },
    Info { peer: String },
    Members { peer: String, q: String, skip: i32 },
    Block { peer: String, on: bool },
    Leave { peer: String },
    DeleteChat { peer: String, all: bool, keep: bool },
    Join { peer: String },
    Invite { hash: String, join: bool },
    Press { peer: String, id: i32, data: String },
    Vote { peer: String, id: i32, with: Vec<String> },
    Stickers,
    StickerSet { id: String, hash: String },
    Gifs,
    Emoji { ids: Vec<String> },
    Link { peer: String, id: i32 },
    Comments { peer: String, id: i32 },
    Scheduled { peer: String },
    ScheduledNow { peer: String, ids: Vec<i32> },
    ScheduledDrop { peer: String, ids: Vec<i32> },
    Online { on: bool },
}

/// A file to send. The page knows it only by `file`; what the page measured (pictures, videos) comes along.
#[derive(Clone, Deserialize)]
pub struct Parcel {
    pub file: String,
    #[serde(default)]
    pub w: i32,
    #[serde(default)]
    pub h: i32,
    #[serde(default)]
    pub dur: f64,
    #[serde(default)]
    pub spoiler: bool,
    /// Recorded here just now.
    #[serde(default)]
    pub voice: bool,
    /// A round video message. It goes alone: Telegram knows neither albums of them nor a text with one.
    #[serde(default)]
    pub round: bool,
    /// How loud it is along the way, 0 to 31.
    #[serde(default)]
    pub bars: Vec<u8>,
}

#[derive(Deserialize)]
pub struct Shipment {
    pub peer: String,
    pub files: Vec<Parcel>,
    /// Pictures and videos as plain files, uncompressed.
    pub plain: bool,
    pub text: String,
    pub marks: Vec<Mark>,
    pub reply: Option<i32>,
    pub silent: bool,
    pub at: Option<i32>,
    /// Names this upload for `progress` and `cancel`.
    pub job: String,
}

/// A piece of a file, for the page's pictures and players.
pub struct Served {
    pub bytes: Vec<u8>,
    pub mime: String,
    pub start: usize,
    pub total: usize,
}

type Tell = Arc<dyn Fn(Vec<Value>) + Send + Sync>;
type Answer = Result<Value, Trouble>;
type Boxed<'a, T> = Pin<Box<dyn Future<Output = Result<T, Trouble>> + Send + 'a>>;

pub struct Live {
    pub link: Link,
    book: Arc<Mutex<Book>>,
    cache: PathBuf,
    tell: Tell,
    pieces: Semaphore,
    /// One download at a time for each file, so two pictures of it ask once.
    fetching: Mutex<HashMap<String, Arc<tokio::sync::Mutex<()>>>>,
    jobs: Mutex<HashMap<String, AbortHandle>>,
    listener: Mutex<Option<AbortHandle>>,
}

fn random() -> i64 {
    getrandom::u64().expect("the system gives random numbers") as i64
}

fn numbers(ids: &[String]) -> Vec<i64> {
    ids.iter().filter_map(|id| id.parse().ok()).collect()
}

fn bytes(text: &str) -> Vec<u8> {
    B64.decode(text).unwrap_or_default()
}

fn user(peer: &e::InputPeer) -> Result<e::InputUser, Trouble> {
    match peer {
        e::InputPeer::PeerSelf => Ok(e::InputUser::UserSelf),
        e::InputPeer::User(p) => Ok(t::InputUser { user_id: p.user_id, access_hash: p.access_hash }.into()),
        e::InputPeer::UserFromMessage(p) => Ok(t::InputUserFromMessage { peer: p.peer.clone(), msg_id: p.msg_id, user_id: p.user_id }.into()),
        _ => Err("That isn't a person.".to_string().into()),
    }
}

fn channel(peer: &e::InputPeer) -> Option<e::InputChannel> {
    match peer {
        e::InputPeer::Channel(p) => Some(t::InputChannel { channel_id: p.channel_id, access_hash: p.access_hash }.into()),
        _ => None,
    }
}

fn dialog(peer: e::InputPeer) -> e::InputDialogPeer {
    t::InputDialogPeer { peer }.into()
}

fn reply_to(id: Option<i32>) -> Option<e::InputReplyTo> {
    id.map(|reply_to_msg_id| {
        t::InputReplyToMessage {
            reply_to_msg_id, top_msg_id: None, reply_to_peer_id: None, quote_text: None, quote_entities: None, quote_offset: None,
            monoforum_peer_id: None, todo_item_id: None, poll_option: None, quote_rich: None,
        }.into()
    })
}

fn filter(name: &str) -> e::MessagesFilter {
    use e::MessagesFilter as F;
    match name {
        "media" => F::InputMessagesFilterPhotoVideo,
        "files" => F::InputMessagesFilterDocument,
        "links" => F::InputMessagesFilterUrl,
        "music" => F::InputMessagesFilterMusic,
        "voice" => F::InputMessagesFilterRoundVoice,
        "gifs" => F::InputMessagesFilterGif,
        "pinned" => F::InputMessagesFilterPinned,
        "mentions" => F::InputMessagesFilterMyMentions,
        _ => F::InputMessagesFilterEmpty,
    }
}

/// What kind of file it is, by its name. Only these kinds are ever shown inside the window.
pub fn mime(path: &Path) -> &'static str {
    match path.extension().and_then(|x| x.to_str()).unwrap_or("").to_lowercase().as_str() {
        "jpg" | "jpeg" => "image/jpeg",
        "png" => "image/png",
        "webp" => "image/webp",
        "gif" => "image/gif",
        "mp4" | "m4v" => "video/mp4",
        "webm" => "video/webm",
        "mov" => "video/quicktime",
        "mp3" => "audio/mpeg",
        "m4a" => "audio/mp4",
        "ogg" | "oga" | "opus" => "audio/ogg",
        "flac" => "audio/flac",
        "wav" => "audio/x-wav",
        "pdf" => "application/pdf",
        "zip" => "application/zip",
        "txt" => "text/plain",
        _ => "application/octet-stream",
    }
}

/// Counts what goes out, for the progress bar.
struct Counted<R> {
    inner: R,
    seen: usize,
    tell: Box<dyn Fn(usize) + Send + Sync>,
}

impl<R: AsyncRead + Unpin> AsyncRead for Counted<R> {
    fn poll_read(mut self: Pin<&mut Self>, cx: &mut Context<'_>, buf: &mut ReadBuf<'_>) -> Poll<std::io::Result<()>> {
        let before = buf.filled().len();
        let answer = Pin::new(&mut self.inner).poll_read(cx, buf);
        let (old, new) = (self.seen, self.seen + buf.filled().len() - before);
        self.seen = new;
        if old / PIECE != new / PIECE {
            (self.tell)(new);
        }
        answer
    }
}

/// Everything in an answer that brings people along.
macro_rules! meet {
    ($live:expr, $answer:expr) => {
        $live.book().meet(&$answer.users, &$answer.chats)
    };
}

impl Live {
    /// `book` is what the account knew before a new connection. `link` is up and Telegram knows the login. From here on it listens.
    pub async fn start(link: Link, me: i64, book: Arc<Mutex<Book>>, cache: PathBuf, tell: impl Fn(Vec<Value>) + Send + Sync + 'static) -> Result<Arc<Live>, String> {
        let updates = link.updates().ok_or("This connection is already in use.")?;
        // Where the account's news stand now. The library asks for this only when the session knows who "self" is, which one
        // in memory never does; without it, it takes everything Telegram sends by itself for out of order and drops it.
        let e::updates::State::State(now) = link.within(link.client.invoke(&f::updates::GetState {})).await.map_err(|t| t.why)?.map_err(|e| link.trouble(e).why)?;
        let now = UpdatesState { pts: now.pts, qts: now.qts, date: now.date, seq: now.seq, channels: vec![] };
        link.session.set_update_state(UpdateState::All(now)).await.map_err(|e| e.to_string())?;
        let mut stream = UpdatesReceiver::create(link.handle.clone(), link.session.clone(), updates, UpdatesConfiguration { catch_up: true }).await.map_err(|e| e.to_string())?;
        book.lock().unwrap().me = me;
        let live = Arc::new(Live {
            link, cache, tell: Arc::new(tell), book, pieces: Semaphore::new(6),
            fetching: Mutex::default(), jobs: Mutex::default(), listener: Mutex::default(),
        });
        let weak = Arc::downgrade(&live);
        let listener = tokio::spawn(async move {
            let mut wait = 1;
            loop {
                let answer = stream.next().await;
                let Some(live) = weak.upgrade() else { return };
                match answer {
                    Ok((updates, users, chats)) => {
                        if wait > 1 {
                            wait = 1;
                            (live.tell)(vec![json!({ "k": "connection", "up": true })]);
                        }
                        live.remember(&chats).await;
                        live.hear(updates.into_iter().map(|(u, _)| u).collect(), &users, &chats);
                    }
                    Err(error) => {
                        let trouble = live.link.trouble(error);
                        (live.tell)(vec![json!({ "k": "connection", "up": false, "out": trouble.out, "why": trouble.why })]);
                        if trouble.out || !live.link.alive() {
                            return;
                        }
                        drop(live);
                        tokio::time::sleep(Duration::from_secs(wait)).await;
                        wait = (wait * 2).min(60);
                    }
                }
            }
        });
        *live.listener.lock().unwrap() = Some(listener.abort_handle());
        Ok(live)
    }

    /// Closes the connection now, whoever still holds on to this.
    pub fn stop(&self) {
        for job in self.jobs.lock().unwrap().values() {
            job.abort();
        }
        if let Some(listener) = self.listener.lock().unwrap().take() {
            listener.abort();
        }
        self.link.stop();
    }

    fn book(&self) -> MutexGuard<'_, Book> {
        self.book.lock().unwrap()
    }

    fn peer(&self, key: &str) -> Result<e::InputPeer, Trouble> {
        self.book().input(key).map_err(Trouble::from)
    }

    /// The update stream needs a channel's hash to ask what it missed there.
    async fn remember(&self, chats: &[e::Chat]) {
        for c in chats {
            if let e::Chat::Channel(t::Channel { id, access_hash: Some(hash), min: false, .. }) = c {
                let _ = self.link.session.cache_peer(PeerInfo::Channel { id: *id, auth: Some(PeerAuth::from_hash(*hash)), kind: None }).await;
            }
        }
    }

    // ---- asking -------------------------------------------------------------------------------------------------------

    /// Waits out a short wait Telegram asks for, and tries once more when the connection had died unnoticed. Asking
    /// twice is harmless: messages carry a random number Telegram accepts once, the rest sets a state.
    /// Boxed, because the types of Telegram's answers are so large that a few dozen of them overflow the stack.
    fn ask<'a, R: RemoteCall + Sync>(&'a self, request: &'a R) -> Boxed<'a, R::Return>
    where
        R::Return: Send,
    {
        Box::pin(self.ask_now(request))
    }

    async fn ask_now<R: RemoteCall>(&self, request: &R) -> Result<R::Return, Trouble> {
        let mut again = true;
        loop {
            match self.link.within(self.link.client.invoke(request)).await? {
                Ok(answer) => return Ok(answer),
                Err(InvocationError::Rpc(e)) if again && e.name == "FLOOD_WAIT" && e.value.is_some_and(|s| s <= 10) => {
                    tokio::time::sleep(Duration::from_secs(e.value.unwrap_or(1).into())).await;
                }
                Err(InvocationError::Io(_) | InvocationError::Dropped(_) | InvocationError::Transport(_)) if again && self.link.alive() => {}
                Err(e) => return Err(self.link.trouble(e)),
            }
            again = false;
        }
    }

    /// Everything the page asks comes through here. The answer brings along the people the page doesn't know yet.
    pub async fn answer(self: &Arc<Self>, ask: Ask) -> Answer {
        let mut answer = Box::pin(self.dispatch(ask)).await?;
        if !answer.is_object() {
            answer = json!({ "is": answer });
        }
        answer["peers"] = self.book().news().into();
        Ok(answer)
    }

    async fn dispatch(self: &Arc<Self>, ask: Ask) -> Answer {
        const DONE: Answer = Ok(Value::Null);
        match ask {
            Ask::Dialogs { archive, date, id, peer } => {
                let offset_peer = peer.map_or(Ok(e::InputPeer::Empty), |p| self.peer(&p))?;
                let request = f::messages::GetDialogs { exclude_pinned: false, folder_id: Some(archive.into()), offset_date: date, offset_id: id, offset_peer, limit: 100, hash: 0 };
                use e::messages::Dialogs as D;
                let (dialogs, messages, users, chats, all) = match self.ask(&request).await? {
                    D::Dialogs(d) => (d.dialogs, d.messages, d.users, d.chats, true),
                    D::Slice(d) => { let end = d.dialogs.is_empty(); (d.dialogs, d.messages, d.users, d.chats, end) }
                    D::NotModified(_) => (vec![], vec![], vec![], vec![], true),
                };
                self.remember(&chats).await;
                let mut book = self.book();
                book.meet(&users, &chats);
                Ok(json!({ "dialogs": book.dialogs(&dialogs, &messages), "end": all }))
            }
            Ask::Dialog { peers } => {
                let peers: Vec<_> = peers.iter().filter_map(|p| self.peer(p).ok()).map(dialog).collect();
                if peers.is_empty() { return Ok(json!({ "dialogs": [] })) }
                let e::messages::PeerDialogs::Dialogs(d) = self.ask(&f::messages::GetPeerDialogs { peers }).await?;
                self.remember(&d.chats).await;
                let mut book = self.book();
                book.meet(&d.users, &d.chats);
                Ok(json!({ "dialogs": book.dialogs(&d.dialogs, &d.messages) }))
            }
            Ask::Folders => {
                let e::messages::DialogFilters::Filters(d) = self.ask(&f::messages::GetDialogFilters {}).await?;
                let ids = |all: &[e::InputPeer]| all.iter().filter_map(|p| match p {
                    e::InputPeer::PeerSelf => Some(format!("u{}", self.book().me)),
                    e::InputPeer::User(p) => Some(format!("u{}", p.user_id)),
                    e::InputPeer::Chat(p) => Some(format!("g{}", p.chat_id)),
                    e::InputPeer::Channel(p) => Some(format!("c{}", p.channel_id)),
                    _ => None,
                }).collect::<Vec<_>>();
                let title = |x: &e::TextWithEntities| { let e::TextWithEntities::Entities(x) = x; x.text.clone() };
                Ok(d.filters.iter().filter_map(|x| match x {
                    e::DialogFilter::Default => None,
                    e::DialogFilter::Filter(x) => Some(json!({
                        "id": x.id, "name": title(&x.title), "emoji": x.emoticon, "pinned": ids(&x.pinned_peers), "with": ids(&x.include_peers), "without": ids(&x.exclude_peers),
                        "contacts": x.contacts, "others": x.non_contacts, "groups": x.groups, "channels": x.broadcasts, "bots": x.bots,
                        "noMuted": x.exclude_muted, "noRead": x.exclude_read, "noArchived": x.exclude_archived,
                    })),
                    e::DialogFilter::Chatlist(x) => Some(json!({ "id": x.id, "name": title(&x.title), "emoji": x.emoticon, "pinned": ids(&x.pinned_peers), "with": ids(&x.include_peers), "without": [] })),
                }).collect())
            }
            Ask::History { peer, id, add, limit } => {
                let request = f::messages::GetHistory { peer: self.peer(&peer)?, offset_id: id, offset_date: 0, add_offset: add, limit: limit.clamp(1, 100), max_id: 0, min_id: 0, hash: 0 };
                self.page(self.ask(&request).await?).await
            }
            Ask::Messages { peer, ids } => self.page(self.fetch(&peer, &ids).await?).await,
            Ask::Search { peer, q, only, id } => {
                let request = f::messages::Search {
                    peer: self.peer(&peer)?, q, from_id: None, saved_peer_id: None, saved_reaction: None, top_msg_id: None, filter: filter(&only), min_date: 0, max_date: 0,
                    offset_id: id, add_offset: 0, limit: 50, max_id: 0, min_id: 0, hash: 0,
                };
                self.page(self.ask(&request).await?).await
            }
            Ask::SearchAll { q } => {
                let chats = f::contacts::Search { broadcasts: false, bots: false, q: q.clone(), limit: 20 };
                let messages = f::messages::SearchGlobal {
                    broadcasts_only: false, groups_only: false, users_only: false, folder_id: None, community: None, q, filter: filter(""), min_date: 0, max_date: 0,
                    offset_rate: 0, offset_peer: e::InputPeer::Empty, offset_id: 0, limit: 30,
                };
                let (found, messages) = tokio::join!(self.ask(&chats), self.ask(&messages));
                let e::contacts::Found::Found(found) = found?;
                self.remember(&found.chats).await;
                meet!(self, found);
                let mut answer = self.page(messages?).await?;
                answer["mine"] = found.my_results.iter().map(key).collect();
                answer["public"] = found.results.iter().map(key).collect();
                Ok(answer)
            }
            Ask::Resolve { name } => {
                let e::contacts::ResolvedPeer::Peer(r) = self.ask(&f::contacts::ResolveUsername { username: name, referer: None }).await?;
                self.remember(&r.chats).await;
                meet!(self, r);
                Ok(key(&r.peer).into())
            }
            Ask::Contacts => {
                let e::contacts::Contacts::Contacts(c) = self.ask(&f::contacts::GetContacts { hash: 0 }).await? else { return Ok(json!([])) };
                self.book().meet(&c.users, &[]);
                Ok(c.contacts.iter().map(|e::Contact::Contact(c)| format!("u{}", c.user_id)).collect())
            }
            Ask::Send { peer, text, marks, reply, silent, at, id } => {
                let request = f::messages::SendMessage {
                    no_webpage: false, silent, background: false, clear_draft: true, noforwards: false, update_stickersets_order: false, invert_media: false, allow_paid_floodskip: false,
                    peer: self.peer(&peer)?, reply_to: reply_to(reply), message: text.clone(), random_id: id.parse().unwrap_or_else(|_| random()), reply_markup: None, entities: self.marks(&marks),
                    schedule_date: at, schedule_repeat_period: None, send_as: None, quick_reply_shortcut: None, effect: None, allow_paid_stars: None, suggested_post: None, rich_message: None,
                };
                let entities_sent = request.entities.clone();
                match self.ask(&request).await? {
                    // The short answer has only what the page can't know.
                    e::Updates::UpdateShortSentMessage(s) => {
                        let mut book = self.book();
                        let from = Some((peer.clone(), s.id));
                        let media = s.media.as_ref().map(|m| book.media(m, &from));
                        Ok(json!({ "messages": [{
                            "id": s.id, "peer": peer, "from": format!("u{}", book.me), "out": true, "date": s.date, "text": text, "media": media, "reply": reply.map(|id| json!({ "id": id })),
                            "marks": entities(&s.entities.or(entities_sent)), "silent": silent,
                        }] }))
                    }
                    updates => self.sent(updates).await,
                }
            }
            Ask::SendAgain { peer, file, reply, id } => {
                let document = self.book().again(&file).ok_or_else(|| "Omnigram lost sight of this file. Open the list again.".to_string())?;
                let media = t::InputMediaDocument { spoiler: false, id: document, video_cover: None, video_timestamp: None, ttl_seconds: None, query: None }.into();
                self.ship(&peer, media, String::new(), None, reply, false, None, id.parse().unwrap_or_else(|_| random())).await
            }
            Ask::Edit { peer, id, text, marks } => {
                let request = f::messages::EditMessage {
                    no_webpage: false, invert_media: false, peer: self.peer(&peer)?, id, message: Some(text), media: None, reply_markup: None, entities: Some(self.marks(&marks).unwrap_or_default()),
                    schedule_date: None, schedule_repeat_period: None, quick_reply_shortcut_id: None, rich_message: None,
                };
                self.sent(self.ask(&request).await?).await
            }
            Ask::Delete { peer, ids, all } => {
                match channel(&self.peer(&peer)?) {
                    Some(channel) => { self.ask(&f::channels::DeleteMessages { channel, id: ids }).await?; }
                    None => { self.ask(&f::messages::DeleteMessages { revoke: all, id: ids }).await?; }
                }
                DONE
            }
            Ask::Forward { peer, ids, to, silent, hide } => {
                let request = f::messages::ForwardMessages {
                    silent, background: false, with_my_score: false, drop_author: hide, drop_media_captions: false, noforwards: false, allow_paid_floodskip: false, from_ephemeral: false,
                    from_peer: self.peer(&peer)?, random_id: ids.iter().map(|_| random()).collect(), id: ids, to_peer: self.peer(&to)?, top_msg_id: None, reply_to: None, schedule_date: None,
                    schedule_repeat_period: None, send_as: None, quick_reply_shortcut: None, effect: None, video_timestamp: None, allow_paid_stars: None, suggested_post: None,
                };
                self.sent(self.ask(&request).await?).await
            }
            Ask::Read { peer, id } => {
                let input = self.peer(&peer)?;
                match channel(&input) {
                    Some(channel) => { self.ask(&f::channels::ReadHistory { channel, max_id: id }).await?; }
                    None => { self.ask(&f::messages::ReadHistory { peer: input, max_id: id }).await?; }
                }
                DONE
            }
            Ask::ReadMentions { peer } => { self.ask(&f::messages::ReadMentions { peer: self.peer(&peer)?, top_msg_id: None }).await?; DONE }
            Ask::Heard { peer, ids } => {
                match channel(&self.peer(&peer)?) {
                    Some(channel) => { self.ask(&f::channels::ReadMessageContents { channel, id: ids }).await?; }
                    None => { self.ask(&f::messages::ReadMessageContents { id: ids }).await?; }
                }
                DONE
            }
            Ask::React { peer, id, with } => {
                let reaction = with.into_iter().map(|r| match r.strip_prefix("doc:").and_then(|d| d.parse().ok()) {
                    Some(document_id) => t::ReactionCustomEmoji { document_id }.into(),
                    None => t::ReactionEmoji { emoticon: r }.into(),
                }).collect();
                self.sent(self.ask(&f::messages::SendReaction { big: false, add_to_recent: true, peer: self.peer(&peer)?, msg_id: id, reaction: Some(reaction) }).await?).await
            }
            Ask::Reactions => {
                let e::messages::AvailableReactions::Reactions(r) = self.ask(&f::messages::GetAvailableReactions { hash: 0 }).await? else { return Ok(json!([])) };
                Ok(r.reactions.iter().filter(|e::AvailableReaction::Reaction(r)| !r.inactive && !r.premium).map(|e::AvailableReaction::Reaction(r)| r.reaction.clone()).collect())
            }
            Ask::Pin { peer, id, on, silent } => {
                self.sent(self.ask(&f::messages::UpdatePinnedMessage { silent, unpin: !on, pm_oneside: false, peer: self.peer(&peer)?, id }).await?).await
            }
            Ask::PinChat { peer, on } => { self.ask(&f::messages::ToggleDialogPin { pinned: on, peer: dialog(self.peer(&peer)?) }).await?; DONE }
            Ask::Mark { peer, on } => { self.ask(&f::messages::MarkDialogUnread { unread: on, parent_peer: None, peer: dialog(self.peer(&peer)?) }).await?; DONE }
            Ask::Mute { peer, until } => {
                let settings = t::InputPeerNotifySettings { show_previews: None, silent: None, mute_until: Some(until), sound: None, stories_muted: None, stories_hide_sender: None, stories_sound: None }.into();
                self.ask(&f::account::UpdateNotifySettings { peer: t::InputNotifyPeer { peer: self.peer(&peer)? }.into(), settings }).await?;
                DONE
            }
            Ask::Archive { peer, on } => {
                let folder = t::InputFolderPeer { peer: self.peer(&peer)?, folder_id: on.into() }.into();
                self.ask(&f::folders::EditPeerFolders { folder_peers: vec![folder] }).await?;
                DONE
            }
            Ask::Typing { peer, on } => {
                let action = if on { e::SendMessageAction::SendMessageTypingAction } else { e::SendMessageAction::SendMessageCancelAction };
                self.ask(&f::messages::SetTyping { peer: self.peer(&peer)?, top_msg_id: None, action }).await?;
                DONE
            }
            Ask::Draft { peer, text, marks, reply } => {
                let request = f::messages::SaveDraft {
                    no_webpage: false, invert_media: false, reply_to: reply_to(reply), peer: self.peer(&peer)?, message: text, entities: self.marks(&marks), media: None, effect: None,
                    suggested_post: None, rich_message: None,
                };
                self.ask(&request).await?;
                DONE
            }
            Ask::Info { peer } => self.info(&peer).await,
            Ask::Members { peer, q, skip } => self.members(&peer, q, skip).await,
            Ask::Block { peer, on } => {
                let id = self.peer(&peer)?;
                if on { self.ask(&f::contacts::Block { my_stories_from: false, id }).await?; } else { self.ask(&f::contacts::Unblock { my_stories_from: false, id }).await?; }
                DONE
            }
            Ask::Leave { peer } => {
                match channel(&self.peer(&peer)?) {
                    Some(channel) => { self.ask(&f::channels::LeaveChannel { channel }).await?; }
                    None => {
                        let chat_id = peer[1..].parse().unwrap_or(0);
                        self.ask(&f::messages::DeleteChatUser { revoke_history: false, chat_id, user_id: e::InputUser::UserSelf }).await?;
                    }
                }
                DONE
            }
            Ask::DeleteChat { peer, all, keep } => {
                let input = self.peer(&peer)?;
                if let Some(channel) = channel(&input) {
                    self.ask(&f::channels::DeleteHistory { for_everyone: false, channel, max_id: 0 }).await?;
                    return DONE;
                }
                // Telegram deletes a long history in several goes.
                for _ in 0..100 {
                    let e::messages::AffectedHistory::History(left) =
                        self.ask(&f::messages::DeleteHistory { just_clear: keep, revoke: all, peer: input.clone(), max_id: 0, min_date: None, max_date: None }).await?;
                    if left.offset <= 0 { break }
                }
                DONE
            }
            Ask::Join { peer } => {
                let channel = channel(&self.peer(&peer)?).ok_or_else(|| "This group can only be joined with an invite link.".to_string())?;
                self.joined(self.ask(&f::channels::JoinChannel { channel }).await?).await
            }
            Ask::Invite { hash, join: true } => self.joined(self.ask(&f::messages::ImportChatInvite { hash }).await?).await,
            Ask::Invite { hash, join: false } => {
                let chat = match self.ask(&f::messages::CheckChatInvite { hash }).await? {
                    e::ChatInvite::Already(c) => c.chat,
                    e::ChatInvite::Peek(c) => c.chat,
                    e::ChatInvite::Invite(i) => return Ok(json!({ "name": i.title, "about": i.about, "members": i.participants_count, "asks": i.request_needed, "channel": i.broadcast })),
                };
                self.remember(std::slice::from_ref(&chat)).await;
                self.book().meet(&[], std::slice::from_ref(&chat));
                Ok(json!({ "peer": match &chat { e::Chat::Chat(c) => format!("g{}", c.id), other => format!("c{}", other.id()) } }))
            }
            Ask::Press { peer, id, data } => {
                let request = f::messages::GetBotCallbackAnswer { game: false, peer: self.peer(&peer)?, msg_id: id, data: Some(bytes(&data)), password: None };
                // Asked once only: a button pressed twice may do its thing twice.
                match self.link.within(self.link.client.invoke(&request)).await? {
                    Ok(e::messages::BotCallbackAnswer::Answer(a)) => Ok(json!({ "alert": a.alert, "text": a.message, "url": a.url })),
                    Err(InvocationError::Rpc(e)) if e.name == "BOT_RESPONSE_TIMEOUT" => Err("The bot didn't answer.".to_string().into()),
                    Err(e) => Err(self.link.trouble(e)),
                }
            }
            Ask::Vote { peer, id, with } => {
                self.sent(self.ask(&f::messages::SendVote { peer: self.peer(&peer)?, msg_id: id, options: with.iter().map(|o| bytes(o)).collect() }).await?).await
            }
            Ask::Stickers => {
                let (recent, liked, sets) = (f::messages::GetRecentStickers { attached: false, hash: 0 }, f::messages::GetFavedStickers { hash: 0 }, f::messages::GetAllStickers { hash: 0 });
                let (recent, liked, sets) = tokio::join!(self.ask(&recent), self.ask(&liked), self.ask(&sets));
                let mut book = self.book();
                let mut rows = |all: Vec<e::Document>| all.iter().filter_map(|d| book.document(d, &None)).collect::<Value>();
                let recent = if let e::messages::RecentStickers::Stickers(r) = recent? { rows(r.stickers) } else { json!([]) };
                let liked = if let e::messages::FavedStickers::Stickers(r) = liked? { rows(r.stickers) } else { json!([]) };
                let sets = if let e::messages::AllStickers::Stickers(s) = sets? {
                    s.sets.iter().map(|e::StickerSet::Set(s)| json!({ "id": s.id.to_string(), "hash": s.access_hash.to_string(), "name": s.title, "n": s.count })).collect()
                } else { json!([]) };
                Ok(json!({ "recent": recent, "liked": liked, "sets": sets }))
            }
            Ask::StickerSet { id, hash } => {
                let stickerset = t::InputStickerSetId { id: id.parse().unwrap_or(0), access_hash: hash.parse().unwrap_or(0) }.into();
                let e::messages::StickerSet::Set(s) = self.ask(&f::messages::GetStickerSet { stickerset, hash: 0 }).await? else { return Ok(json!([])) };
                let mut book = self.book();
                Ok(s.documents.iter().filter_map(|d| book.document(d, &None)).collect())
            }
            Ask::Gifs => {
                let e::messages::SavedGifs::Gifs(g) = self.ask(&f::messages::GetSavedGifs { hash: 0 }).await? else { return Ok(json!([])) };
                let mut book = self.book();
                Ok(g.gifs.iter().filter_map(|d| book.document(d, &None)).collect())
            }
            Ask::Emoji { ids } => {
                let all = self.ask(&f::messages::GetCustomEmojiDocuments { document_id: numbers(&ids) }).await?;
                let mut book = self.book();
                Ok(all.iter().filter_map(|d| book.document(d, &None)).collect())
            }
            Ask::Link { peer, id } => {
                let channel = channel(&self.peer(&peer)?).ok_or_else(|| "Messages here have no link.".to_string())?;
                let e::ExportedMessageLink::Link(l) = self.ask(&f::channels::ExportMessageLink { grouped: false, thread: false, channel, id }).await?;
                Ok(l.link.into())
            }
            Ask::Comments { peer, id } => {
                let e::messages::DiscussionMessage::Message(d) = self.ask(&f::messages::GetDiscussionMessage { peer: self.peer(&peer)?, msg_id: id }).await?;
                self.remember(&d.chats).await;
                let mut book = self.book();
                book.meet(&d.users, &d.chats);
                Ok(json!({ "messages": book.messages(&d.messages) }))
            }
            Ask::Scheduled { peer } => self.page(self.ask(&f::messages::GetScheduledHistory { peer: self.peer(&peer)?, hash: 0 }).await?).await,
            Ask::ScheduledNow { peer, ids } => self.sent(self.ask(&f::messages::SendScheduledMessages { peer: self.peer(&peer)?, id: ids }).await?).await,
            Ask::ScheduledDrop { peer, ids } => self.sent(self.ask(&f::messages::DeleteScheduledMessages { peer: self.peer(&peer)?, id: ids }).await?).await,
            Ask::Online { on } => { self.ask(&f::account::UpdateStatus { offline: !on }).await?; DONE }
        }
    }

    async fn fetch(&self, peer: &str, ids: &[i32]) -> Result<e::messages::Messages, Trouble> {
        let id = ids.iter().map(|&id| t::InputMessageId { id }.into()).collect();
        match channel(&self.peer(peer)?) {
            Some(channel) => self.ask(&f::channels::GetMessages { channel, id }).await,
            None => self.ask(&f::messages::GetMessages { id }).await,
        }
    }

    async fn page(&self, answer: e::messages::Messages) -> Answer {
        use e::messages::Messages as M;
        let (messages, users, chats, count) = match answer {
            M::Messages(m) => { let n = m.messages.len() as i32; (m.messages, m.users, m.chats, n) }
            M::Slice(m) => (m.messages, m.users, m.chats, m.count),
            M::ChannelMessages(m) => (m.messages, m.users, m.chats, m.count),
            M::NotModified(_) => return Ok(json!({ "messages": [], "count": 0 })),
        };
        self.remember(&chats).await;
        let mut book = self.book();
        book.meet(&users, &chats);
        Ok(json!({ "messages": book.messages(&messages), "count": count }))
    }

    /// What a request changed: the messages in it for whoever asked, the rest as news for the page.
    async fn sent(&self, updates: e::Updates) -> Answer {
        let (updates, users, chats) = match updates {
            e::Updates::Updates(u) => (u.updates, u.users, u.chats),
            e::Updates::Combined(u) => (u.updates, u.users, u.chats),
            e::Updates::UpdateShort(u) => (vec![u.update], vec![], vec![]),
            _ => return Ok(json!({ "messages": [] })),
        };
        self.remember(&chats).await;
        let mut book = self.book();
        book.meet(&users, &chats);
        let mut messages = vec![];
        for u in &updates {
            let m = match u {
                e::Update::NewMessage(u) => &u.message,
                e::Update::NewChannelMessage(u) => &u.message,
                e::Update::NewScheduledMessage(u) => &u.message,
                e::Update::EditMessage(u) => &u.message,
                e::Update::EditChannelMessage(u) => &u.message,
                _ => continue,
            };
            messages.extend(book.message(m));
        }
        drop(book);
        self.hear(updates, &[], &[]);
        Ok(json!({ "messages": messages }))
    }

    async fn joined(&self, answer: e::messages::ChatInviteJoinResult) -> Answer {
        let e::messages::ChatInviteJoinResult::Ok(ok) = answer else { return Err("This group asks new members to prove themselves in the Telegram app first.".to_string().into()) };
        let peer = match &ok.updates {
            e::Updates::Updates(u) => u.chats.first().map(|c| match c { e::Chat::Chat(c) => format!("g{}", c.id), other => format!("c{}", other.id()) }),
            _ => None,
        };
        self.sent(ok.updates).await?;
        Ok(json!({ "peer": peer }))
    }

    fn marks(&self, marks: &[Mark]) -> Option<Vec<e::MessageEntity>> {
        let book = self.book();
        let all: Vec<e::MessageEntity> = marks.iter().filter_map(|m| {
            let (offset, length, value) = (m.o, m.l, m.v.clone().unwrap_or_default());
            Some(match m.t.as_str() {
                "bold" => t::MessageEntityBold { offset, length }.into(),
                "italic" => t::MessageEntityItalic { offset, length }.into(),
                "under" => t::MessageEntityUnderline { offset, length }.into(),
                "strike" => t::MessageEntityStrike { offset, length }.into(),
                "code" => t::MessageEntityCode { offset, length }.into(),
                "pre" => t::MessageEntityPre { offset, length, language: value }.into(),
                "spoiler" => t::MessageEntitySpoiler { offset, length }.into(),
                "quote" => t::MessageEntityBlockquote { collapsed: false, offset, length }.into(),
                "link" => t::MessageEntityTextUrl { offset, length, url: value }.into(),
                "person" => t::InputMessageEntityMentionName { offset, length, user_id: user(&book.input(&value).ok()?).ok()? }.into(),
                "emoji" => t::MessageEntityCustomEmoji { offset, length, document_id: value.parse().ok()? }.into(),
                _ => return None, // links, mentions and the like Telegram finds by itself
            })
        }).collect();
        (!all.is_empty()).then_some(all)
    }

    async fn info(&self, peer: &str) -> Answer {
        let input = self.peer(peer)?;
        let link = |i: &Option<e::ExportedChatInvite>| match i { Some(e::ExportedChatInvite::ChatInviteExported(i)) => Some(i.link.clone()), _ => None };
        let commands = |all: &[e::BotInfo]| all.iter().flat_map(|e::BotInfo::Info(b)| b.commands.iter().flatten().map(|e::BotCommand::Command(c)| json!({ "name": c.command, "text": c.description })).collect::<Vec<_>>()).collect::<Value>();
        let allowed = |r: &Option<e::ChatReactions>| match r {
            Some(e::ChatReactions::All(_)) => Value::Null,
            Some(e::ChatReactions::Some(r)) => r.reactions.iter().filter_map(|r| if let e::Reaction::Emoji(r) = r { Some(r.emoticon.clone()) } else { None }).collect(),
            _ => json!([]),
        };
        let full = match (&input, channel(&input)) {
            (_, Some(channel)) => self.ask(&f::channels::GetFullChannel { channel }).await?,
            (e::InputPeer::Chat(c), _) => self.ask(&f::messages::GetFullChat { chat_id: c.chat_id }).await?,
            _ => {
                let e::users::UserFull::Full(full) = self.ask(&f::users::GetFullUser { id: user(&input)? }).await?;
                meet!(self, full);
                let e::UserFull::Full(u) = full.full_user;
                return Ok(json!({
                    "about": u.about, "blocked": u.blocked, "common": u.common_chats_count, "pinned": u.pinned_msg_id, "scheduled": u.has_scheduled, "canPin": u.can_pin_message,
                    "commands": u.bot_info.as_ref().map(|b| commands(std::slice::from_ref(b))), "paid": u.send_paid_messages_stars,
                }));
            }
        };
        let e::messages::ChatFull::Full(full) = full;
        self.remember(&full.chats).await;
        meet!(self, full);
        Ok(match full.full_chat {
            e::ChatFull::Full(c) => json!({
                "about": c.about, "members": if let e::ChatParticipants::Participants(p) = &c.participants { Some(p.participants.len()) } else { None }, "seeMembers": true,
                "link": link(&c.exported_invite), "pinned": c.pinned_msg_id, "scheduled": c.has_scheduled, "reactions": allowed(&c.available_reactions),
                "commands": c.bot_info.as_deref().map(commands),
            }),
            e::ChatFull::ChannelFull(c) => json!({
                "about": c.about, "members": c.participants_count, "online": c.online_count, "seeMembers": c.can_view_participants, "link": link(&c.exported_invite), "pinned": c.pinned_msg_id,
                "linked": c.linked_chat_id.map(|id| format!("c{id}")), "slow": c.slowmode_seconds, "scheduled": c.has_scheduled, "reactions": allowed(&c.available_reactions),
                "commands": commands(&c.bot_info),
            }),
            e::ChatFull::CommunityFull(_) => json!({}),
        })
    }

    async fn members(&self, peer: &str, q: String, skip: i32) -> Answer {
        let input = self.peer(peer)?;
        if let Some(channel) = channel(&input) {
            use e::ChannelParticipant as P;
            let filter = if q.is_empty() { e::ChannelParticipantsFilter::ChannelParticipantsRecent } else { t::ChannelParticipantsSearch { q }.into() };
            let e::channels::ChannelParticipants::Participants(p) = self.ask(&f::channels::GetParticipants { channel, filter, offset: skip, limit: 100, hash: 0 }).await? else { return Ok(json!([])) };
            meet!(self, p);
            return Ok(json!({ "count": p.count, "members": p.participants.iter().filter_map(|p| Some(match p {
                P::Participant(p) => json!({ "id": format!("u{}", p.user_id) }),
                P::ParticipantSelf(p) => json!({ "id": format!("u{}", p.user_id) }),
                P::Creator(p) => json!({ "id": format!("u{}", p.user_id), "role": p.rank.clone().unwrap_or("owner".into()) }),
                P::Admin(p) => json!({ "id": format!("u{}", p.user_id), "role": p.rank.clone().unwrap_or("admin".into()) }),
                _ => return None,
            })).collect::<Value>() }));
        }
        let e::InputPeer::Chat(c) = &input else { return Ok(json!({ "count": 0, "members": [] })) };
        let e::messages::ChatFull::Full(full) = self.ask(&f::messages::GetFullChat { chat_id: c.chat_id }).await?;
        meet!(self, full);
        let e::ChatFull::Full(t::ChatFull { participants: e::ChatParticipants::Participants(p), .. }) = full.full_chat else { return Ok(json!({ "count": 0, "members": [] })) };
        let all: Vec<Value> = p.participants.iter().map(|p| match p {
            e::ChatParticipant::Participant(p) => json!({ "id": format!("u{}", p.user_id) }),
            e::ChatParticipant::Creator(p) => json!({ "id": format!("u{}", p.user_id), "role": "owner" }),
            e::ChatParticipant::Admin(p) => json!({ "id": format!("u{}", p.user_id), "role": "admin" }),
        }).collect();
        Ok(json!({ "count": all.len(), "members": all }))
    }

    // ---- what Telegram tells by itself ---------------------------------------------------------------------------------

    fn hear(&self, updates: Vec<e::Update>, users: &[e::User], chats: &[e::Chat]) {
        use e::Update as U;
        let mut book = self.book();
        book.meet(users, chats);
        let mut news = vec![];
        for u in &updates {
            let event = match u {
                U::NewMessage(u) => book.message(&u.message).map(|m| json!({ "k": "message", "m": m })),
                U::NewChannelMessage(u) => book.message(&u.message).map(|m| json!({ "k": "message", "m": m })),
                U::EditMessage(u) => book.message(&u.message).map(|m| json!({ "k": "edited", "m": m })),
                U::EditChannelMessage(u) => book.message(&u.message).map(|m| json!({ "k": "edited", "m": m })),
                U::DeleteMessages(u) => Some(json!({ "k": "deleted", "ids": u.messages })),
                U::DeleteChannelMessages(u) => Some(json!({ "k": "deleted", "peer": format!("c{}", u.channel_id), "ids": u.messages })),
                U::ReadHistoryInbox(u) => Some(json!({ "k": "readIn", "peer": key(&u.peer), "id": u.max_id, "left": u.still_unread_count })),
                U::ReadChannelInbox(u) => Some(json!({ "k": "readIn", "peer": format!("c{}", u.channel_id), "id": u.max_id, "left": u.still_unread_count })),
                U::ReadHistoryOutbox(u) => Some(json!({ "k": "readOut", "peer": key(&u.peer), "id": u.max_id })),
                U::ReadChannelOutbox(u) => Some(json!({ "k": "readOut", "peer": format!("c{}", u.channel_id), "id": u.max_id })),
                U::UserTyping(u) => Some(typing(format!("u{}", u.user_id), format!("u{}", u.user_id), &u.action)),
                U::ChatUserTyping(u) => Some(typing(format!("g{}", u.chat_id), key(&u.from_id), &u.action)),
                U::ChannelUserTyping(u) => Some(typing(format!("c{}", u.channel_id), key(&u.from_id), &u.action)),
                U::UserStatus(u) => Some(json!({ "k": "seen", "peer": format!("u{}", u.user_id), "seen": seen(&Some(u.status.clone())) })),
                U::NotifySettings(t::UpdateNotifySettings { peer: e::NotifyPeer::Peer(p), notify_settings }) => Some(json!({ "k": "mute", "peer": key(&p.peer), "until": until(notify_settings) })),
                U::DialogPinned(t::UpdateDialogPinned { peer: e::DialogPeer::Peer(p), pinned, .. }) => Some(json!({ "k": "pin", "peer": key(&p.peer), "on": pinned })),
                U::DialogUnreadMark(t::UpdateDialogUnreadMark { peer: e::DialogPeer::Peer(p), unread, .. }) => Some(json!({ "k": "marked", "peer": key(&p.peer), "on": unread })),
                U::PinnedDialogs(_) => Some(json!({ "k": "again" })),
                U::FolderPeers(u) => {
                    news.extend(u.folder_peers.iter().map(|e::FolderPeer::Peer(p)| json!({ "k": "archive", "peer": key(&p.peer), "on": p.folder_id == 1 })));
                    None
                }
                U::DraftMessage(u) => Some(json!({ "k": "draft", "peer": key(&u.peer), "draft": book.draft(&u.draft) })),
                U::DialogFilter(_) | U::DialogFilterOrder(_) | U::DialogFilters => Some(json!({ "k": "folders" })),
                U::MessageReactions(u) => Some(json!({ "k": "reactions", "peer": key(&u.peer), "id": u.msg_id, "reactions": reactions(&u.reactions) })),
                U::MessagePoll(u) => Some(json!({ "k": "poll", "id": u.poll_id.to_string(), "poll": results(u.poll.as_ref(), &u.results) })),
                U::PinnedMessages(u) => Some(json!({ "k": "pinned", "peer": key(&u.peer), "ids": u.messages, "on": u.pinned })),
                U::PinnedChannelMessages(u) => Some(json!({ "k": "pinned", "peer": format!("c{}", u.channel_id), "ids": u.messages, "on": u.pinned })),
                U::ChannelMessageViews(u) => Some(json!({ "k": "views", "peer": format!("c{}", u.channel_id), "id": u.id, "views": u.views })),
                U::ReadMessagesContents(u) => Some(json!({ "k": "heard", "ids": u.messages })),
                U::ChannelReadMessagesContents(u) => Some(json!({ "k": "heard", "peer": format!("c{}", u.channel_id), "ids": u.messages })),
                U::NewScheduledMessage(u) => book.message(&u.message).map(|m| json!({ "k": "scheduled", "peer": m["peer"] })),
                U::DeleteScheduledMessages(u) => Some(json!({ "k": "scheduled", "peer": key(&u.peer) })),
                U::Channel(u) => Some(json!({ "k": "chat", "peer": format!("c{}", u.channel_id) })),
                U::Chat(u) => Some(json!({ "k": "chat", "peer": format!("g{}", u.chat_id) })),
                U::ChannelTooLong(u) => Some(json!({ "k": "chat", "peer": format!("c{}", u.channel_id) })),
                U::WebPage(t::UpdateWebPage { webpage, .. }) | U::ChannelWebPage(t::UpdateChannelWebPage { webpage, .. }) => {
                    let media = t::MessageMediaWebPage { force_large_media: false, force_small_media: false, manual: false, safe: false, webpage: webpage.clone() }.into();
                    Some(book.media(&media, &None)).filter(|m| !m.is_null()).map(|m| json!({ "k": "page", "media": m }))
                }
                _ => None,
            };
            news.extend(event);
        }
        let people = book.news();
        drop(book);
        if !people.is_empty() {
            news.insert(0, json!({ "k": "peers", "peers": people }));
        }
        if !news.is_empty() {
            (self.tell)(news);
        }
    }

    // ---- files --------------------------------------------------------------------------------------------------------

    /// Small files come from the disk once they are there. Of a large one only the asked piece is fetched.
    pub async fn serve(&self, file: &str, start: Option<usize>) -> Result<Served, String> {
        let spot = self.book().files.get(file).cloned().ok_or("Omnigram doesn't know this file.")?;
        let total = spot.size.unwrap_or(0);
        if total > KEEP {
            let from = start.unwrap_or(0).min(total - 1);
            let _slot = self.pieces.acquire().await;
            let mut piece = self.piece(file, from / PIECE).await?;
            let bytes = piece.split_off((from % PIECE).min(piece.len()));
            return Ok(Served { bytes, mime: spot.mime, start: from, total });
        }
        let path = self.cache.join(file);
        let one = Arc::clone(self.fetching.lock().unwrap().entry(file.into()).or_default());
        let bytes = {
            let _mine = one.lock().await;
            match tokio::fs::read(&path).await {
                Ok(bytes) => bytes,
                Err(_) => {
                    let _slot = self.pieces.acquire().await;
                    let mut bytes = vec![];
                    loop {
                        let piece = self.piece(file, bytes.len() / PIECE).await?;
                        bytes.extend(&piece);
                        if piece.len() < PIECE || total > 0 && bytes.len() >= total || bytes.len() > KEEP { break }
                    }
                    // Without the copy it still works, only slower next time.
                    let _ = files::folder(&self.cache).and_then(|()| files::write_bytes(&path, &bytes));
                    bytes
                }
            }
        };
        self.fetching.lock().unwrap().remove(file);
        let total = bytes.len();
        let from = start.unwrap_or(0).min(total);
        Ok(Served { bytes: bytes[from..].to_vec(), mime: spot.mime, start: from, total })
    }

    async fn piece(&self, file: &str, number: usize) -> Result<Vec<u8>, String> {
        let mut again = true;
        loop {
            let spot = self.book().files.get(file).cloned().ok_or("Omnigram doesn't know this file.")?;
            let mut download = self.link.client.iter_download(&spot).skip_chunks(number as i32);
            match self.link.within(download.next()).await.map_err(|t| t.why)? {
                Ok(bytes) => return Ok(bytes.unwrap_or_default()),
                // The address is only good for a while. The message it came with has a new one.
                Err(InvocationError::Rpc(e)) if again && e.name.starts_with("FILE_REFERENCE") => {
                    let Spot { from: Some((peer, id)), .. } = &spot else { return Err("This file's address is too old. Open it again.".into()) };
                    let answer = self.fetch(peer, &[*id]).await.map_err(|t| t.why)?;
                    self.page(answer).await.map_err(|t| t.why)?;
                }
                Err(InvocationError::Rpc(e)) if again && e.name == "FLOOD_WAIT" && e.value.is_some_and(|s| s <= 30) => {
                    tokio::time::sleep(Duration::from_secs(e.value.unwrap_or(1).into())).await;
                }
                Err(InvocationError::Io(_) | InvocationError::Dropped(_)) if again && self.link.alive() => {}
                Err(e) => return Err(self.link.trouble(e).why),
            }
            again = false;
        }
    }

    /// Runs an upload or a download that the page can watch and cancel by its name.
    pub async fn job<T: Send + 'static>(self: &Arc<Self>, name: &str, work: impl Future<Output = Result<T, String>> + Send + 'static) -> Result<T, String> {
        let task = tokio::spawn(work);
        self.jobs.lock().unwrap().insert(name.into(), task.abort_handle());
        let answer = task.await;
        self.jobs.lock().unwrap().remove(name);
        answer.unwrap_or_else(|e| Err(if e.is_cancelled() { "Cancelled".into() } else { crate::BROKEN.into() }))
    }

    pub fn cancel(&self, name: &str) {
        if let Some(job) = self.jobs.lock().unwrap().remove(name) {
            job.abort();
        }
    }

    fn progress(&self, job: &str, done: usize, total: usize) {
        (self.tell)(vec![json!({ "k": "progress", "job": job, "done": done, "total": total })]);
    }

    /// Saves a file for the user, under a name that is free.
    pub async fn save(&self, file: &str, folder: &Path, job: &str) -> Result<PathBuf, String> {
        let spot = self.book().files.get(file).cloned().ok_or("Omnigram doesn't know this file.")?;
        let failed = |e: std::io::Error| format!("The file couldn't be saved: {e}");
        tokio::fs::create_dir_all(folder).await.map_err(failed)?;
        let (path, out) = files::free(folder, &spot.name).map_err(failed)?;
        let work = async {
            let mut out = tokio::fs::File::from_std(out);
            let total = spot.size.unwrap_or(0);
            let mut done = 0;
            loop {
                // Four at once: through a proxy most of the time goes into waiting for the answer.
                let next = async |n: usize| if n == 0 || done + n * PIECE < total { self.piece(file, done / PIECE + n).await } else { Ok(vec![]) };
                let (a, b, c, d) = tokio::join!(next(0), next(1), next(2), next(3));
                let pieces = [a?, b?, c?, d?];
                let whole = pieces.iter().all(|p| p.len() == PIECE);
                for piece in pieces {
                    out.write_all(&piece).await.map_err(failed)?;
                    done += piece.len();
                }
                self.progress(job, done, total);
                if !whole || done >= total { break }
            }
            out.flush().await.map_err(failed)?;
            if done < total { return Err("Telegram gave only a part of the file. Try again.".to_string()) }
            Ok(())
        };
        // Also when it is cancelled: half a file must not look like a whole one.
        let mut guard = files::Unfinished(Some(path.clone()));
        work.await?;
        guard.0 = None;
        files::from_the_internet(&path);
        Ok(path)
    }

    /// `paths` belongs to `shipment.files`, one for one.
    pub async fn send_files(&self, shipment: Shipment, paths: Vec<PathBuf>) -> Result<Value, String> {
        let Shipment { peer, files, plain, text, marks, reply, silent, at, job } = shipment;
        let entities = self.marks(&marks);
        let total: u64 = paths.iter().filter_map(|p| p.metadata().ok()).map(|m| m.len()).sum();
        let (mut before, mut media, mut looks) = (0, vec![], vec![]);
        for (parcel, path) in files.iter().zip(&paths) {
            let kind = mime(path);
            let size = path.metadata().map_err(|e| format!("{} can't be read: {e}", path.display()))?.len() as usize;
            let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
            let input = tokio::fs::File::open(path).await.map_err(|e| format!("{name} can't be read: {e}"))?;
            let (tell, watched, all) = (Arc::clone(&self.tell), job.clone(), total as usize);
            let start = before;
            let mut input = Counted { inner: input, seen: 0, tell: Box::new(move |n| tell(vec![json!({ "k": "progress", "job": watched, "done": start + n, "total": all })])) };
            let uploaded = self.link.client.upload_stream(&mut input, size, name.clone()).await.map_err(|e| format!("{name} couldn't be sent: {e}"))?;
            before += size;
            let photo = !plain && size <= KEEP && matches!(kind, "image/jpeg" | "image/png" | "image/webp");
            let video = !plain && kind.starts_with("video/") && parcel.w > 0;
            looks.push(photo || video);
            media.push(if photo {
                t::InputMediaUploadedPhoto { spoiler: parcel.spoiler, live_photo: false, file: uploaded.raw, stickers: None, ttl_seconds: None, video: None }.into()
            } else {
                let round = video && parcel.round;
                let mut attributes = if round { vec![] } else { vec![t::DocumentAttributeFilename { file_name: name }.into()] };
                if video {
                    attributes.push(t::DocumentAttributeVideo { round_message: round, supports_streaming: kind == "video/mp4", nosound: false, duration: parcel.dur, w: parcel.w, h: parcel.h, preload_prefix_size: None, video_start_ts: None, video_codec: None }.into());
                } else if kind.starts_with("audio/") {
                    attributes.push(t::DocumentAttributeAudio { voice: parcel.voice, duration: parcel.dur.round() as i32, title: None, performer: None, waveform: (!parcel.bars.is_empty()).then(|| pack(&parcel.bars)) }.into());
                }
                t::InputMediaUploadedDocument {
                    nosound_video: false, force_file: plain, spoiler: video && parcel.spoiler, file: uploaded.raw, thumb: None, mime_type: kind.into(), attributes, stickers: None, video_cover: None,
                    video_timestamp: None, ttl_seconds: None,
                }.into()
            });
        }
        // Pictures and videos go together as one album, plain files as another. The text belongs to the last one.
        let mut sent = vec![];
        let mut groups: Vec<(bool, Vec<e::InputMedia>)> = vec![];
        for (look, m) in looks.into_iter().zip(media) {
            match groups.last_mut() {
                Some((l, g)) if *l == look && g.len() < 10 => g.push(m),
                _ => groups.push((look, vec![m])),
            }
        }
        let count = groups.len();
        for (i, (_, mut group)) in groups.into_iter().enumerate() {
            let last = i + 1 == count;
            let (text, entities, reply) = (if last { text.clone() } else { String::new() }, if last { entities.clone() } else { None }, if i == 0 { reply } else { None });
            let answer = if group.len() == 1 {
                self.ship(&peer, group.remove(0), text, entities, reply, silent, at, random()).await
            } else {
                self.album(&peer, group, text, entities, reply, silent, at).await
            }.map_err(|t| t.why)?;
            sent.extend(answer["messages"].as_array().cloned().unwrap_or_default());
        }
        let peers = self.book().news();
        Ok(json!({ "messages": sent, "peers": peers }))
    }

    #[allow(clippy::too_many_arguments)]
    async fn ship(&self, peer: &str, media: e::InputMedia, message: String, entities: Option<Vec<e::MessageEntity>>, reply: Option<i32>, silent: bool, at: Option<i32>, random_id: i64) -> Answer {
        let request = f::messages::SendMedia {
            silent, background: false, clear_draft: true, noforwards: false, update_stickersets_order: false, invert_media: false, allow_paid_floodskip: false, peer: self.peer(peer)?,
            reply_to: reply_to(reply), media, message, random_id, reply_markup: None, entities, schedule_date: at, schedule_repeat_period: None, send_as: None, quick_reply_shortcut: None,
            effect: None, allow_paid_stars: None, suggested_post: None,
        };
        self.sent(self.ask(&request).await?).await
    }

    #[allow(clippy::too_many_arguments)]
    async fn album(&self, peer: &str, group: Vec<e::InputMedia>, text: String, entities: Option<Vec<e::MessageEntity>>, reply: Option<i32>, silent: bool, at: Option<i32>) -> Answer {
        let to = self.peer(peer)?;
        let (mut multi, last) = (vec![], group.len() - 1);
        for (i, media) in group.into_iter().enumerate() {
            // An album takes only what Telegram already has.
            let media = match self.ask(&f::messages::UploadMedia { business_connection_id: None, peer: to.clone(), media }).await? {
                e::MessageMedia::Photo(t::MessageMediaPhoto { photo: Some(e::Photo::Photo(p)), spoiler, .. }) => {
                    let id = t::InputPhoto { id: p.id, access_hash: p.access_hash, file_reference: p.file_reference }.into();
                    t::InputMediaPhoto { spoiler, live_photo: false, id, ttl_seconds: None, video: None }.into()
                }
                e::MessageMedia::Document(t::MessageMediaDocument { document: Some(e::Document::Document(d)), spoiler, .. }) => {
                    let id = t::InputDocument { id: d.id, access_hash: d.access_hash, file_reference: d.file_reference }.into();
                    t::InputMediaDocument { spoiler, id, video_cover: None, video_timestamp: None, ttl_seconds: None, query: None }.into()
                }
                _ => return Err("Telegram didn't take one of the files.".to_string().into()),
            };
            let (message, entities) = if i == last { (text.clone(), entities.clone()) } else { (String::new(), None) };
            multi.push(t::InputSingleMedia { media, random_id: random(), message, entities }.into());
        }
        let request = f::messages::SendMultiMedia {
            silent, background: false, clear_draft: true, noforwards: false, update_stickersets_order: false, invert_media: false, allow_paid_floodskip: false, peer: to,
            reply_to: reply_to(reply), multi_media: multi, schedule_date: at, send_as: None, quick_reply_shortcut: None, effect: None, allow_paid_stars: None,
        };
        self.sent(self.ask(&request).await?).await
    }
}

fn typing(peer: String, who: String, action: &e::SendMessageAction) -> Value {
    use e::SendMessageAction as A;
    let what = match action {
        A::SendMessageCancelAction => "",
        A::SendMessageRecordAudioAction | A::SendMessageUploadAudioAction(_) => "recording a voice message",
        A::SendMessageRecordVideoAction | A::SendMessageUploadVideoAction(_) => "sending a video",
        A::SendMessageRecordRoundAction | A::SendMessageUploadRoundAction(_) => "recording a video message",
        A::SendMessageUploadPhotoAction(_) => "sending a photo",
        A::SendMessageUploadDocumentAction(_) => "sending a file",
        A::SendMessageChooseStickerAction => "choosing a sticker",
        A::SendMessageGamePlayAction => "playing a game",
        _ => "typing",
    };
    json!({ "k": "typing", "peer": peer, "who": who, "what": what })
}
