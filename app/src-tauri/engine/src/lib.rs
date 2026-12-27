//! Omnigram without its window: which accounts and proxies there are, and every connection to Telegram.
//!
//! Three rules hold here, whatever the page asks for:
//! - an account connects through its proxy, or from this computer's own address only if the user allowed that for it
//!   (`route`, the one way to a connection);
//! - an account has at most one connection at a time (`hold`; one whose chats are open keeps its own, `live`), because
//!   Telegram ends a login used from two places;
//! - logins, proxy passwords, codes and the API hash never leave for the page or an error text.
mod files;
mod live;
mod login;
mod proxy;
mod rows;
mod telegram;

use std::collections::{HashMap, HashSet};
use std::fs::File;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant};

use grammers_client::client::{LoginToken, PasswordToken};
use serde::{Deserialize, Serialize};
use tokio::sync::Semaphore;
use tokio::task::JoinSet;

pub use live::{Ask, Served, Shipment};
use live::Live;
use login::Login;
use proxy::{Kind, Proxy};
use rows::Book;
use telegram::{Api, Link, Person, Step, Trouble};

/// The Telegram server a proxy is tested against.
const TELEGRAM: (&str, u16) = ("149.154.167.51", 443);
/// The Telegram library panics on some answers. Whoever runs a request in a task of its own says this then.
pub const BROKEN: &str = "Something went wrong inside Omnigram. Try again.";

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    /// Never checked with the way it connects now.
    New,
    Ok,
    /// Telegram ended the login.
    Out,
    /// It couldn't connect; `why` says what happened.
    Proxy,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Account {
    pub id: String,
    pub name: String,
    pub username: String,
    pub phone: String,
    pub user_id: i64,
    pub state: State,
    pub why: String,
    /// The proxy's name.
    pub proxy: Option<String>,
    /// The user allowed this account to connect from this computer's own address.
    pub own: bool,
}

#[derive(Default, Serialize, Deserialize)]
struct Data {
    accounts: Vec<Account>,
    proxies: Vec<Proxy>,
    /// The user's own, if they entered one.
    api: Option<Api>,
}

/// A proxy as the page sees it: no user name, no password.
#[derive(Clone, Debug, Serialize)]
pub struct ProxyRow {
    pub name: String,
    pub host: String,
    pub ok: Option<bool>,
    pub ms: u32,
    pub country: String,
}

impl From<&Proxy> for ProxyRow {
    fn from(p: &Proxy) -> Self {
        ProxyRow { name: p.name.clone(), host: p.host.clone(), ok: p.ok, ms: p.ms, country: p.country.clone() }
    }
}

#[derive(Serialize)]
pub struct Snapshot {
    pub accounts: Vec<Account>,
    pub proxies: Vec<ProxyRow>,
    /// Whether the user entered an API ID of their own.
    pub api: bool,
}

/// How a new account connects: through a proxy, or, if the user said so, from this computer's own address.
#[derive(Clone, Deserialize)]
pub struct Route {
    pub proxy: Option<String>,
    pub own: bool,
}

#[derive(Debug, Serialize)]
pub struct AddedProxies {
    pub added: Vec<String>,
    /// Those that were already here.
    pub known: Vec<String>,
    pub bad: usize,
}

#[derive(Debug, Serialize)]
pub struct AddedLogins {
    pub added: Vec<String>,
    /// Which of the pasted strings (from 1) was left out, and why. Never the string itself.
    pub left_out: Vec<(usize, String)>,
}

/// `id` = the account is in; otherwise it wants its password, and `hint` is its owner's reminder.
#[derive(Debug, Serialize)]
pub struct LoginStep {
    pub id: Option<String>,
    pub hint: String,
}

pub enum Change {
    Account(Account),
    Gone(String),
    Proxy(ProxyRow),
    /// News from an account whose chats are open.
    Chat(String, Vec<serde_json::Value>),
}

/// A file the user chose to send. The page gets this and never the path.
#[derive(Clone, Serialize)]
pub struct Attached {
    pub file: String,
    pub name: String,
    pub size: u64,
    pub mime: String,
}

struct Pending {
    link: Link,
    token: LoginToken,
    password: Option<PasswordToken>,
    route: Route,
}

pub struct Engine {
    root: PathBuf,
    data: Mutex<Data>,
    busy: Mutex<HashSet<String>>,
    lives: Mutex<HashMap<String, Arc<Live>>>,
    /// Outlive the connections: the page goes on using what it was told.
    books: Mutex<HashMap<String, Arc<Mutex<Book>>>>,
    outbox: Mutex<HashMap<String, PathBuf>>,
    saved: Mutex<HashMap<(String, String), PathBuf>>,
    removed: Mutex<Vec<Account>>,
    /// With their places in the list.
    dropped: Mutex<Vec<(usize, Proxy)>>,
    pending: tokio::sync::Mutex<Option<Pending>>,
    connections: Semaphore,
    tests: Semaphore,
    tell: Box<dyn Fn(Change) + Send + Sync>,
    /// Keeps a second Omnigram away from the same logins.
    _lock: File,
}

/// While it exists, nothing else connects or changes this account.
struct Hold<'a>(&'a Engine, String);

impl Drop for Hold<'_> {
    fn drop(&mut self) {
        self.0.busy.lock().unwrap().remove(&self.1);
    }
}

impl Engine {
    /// `tell` hears about every change that happens on its own time. It must not call the engine back.
    pub fn open(root: &Path, tell: impl Fn(Change) + Send + Sync + 'static) -> Result<Arc<Engine>, String> {
        let failed = |e: std::io::Error| format!("Omnigram can't use its data folder {}: {e}", root.display());
        for folder in ["", "logins", "trash"] {
            files::folder(&root.join(folder)).map_err(failed)?;
        }
        let lock = File::create(root.join("lock")).map_err(failed)?;
        lock.try_lock().map_err(|_| "Omnigram is already open in another window.".to_string())?;
        let _ = std::fs::remove_dir_all(root.join("outbox")); // copies of pasted pictures from last time
        files::prune(&root.join("cache"), 1 << 30);
        // A file that can't be read is never treated as empty: the next save would erase it.
        let path = root.join("omnigram.json");
        let data = match files::read(&path) {
            Ok(text) => serde_json::from_str(&text)
                .map_err(|e| format!("The file {} is damaged, so nothing was changed: {e}", path.display()))?,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Data::default(),
            Err(e) => return Err(failed(e)),
        };
        Ok(Arc::new(Engine {
            root: root.into(),
            data: Mutex::new(data),
            busy: Mutex::default(),
            lives: Mutex::default(),
            books: Mutex::default(),
            outbox: Mutex::default(),
            saved: Mutex::default(),
            removed: Mutex::default(),
            dropped: Mutex::default(),
            pending: tokio::sync::Mutex::default(),
            connections: Semaphore::new(10),
            tests: Semaphore::new(50),
            tell: Box::new(tell),
            _lock: lock,
        }))
    }

    fn data(&self) -> MutexGuard<'_, Data> {
        self.data.lock().unwrap()
    }

    /// Writes while holding the data, so an older state never lands on top of a newer one.
    fn save(&self, data: &Data) -> Result<(), String> {
        let text = serde_json::to_string_pretty(data).map_err(|e| e.to_string())?;
        files::write(&self.root.join("omnigram.json"), &text).map_err(|e| format!("Omnigram couldn't save the change: {e}"))
    }

    fn login_file(&self, id: &str) -> PathBuf {
        self.root.join("logins").join(format!("{id}.json"))
    }

    fn hold(&self, id: &str) -> Option<Hold<'_>> {
        let mut busy = self.busy.lock().unwrap();
        (!self.lives.lock().unwrap().contains_key(id) && busy.insert(id.into())).then(|| Hold(self, id.into()))
    }

    /// The only way to a connection: the proxy, or None if this computer's own address was allowed.
    fn route(data: &Data, proxy: Option<&str>, own: bool) -> Result<Option<Proxy>, String> {
        match proxy {
            Some(name) => match data.proxies.iter().find(|p| p.name == name) {
                Some(proxy) => Ok(Some(proxy.clone())),
                None => Err(format!("The proxy {name} is gone. Choose another one.")),
            },
            None if own => Ok(None),
            None => Err("It has no proxy, and it never connects from your own address without asking.".into()),
        }
    }

    fn api(&self) -> Api {
        self.data().api.clone().unwrap_or_default()
    }

    pub fn snapshot(&self) -> Snapshot {
        let data = self.data();
        Snapshot { accounts: data.accounts.clone(), proxies: data.proxies.iter().map(ProxyRow::from).collect(), api: data.api.is_some() }
    }

    /// Both empty: back to the built-in one.
    pub fn set_api(&self, id: &str, hash: &str) -> Result<(), String> {
        if id.is_empty() && hash.is_empty() {
            let mut data = self.data();
            data.api = None;
            return self.save(&data);
        }
        let (id, hash) = (id.trim().parse().ok().filter(|&id: &i32| id > 0), hash.trim().to_lowercase());
        let (Some(id), true) = (id, hash.len() == 32 && hash.chars().all(|c| c.is_ascii_hexdigit())) else {
            return Err("The ID is a number, and the hash is 32 letters and digits.".into());
        };
        let mut data = self.data();
        data.api = Some(Api { id, hash });
        self.save(&data)
    }

    // ---- proxies ------------------------------------------------------------------------------------------------------

    pub fn add_proxies(&self, text: &str) -> Result<AddedProxies, String> {
        let mut data = self.data();
        let mut result = AddedProxies { added: vec![], known: vec![], bad: 0 };
        let last = data.proxies.iter().filter_map(|p| p.name.strip_prefix("Proxy ")?.parse::<usize>().ok()).max();
        let mut number = last.unwrap_or(0);
        let mut here: HashMap<_, String> = data.proxies.iter().map(|p| (p.key(), p.name.clone())).collect();
        for line in text.lines().filter(|l| !l.trim().is_empty()) {
            match Proxy::parse(line) {
                None => result.bad += 1,
                Some(new) => {
                    if let Some(old) = here.get(&new.key()) {
                        result.known.push(old.clone());
                        continue;
                    }
                    number += 1;
                    let name = format!("Proxy {number}");
                    result.added.push(name.clone());
                    here.insert(new.key(), name.clone());
                    data.proxies.push(Proxy { name, ..new });
                }
            }
        }
        self.save(&data)?;
        Ok(result)
    }

    /// Connects to Telegram through each proxy, without any account, and asks which country it sees there.
    pub async fn test_proxies(self: &Arc<Self>, names: Vec<String>) -> Result<(), String> {
        let api = self.api();
        let mut all = JoinSet::new();
        for name in names {
            let (engine, api) = (Arc::clone(self), api.clone());
            all.spawn(async move {
                let _slot = engine.tests.acquire().await;
                let Ok(Some(mut proxy)) = Engine::route(&engine.data(), Some(&name), false) else { return };
                let mut start = Instant::now();
                let mut answer = proxy.dial(TELEGRAM.0, TELEGRAM.1).await;
                if let (Kind::Auto, Ok((_, kind))) = (proxy.kind, &answer) {
                    // Now that the kind is known, time it without the guessing.
                    proxy.kind = *kind;
                    start = Instant::now();
                    answer = proxy.dial(TELEGRAM.0, TELEGRAM.1).await;
                }
                let ms = start.elapsed().as_millis() as u32;
                let kind = answer.ok().map(|(_, kind)| kind);
                // Some proxies take the connection and pass nothing on, so only an answer from Telegram counts.
                let country = match kind {
                    // In a task of its own: the library panics on some answers.
                    Some(_) => tokio::spawn(async move { Link::open(&api, None, Some(proxy)).await.ok()?.country().await }).await.unwrap_or_default(),
                    None => None,
                };
                let mut data = engine.data();
                let Some(p) = data.proxies.iter_mut().find(|p| p.name == name) else { return };
                p.ok = Some(country.is_some());
                p.ms = if country.is_some() { ms } else { 0 };
                p.kind = kind.unwrap_or(p.kind);
                if let Some(country) = country.filter(|c| !c.is_empty()) {
                    p.country = country;
                }
                let row = ProxyRow::from(&*p);
                drop(data);
                (engine.tell)(Change::Proxy(row));
            });
        }
        let mut done = 0;
        while all.join_next().await.is_some() {
            done += 1;
            if done % 200 == 0 {
                self.save(&self.data())?; // a long list takes minutes, and the window may be closed before the end
            }
        }
        self.save(&self.data())
    }

    /// Returns those really removed: a proxy that an account uses stays.
    pub fn remove_proxies(&self, names: Vec<String>) -> Result<Vec<String>, String> {
        let mut data = self.data();
        let used: HashSet<String> = data.accounts.iter().filter_map(|a| a.proxy.clone()).collect();
        let names: HashSet<String> = names.into_iter().filter(|n| !used.contains(n)).collect();
        let (out, stay): (Vec<_>, Vec<_>) = std::mem::take(&mut data.proxies).into_iter().enumerate().partition(|(_, p)| names.contains(&p.name));
        data.proxies = stay.into_iter().map(|(_, p)| p).collect();
        let gone = out.iter().map(|(_, p)| p.name.clone()).collect();
        *self.dropped.lock().unwrap() = out;
        self.save(&data)?;
        Ok(gone)
    }

    /// Takes back the last `remove_proxies`.
    pub fn restore_proxies(&self) -> Result<(), String> {
        let mut data = self.data();
        let here: HashSet<String> = data.proxies.iter().map(|p| p.name.clone()).collect();
        for (place, proxy) in std::mem::take(&mut *self.dropped.lock().unwrap()) {
            if !here.contains(&proxy.name) {
                let place = place.min(data.proxies.len());
                data.proxies.insert(place, proxy);
            }
        }
        self.save(&data)
    }

    /// Gives each account the least used of `names`. Accounts being checked right now keep theirs.
    pub fn use_proxies(&self, ids: Vec<String>, names: Vec<String>) -> Result<Vec<Account>, String> {
        self.close(&ids);
        let mut data = self.data();
        let names: Vec<String> = names.into_iter().filter(|n| data.proxies.iter().any(|p| p.name == *n)).collect();
        let holds: Vec<Hold> = ids.iter().filter_map(|id| self.hold(id)).collect();
        let free: HashSet<&str> = holds.iter().map(|h| h.1.as_str()).collect();
        let mut load: HashMap<&str, usize> = HashMap::new();
        for a in data.accounts.iter().filter(|a| !free.contains(a.id.as_str())) {
            if let Some(name) = names.iter().find(|n| Some(*n) == a.proxy.as_ref()) {
                *load.entry(name).or_default() += 1;
            }
        }
        let mut changed = vec![];
        for a in data.accounts.iter_mut().filter(|a| free.contains(a.id.as_str())) {
            let name = names.iter().min_by_key(|n| load.get(n.as_str()).copied().unwrap_or(0)).ok_or("Choose a proxy first.")?;
            *load.entry(name).or_default() += 1;
            a.proxy = Some(name.clone());
            a.own = false;
            if a.state != State::Out {
                (a.state, a.why) = (State::New, String::new());
            }
            changed.push(a.clone());
        }
        self.save(&data)?;
        Ok(changed)
    }

    // ---- accounts -----------------------------------------------------------------------------------------------------

    fn add(data: &mut Data, id: String, route: &Route) {
        let own = route.proxy.is_none() && route.own;
        let blank = String::new;
        data.accounts.push(Account {
            id, name: blank(), username: blank(), phone: blank(), user_id: 0, state: State::New, why: blank(), proxy: route.proxy.clone(), own,
        });
    }

    /// Saves every session string in `text`. Nothing connects yet: that is `check`.
    pub fn add_strings(&self, text: &str, route: Route) -> Result<AddedLogins, String> {
        let mut data = self.data();
        Engine::route(&data, route.proxy.as_deref(), route.own)?;
        let mut known: HashSet<String> = data.accounts.iter().map(|a| a.id.clone()).collect();
        let mut result = AddedLogins { added: vec![], left_out: vec![] };
        for (i, string) in text.split_whitespace().enumerate() {
            let added = Login::from_string(string).and_then(|login| {
                let id = login.id();
                if !known.insert(id.clone()) {
                    return Err("This login is already here.".into());
                }
                login.save(&self.login_file(&id)).map_err(|e| format!("It couldn't be saved: {e}"))?;
                Ok(id)
            });
            match added {
                Ok(id) => {
                    Engine::add(&mut data, id.clone(), &route);
                    result.added.push(id);
                }
                Err(why) => result.left_out.push((i + 1, why)),
            }
        }
        self.save(&data)?;
        Ok(result)
    }

    /// Asks Telegram who each account is. Tells each result as it comes.
    pub async fn check(self: &Arc<Self>, ids: Vec<String>) -> Result<(), String> {
        let api = self.api();
        let mut all = JoinSet::new();
        for id in ids {
            let (engine, api) = (Arc::clone(self), api.clone());
            all.spawn(async move { engine.check_one(api, id).await });
        }
        while all.join_next().await.is_some() {}
        self.save(&self.data())
    }

    async fn check_one(&self, api: Api, id: String) {
        let live = self.lives.lock().unwrap().get(&id).cloned();
        if let Some(live) = live.filter(|l| l.link.alive()) {
            let answer = tokio::spawn(async move { live.link.me().await }).await.unwrap_or_else(|_| Err(BROKEN.to_string().into()));
            return self.settle(&id, answer);
        }
        let Some(_hold) = self.hold(&id) else { return };
        let _slot = self.connections.acquire().await;
        let Some(account) = self.data().accounts.iter().find(|a| a.id == id).cloned() else { return };
        let route = Engine::route(&self.data(), account.proxy.as_deref(), account.own);
        let login = Login::load(&self.login_file(&id)).ok_or_else(|| "Its login file is missing or damaged.".to_string());
        let answer = match (route, login) {
            (Ok(proxy), Ok(login)) => {
                // In a task of its own: the library panics on some answers.
                let work = async move { Link::open(&api, Some(&login), proxy).await?.me().await };
                tokio::spawn(work).await.unwrap_or_else(|_| Err(BROKEN.to_string().into()))
            }
            (Err(why), _) | (_, Err(why)) => Err(why.into()),
        };
        self.settle(&id, answer);
    }

    /// Puts an answer from Telegram into the account's row.
    fn settle(&self, id: &str, answer: Result<Person, Trouble>) {
        let mut data = self.data();
        let Some(a) = data.accounts.iter_mut().find(|a| a.id == id) else { return };
        match answer {
            Ok(p) => {
                (a.name, a.username, a.phone, a.user_id) = (p.name, p.username, p.phone, p.user_id);
                (a.state, a.why) = (State::Ok, String::new());
            }
            Err(Trouble { out, why }) => (a.state, a.why) = (if out { State::Out } else { State::Proxy }, why),
        }
        let row = a.clone();
        // Logging in again makes a new login: the ended one of the same person goes.
        let same = |x: &Account| x.user_id == row.user_id && x.id != row.id && x.state == State::Out;
        let old: Vec<String> = if row.state == State::Ok { data.accounts.iter().filter(|x| same(x)).map(|x| x.id.clone()).collect() } else { vec![] };
        drop(data);
        (self.tell)(Change::Account(row));
        for id in old {
            if self.remove(vec![id.clone()]).is_ok_and(|gone| !gone.is_empty()) {
                (self.tell)(Change::Gone(id));
            }
        }
    }

    /// Moves the logins to the trash folder. They stay valid at Telegram. Returns those really removed: an account
    /// being checked right now stays.
    pub fn remove(&self, ids: Vec<String>) -> Result<Vec<String>, String> {
        self.close(&ids);
        let mut data = self.data();
        let holds: Vec<Hold> = ids.iter().filter_map(|id| self.hold(id)).collect();
        let free: HashSet<&str> = holds.iter().map(|h| h.1.as_str()).collect();
        let (mut gone, mut failed) = (HashSet::new(), None);
        for a in data.accounts.iter().filter(|a| free.contains(a.id.as_str())) {
            match files::rename(&self.login_file(&a.id), &self.trash_file(&a.id)) {
                Err(e) if e.kind() != std::io::ErrorKind::NotFound => {
                    failed = Some(format!("{} couldn't be removed: {e}", a.name));
                    break; // the ones already moved still leave the list below
                }
                _ => gone.insert(a.id.clone()),
            };
        }
        let (out, stay) = std::mem::take(&mut data.accounts).into_iter().partition(|a| gone.contains(&a.id));
        data.accounts = stay;
        for id in &gone {
            self.books.lock().unwrap().remove(id);
            let _ = std::fs::remove_dir_all(self.root.join("cache").join(id));
        }
        *self.removed.lock().unwrap() = out;
        self.save(&data)?;
        failed.map_or(Ok(gone.into_iter().collect()), Err)
    }

    fn trash_file(&self, id: &str) -> PathBuf {
        self.root.join("trash").join(format!("{id}.json"))
    }

    /// Takes back the last `remove`.
    pub fn restore(&self) -> Result<(), String> {
        let mut data = self.data();
        for a in std::mem::take(&mut *self.removed.lock().unwrap()) {
            if !data.accounts.iter().any(|x| x.id == a.id) && files::rename(&self.trash_file(&a.id), &self.login_file(&a.id)).is_ok() {
                data.accounts.push(a);
            }
        }
        self.save(&data)
    }

    // ---- chats --------------------------------------------------------------------------------------------------------

    /// The account's open connection. The first call makes it, and it stays until the account's proxy changes or it goes.
    async fn live(self: &Arc<Self>, id: &str) -> Result<Arc<Live>, String> {
        for _ in 0..200 {
            let live = self.lives.lock().unwrap().get(id).cloned();
            match live {
                Some(live) if live.link.alive() => return Ok(live),
                Some(_) => self.close(&[id.to_string()]),
                None => {}
            }
            // Somebody else may be connecting it right now, or checking it.
            let Some(_hold) = self.hold(id) else {
                tokio::time::sleep(Duration::from_millis(200)).await;
                continue;
            };
            return Box::pin(self.connect(id)).await;
        }
        Err("This account is busy. Try again in a moment.".into())
    }

    async fn connect(self: &Arc<Self>, id: &str) -> Result<Arc<Live>, String> {
        let account = self.data().accounts.iter().find(|a| a.id == id).cloned().ok_or("This account is gone.")?;
        if account.state == State::Out {
            return Err(account.why);
        }
        let proxy = Engine::route(&self.data(), account.proxy.as_deref(), account.own)?;
        let login = Login::load(&self.login_file(id)).ok_or("Its login file is missing or damaged.")?;
        let link = Link::open(&self.api(), Some(&login), proxy).await?;
        let person = match link.me().await {
            Ok(person) => person,
            Err(trouble) => {
                let why = trouble.why.clone();
                self.settle(id, Err(trouble));
                self.save(&self.data())?;
                return Err(why);
            }
        };
        let me = person.user_id;
        self.settle(id, Ok(person));
        self.save(&self.data())?;
        let (engine, name) = (Arc::downgrade(self), id.to_string());
        let book = Arc::clone(self.books.lock().unwrap().entry(id.into()).or_default());
        let live = Live::start(link, me, book, self.root.join("cache").join(id), move |news| {
            let Some(engine) = engine.upgrade() else { return };
            let out = news.iter().find(|n| n["out"] == true).and_then(|n| n["why"].as_str()).map(String::from);
            (engine.tell)(Change::Chat(name.clone(), news));
            if let Some(why) = out {
                engine.lost(&name, &Trouble { out: true, why });
            }
        })
        .await?;
        self.lives.lock().unwrap().insert(id.into(), Arc::clone(&live));
        Ok(live)
    }

    /// Telegram ended the login while its chats were open.
    fn lost(&self, id: &str, trouble: &Trouble) {
        self.close(&[id.to_string()]);
        self.settle(id, Err(Trouble { out: true, why: trouble.why.clone() }));
        let _ = self.save(&self.data());
    }

    /// Ends open connections, so that the account can be changed.
    fn close(&self, ids: &[String]) {
        for id in ids {
            let live = self.lives.lock().unwrap().remove(id);
            if let Some(live) = live {
                live.stop();
                (self.tell)(Change::Chat(id.clone(), vec![serde_json::json!({ "k": "closed" })]));
            }
        }
    }

    pub async fn chat(self: &Arc<Self>, id: &str, ask: Ask) -> Result<serde_json::Value, String> {
        let live = self.live(id).await?;
        live.answer(ask).await.map_err(|trouble| {
            if trouble.out {
                self.lost(id, &trouble);
            }
            trouble.why
        })
    }

    /// A piece of one of the account's files, for a picture or a player on the page.
    pub async fn serve(self: &Arc<Self>, id: &str, file: &str, start: Option<usize>) -> Result<Served, String> {
        if id == "outbox" {
            let path = self.outbox.lock().unwrap().get(file).cloned().ok_or("This file is gone.")?;
            return files::piece(&path, start.unwrap_or(0)).map(|(bytes, start, total)| Served { bytes, mime: live::mime(&path).into(), start, total }).map_err(|e| e.to_string());
        }
        self.live(id).await?.serve(file, start).await
    }

    /// A file the user chose, dropped here or pasted.
    pub fn attach(&self, path: &Path) -> Result<Attached, String> {
        let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
        let about = path.metadata().map_err(|e| format!("{name} can't be read: {e}"))?;
        if !about.is_file() {
            return Err(format!("{name} is a folder. Choose the files in it."));
        }
        match about.len() {
            0 => Err(format!("{name} is empty.")),
            size if size > 2000 * 1024 * 1024 => Err(format!("{name} is larger than 2 GB, and Telegram doesn't take it.")),
            size => {
                let file = format!("{:x}", getrandom::u64().map_err(|e| e.to_string())?);
                self.outbox.lock().unwrap().insert(file.clone(), path.into());
                Ok(Attached { file, name, size, mime: live::mime(path).into() })
            }
        }
    }

    /// Something from the clipboard or the microphone, which isn't a file yet.
    pub fn paste(&self, name: &str, bytes: &[u8]) -> Result<Attached, String> {
        let folder = self.root.join("outbox").join(format!("{:x}", getrandom::u32().map_err(|e| e.to_string())?));
        let path = folder.join(files::clean(name));
        files::folder(&folder).and_then(|()| files::write_bytes(&path, bytes)).map_err(|e| format!("It couldn't be kept: {e}"))?;
        self.attach(&path)
    }

    pub async fn send_files(self: &Arc<Self>, id: &str, shipment: Shipment) -> Result<serde_json::Value, String> {
        let paths: Option<Vec<PathBuf>> = {
            let outbox = self.outbox.lock().unwrap();
            shipment.files.iter().map(|f| outbox.get(&f.file).cloned()).collect()
        };
        let paths = paths.ok_or("One of the files is gone. Choose them again.")?;
        let live = self.live(id).await?;
        let (job, sender) = (shipment.job.clone(), Arc::clone(&live));
        live.job(&job, async move { sender.send_files(shipment, paths).await }).await
    }

    /// Saves a file into `folder` and gives back its name there.
    pub async fn download(self: &Arc<Self>, id: &str, file: &str, folder: PathBuf, job: &str) -> Result<String, String> {
        let live = self.live(id).await?;
        let (saver, name, watched) = (Arc::clone(&live), file.to_string(), job.to_string());
        let path = live.job(job, async move { saver.save(&name, &folder, &watched).await }).await?;
        let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
        self.saved.lock().unwrap().insert((id.into(), file.into()), path);
        Ok(name)
    }

    pub fn downloaded(&self, id: &str, file: &str) -> Option<PathBuf> {
        self.saved.lock().unwrap().get(&(id.into(), file.into())).filter(|p| p.exists()).cloned()
    }

    pub fn cancel(&self, id: &str, job: &str) {
        if let Some(live) = self.lives.lock().unwrap().get(id) {
            live.cancel(job);
        }
    }

    // ---- logging in with a number ---------------------------------------------------------------------------------------

    /// Asks Telegram to send a code. The login exists only in memory until it succeeds.
    pub async fn login_start(&self, phone: &str, route: Route) -> Result<(), String> {
        let api = self.api();
        let digits: String = phone.chars().filter(char::is_ascii_digit).collect();
        if !(7..=15).contains(&digits.len()) {
            return Err("Write the number with its country code, like +1 202 555 0148.".into());
        }
        let proxy = Engine::route(&self.data(), route.proxy.as_deref(), route.own)?;
        let mut pending = self.pending.lock().await;
        *pending = None;
        let link = Link::open(&api, None, proxy).await?;
        let token = link.send_code(&api, &format!("+{digits}")).await.map_err(|t| t.why)?;
        *pending = Some(Pending { link, token, password: None, route });
        Ok(())
    }

    pub async fn login_code(&self, code: &str) -> Result<LoginStep, String> {
        let code: String = code.chars().filter(char::is_ascii_digit).collect();
        self.login_step(async move |p: &mut Pending| p.link.sign_in(&p.token, &code, &mut p.password).await).await
    }

    pub async fn login_password(&self, password: String) -> Result<LoginStep, String> {
        self.login_step(async move |p: &mut Pending| p.link.check_password(&password, &mut p.password).await).await
    }

    pub async fn login_cancel(&self) {
        *self.pending.lock().await = None;
    }

    async fn login_step<F>(&self, ask: F) -> Result<LoginStep, String>
    where
        F: AsyncFnOnce(&mut Pending) -> Result<Step, Trouble>,
    {
        let mut slot = self.pending.lock().await;
        let mut pending = slot.take().ok_or("This login has ended. Start again.")?;
        let answer = ask(&mut pending).await;
        let (person, login) = match answer {
            Ok(Step::In(person, login)) => (person, login),
            Ok(Step::Password(hint)) => {
                *slot = Some(pending);
                return Ok(LoginStep { id: None, hint });
            }
            Err(trouble) => {
                *slot = Some(pending);
                return Err(trouble.why);
            }
        };
        let id = login.id();
        let saved = login.save(&self.login_file(&id)).map_err(|e| e.to_string()).and_then(|()| {
            let mut data = self.data();
            Engine::add(&mut data, id.clone(), &pending.route);
            self.save(&data)
        });
        if let Err(why) = saved {
            self.data().accounts.retain(|a| a.id != id);
            pending.link.sign_out().await;
            return Err(format!("You were logged in, but the login couldn't be saved here, so it was ended again. {why}"));
        }
        drop(pending); // the account's connection is closed before anything else may open one
        self.settle(&id, Ok(person));
        self.save(&self.data())?;
        Ok(LoginStep { id: Some(id), hint: String::new() })
    }
}

#[cfg(test)]
mod tests;
