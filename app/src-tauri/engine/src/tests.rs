use super::*;
use crate::login::tests::telethon;

/// An empty data folder of its own, deleted afterwards.
struct Folder(PathBuf);
impl Folder {
    fn new(name: &str) -> Folder {
        let path = std::env::temp_dir().join(format!("omnigram-test-{}-{name}", std::process::id()));
        let _ = std::fs::remove_dir_all(&path);
        Folder(path)
    }
}
impl Drop for Folder {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn string(n: u8) -> String {
    telethon(2, &std::array::from_fn(|i| (i as u8).wrapping_mul(n).wrapping_add(n)))
}
fn through(proxy: &str) -> Route {
    Route { proxy: Some(proxy.into()), own: false }
}
fn row(engine: &Engine, id: &str) -> Account {
    engine.snapshot().accounts.into_iter().find(|a| a.id == id).unwrap()
}

#[test]
fn a_login_is_added_once_and_never_shown() {
    let folder = Folder::new("strings");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    engine.add_proxies("192.0.2.10:1080:anna:topsecret\nnonsense").unwrap();
    let text = format!("{}\n{} nonsense {}", string(1), string(2), string(1));
    let result = engine.add_strings(&text, through("Proxy 1")).unwrap();
    assert_eq!((result.added.len(), result.left_out.iter().map(|l| l.0).collect::<Vec<_>>()), (2, vec![3, 4]));
    let shown = format!("{}{}", serde_json::to_string(&engine.snapshot()).unwrap(), serde_json::to_string(&result).unwrap());
    let key = Login::from_string(&string(1)).unwrap().key.iter().map(|b| format!("{b:02x}")).collect::<String>();
    for secret in ["topsecret", "anna", string(1).as_str(), key.as_str()] {
        assert!(!shown.contains(secret));
    }
    drop(engine);
    let again = Engine::open(&folder.0, |_| {}).unwrap();
    assert_eq!(again.snapshot().accounts.len(), 2);
    assert!(again.add_strings(&string(2), through("Proxy 1")).unwrap().added.is_empty());
}

#[tokio::test]
async fn nothing_connects_from_the_users_own_address_unasked() {
    let folder = Folder::new("own");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    let nothing = Route { proxy: None, own: false };
    assert!(engine.add_strings(&string(1), nothing.clone()).is_err());
    assert!(engine.add_strings(&string(1), through("Proxy 9")).is_err());
    assert!(engine.login_start("+1 202 555 0148", nothing).await.unwrap_err().contains("own address"));
    assert!(engine.login_start("+1 202 555 0148", through("Proxy 9")).await.is_err());
    // A proxy that isn't there: the check fails, and doesn't fall back to a direct connection.
    let closed = std::net::TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().port();
    engine.add_proxies(&format!("http://127.0.0.1:{closed}")).unwrap();
    let id = engine.add_strings(&string(1), through("Proxy 1")).unwrap().added.remove(0);
    engine.check(vec![id.clone()]).await.unwrap();
    let a = row(&engine, &id);
    assert!(a.state == State::Proxy && a.why.contains("proxy can't be reached"), "{a:?}");
    // Even a data file edited by hand to have neither.
    (engine.data().accounts[0].proxy, engine.data().accounts[0].own) = (None, false);
    engine.check(vec![id.clone()]).await.unwrap();
    assert!(row(&engine, &id).why.contains("own address"));
}

#[test]
fn removing_can_be_taken_back_and_busy_accounts_stay() {
    let folder = Folder::new("remove");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    engine.add_proxies("192.0.2.10:1080").unwrap();
    let ids = engine.add_strings(&format!("{} {}", string(1), string(2)), through("Proxy 1")).unwrap().added;
    assert!(engine.remove_proxies(vec!["Proxy 1".into()]).unwrap().is_empty());
    let hold = engine.hold(&ids[0]).unwrap();
    assert!(engine.hold(&ids[0]).is_none());
    assert_eq!(engine.remove(ids.clone()).unwrap(), [ids[1].clone()]);
    assert!(engine.use_proxies(vec![ids[0].clone()], vec!["Proxy 1".into()]).unwrap().is_empty());
    drop(hold);
    assert!(!engine.login_file(&ids[1]).exists() && engine.login_file(&ids[0]).exists());
    engine.restore().unwrap();
    assert!(engine.snapshot().accounts.len() == 2 && engine.login_file(&ids[1]).exists());
}

#[test]
fn proxies_that_differ_only_in_the_password_are_different() {
    let folder = Folder::new("passwords");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    let list = "192.0.2.10:1080:anna:one\n192.0.2.10:1080:anna:two\n192.0.2.10:1080:anna:three\nanna:two@192.0.2.10:1080";
    let result = engine.add_proxies(list).unwrap();
    assert_eq!((result.added.len(), result.known), (3, vec!["Proxy 2".to_string()]));
    let names = || engine.snapshot().proxies.into_iter().map(|p| p.name).collect::<Vec<_>>();
    engine.add_strings(&string(1), through("Proxy 3")).unwrap();
    assert_eq!(engine.remove_proxies(names()).unwrap(), ["Proxy 1", "Proxy 2"]);
    assert_eq!(names(), ["Proxy 3"]);
    engine.restore_proxies().unwrap();
    assert_eq!(names(), ["Proxy 1", "Proxy 2", "Proxy 3"]);
}

/// Real Telegram, without any account: `OMNIGRAM_LIVE_PROXIES` is a list of proxies, one per line.
#[tokio::test]
#[ignore = "needs real proxies"]
async fn live_countries() {
    let folder = Folder::new("countries");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    let names = engine.add_proxies(&std::env::var("OMNIGRAM_LIVE_PROXIES").unwrap()).unwrap().added;
    let start = Instant::now();
    engine.test_proxies(names).await.unwrap();
    let rows: Vec<_> = engine.snapshot().proxies.into_iter().map(|p| (p.name, p.ok, p.ms, p.country)).collect();
    println!("{:?} {rows:?}", start.elapsed());
    assert!(rows.iter().all(|r| r.1 != Some(true) || r.3.len() == 2));
}

#[test]
fn accounts_spread_evenly_over_proxies() {
    let folder = Folder::new("spread");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    engine.add_proxies("192.0.2.10:1\n192.0.2.10:2\n192.0.2.10:3").unwrap();
    let text: String = (1..=7).map(|n| string(n) + " ").collect();
    let ids = engine.add_strings(&text, through("Proxy 1")).unwrap().added;
    engine.use_proxies(ids[1..].to_vec(), vec!["Proxy 1".into(), "Proxy 2".into(), "Proxy 3".into()]).unwrap();
    let mut load: HashMap<String, usize> = HashMap::new();
    for a in engine.snapshot().accounts {
        *load.entry(a.proxy.unwrap()).or_default() += 1;
    }
    let mut counts: Vec<usize> = load.into_values().collect();
    counts.sort();
    assert_eq!(counts, [2, 2, 3]);
}

#[test]
fn a_damaged_file_is_left_alone_and_a_second_window_refused() {
    let folder = Folder::new("damaged");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    assert!(Engine::open(&folder.0, |_| {}).err().unwrap().contains("already open"));
    drop(engine);
    let path = folder.0.join("omnigram.json");
    std::fs::write(&path, "{\"accounts\": [").unwrap();
    assert!(Engine::open(&folder.0, |_| {}).err().unwrap().contains("damaged"));
    assert_eq!(std::fs::read_to_string(&path).unwrap(), "{\"accounts\": [");
}

#[test]
fn logging_in_again_replaces_the_ended_login() {
    let folder = Folder::new("again");
    let told = Arc::new(Mutex::new(vec![]));
    let heard = Arc::clone(&told);
    let engine = Engine::open(&folder.0, move |c| if let Change::Gone(id) = c { heard.lock().unwrap().push(id) }).unwrap();
    engine.add_proxies("192.0.2.10:1080").unwrap();
    let ids = engine.add_strings(&format!("{} {}", string(1), string(2)), through("Proxy 1")).unwrap().added;
    let person = || Person { user_id: 7, name: "Clara Vogt".into(), username: "clara".into(), phone: "12025550148".into() };
    engine.settle(&ids[0], Ok(person()));
    engine.settle(&ids[1], Ok(person()));
    assert_eq!(engine.snapshot().accounts.len(), 2); // two working logins of one person may both stay
    engine.settle(&ids[0], Err(Trouble { out: true, why: "Telegram ended this login.".into() }));
    assert_eq!(row(&engine, &ids[0]).name, "Clara Vogt");
    engine.settle(&ids[1], Ok(person()));
    assert!(engine.snapshot().accounts.len() == 1 && *told.lock().unwrap() == [ids[0].clone()]);
}

#[test]
fn an_own_api_id_replaces_the_built_in_one_and_can_be_dropped() {
    let folder = Folder::new("api");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    assert!(engine.api().id == 2040 && !engine.snapshot().api);
    assert!(engine.set_api("12345", "short").is_err() && engine.set_api("", "0123456789abcdef0123456789abcdef").is_err());
    engine.set_api(" 12345 ", "0123456789abcdef0123456789ABCDEF").unwrap();
    drop(engine);
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    assert!(engine.api().id == 12345 && engine.snapshot().api);
    engine.set_api("", "").unwrap();
    assert!(engine.api().id == 2040 && !engine.snapshot().api);
}

/// Real Telegram, read-only: `OMNIGRAM_LIVE_STRING` (a session string) and `OMNIGRAM_LIVE_PROXY` (one line).
/// Run with `cargo test -p omnigram-engine -- --ignored`.
#[tokio::test]
#[ignore = "needs a real login"]
async fn live_check() {
    let var = |name: &str| std::env::var(name).unwrap_or_else(|_| panic!("set {name}"));
    let folder = Folder::new("live");
    let engine = Engine::open(&folder.0, |_| {}).unwrap();
    // Without its kind, to see that it is found out.
    let line = var("OMNIGRAM_LIVE_PROXY");
    engine.add_proxies(line.split_once("://").map_or(line.as_str(), |(_, rest)| rest)).unwrap();
    engine.test_proxies(vec!["Proxy 1".into()]).await.unwrap();
    let proxy = engine.snapshot().proxies.remove(0);
    println!("proxy ok={:?} ms={} kind={:?}", proxy.ok, proxy.ms, engine.data().proxies[0].kind);
    let account = engine.add_strings(&var("OMNIGRAM_LIVE_STRING"), through("Proxy 1")).unwrap().added.remove(0);
    for _ in 0..2 {
        engine.check(vec![account.clone()]).await.unwrap();
        let a = row(&engine, &account);
        println!("state={:?} why={:?} named={} id={}", a.state, a.why, !a.name.is_empty(), a.user_id != 0);
        assert_eq!(a.state, State::Ok);
    }
    // A key Telegram doesn't know must read as "logged out", and stay as it was in our file.
    let made_up = engine.add_strings(&string(3), through("Proxy 1")).unwrap().added.remove(0);
    let before = files::read(&engine.login_file(&made_up)).unwrap();
    engine.check(vec![made_up.clone()]).await.unwrap();
    let a = row(&engine, &made_up);
    println!("made-up login: state={:?} why={:?}", a.state, a.why);
    assert!(a.state == State::Out && files::read(&engine.login_file(&made_up)).unwrap() == before);
    // A number kept free for films, so nobody gets a code. Telegram pretends to send one, and refuses what we enter.
    engine.login_start("+1 202 555 0148", through("Proxy 1")).await.unwrap();
    for _ in 0..2 {
        let why = engine.login_code("12345").await.unwrap_err();
        println!("wrong code: {why}");
        assert!(why.contains("code"));
    }
    engine.login_cancel().await;
    assert!(engine.login_code("12345").await.unwrap_err().contains("Start again"));
    assert_eq!(engine.snapshot().accounts.len(), 2);
}

/// Real Telegram again, for the chats: `cargo test -p omnigram-engine live_chats -- --ignored`. It writes only to the
/// account's own Saved Messages, and deletes everything it wrote.
#[tokio::test]
#[ignore = "needs a real login"]
async fn live_chats() {
    use serde_json::{Value, json};
    let var = |name: &str| std::env::var(name).unwrap_or_else(|_| panic!("set {name}"));
    let folder = Folder::new("live-chats");
    let news: Arc<Mutex<Vec<Value>>> = Arc::default();
    let heard = Arc::clone(&news);
    let engine = Engine::open(&folder.0, move |c| if let Change::Chat(_, n) = c { heard.lock().unwrap().extend(n) }).unwrap();
    engine.add_proxies(&var("OMNIGRAM_LIVE_PROXY")).unwrap();
    let id = engine.add_strings(&var("OMNIGRAM_LIVE_STRING"), through("Proxy 1")).unwrap().added.remove(0);
    let ask = async |v: Value| -> Value {
        let what = v["do"].clone();
        let start = Instant::now();
        let answer = engine.chat(&id, serde_json::from_value(v).unwrap()).await;
        println!("{what}: {} in {} ms", if let Err(e) = &answer { e } else { "ok" }, start.elapsed().as_millis());
        answer.unwrap()
    };
    let list = ask(json!({ "do": "dialogs", "archive": false, "date": 0, "id": 0 })).await;
    let me = format!("u{}", row(&engine, &id).user_id);
    println!("  {} chats, {} people", list["dialogs"].as_array().unwrap().len(), list["peers"].as_array().unwrap().len());
    println!("  folders: {}", ask(json!({ "do": "folders" })).await["is"].as_array().unwrap().len());
    assert!(ask(json!({ "do": "reactions" })).await["is"].as_array().unwrap().len() > 20);
    ask(json!({ "do": "dialog", "peers": [me] })).await;

    // What an earlier run left behind when it failed
    let old = ask(json!({ "do": "search", "peer": me, "q": "Omnigram test", "only": "", "id": 0 })).await;
    let old: Vec<&Value> = old["messages"].as_array().unwrap().iter().filter(|m| m["text"].as_str().unwrap().starts_with("Omnigram test:")).map(|m| &m["id"]).collect();
    if !old.is_empty() {
        ask(json!({ "do": "delete", "peer": me, "ids": old, "all": true })).await;
    }
    let mut wrote = vec![];
    let first = |v: &Value| v["messages"][0].clone();
    let sent = first(&ask(json!({ "do": "send", "peer": me, "text": "Omnigram test: bold", "marks": [{ "t": "bold", "o": 15, "l": 4 }], "silent": true, "id": "4242424242" })).await);
    let text = sent["id"].as_i64().unwrap();
    wrote.push(text);
    assert_eq!((&sent["out"], &sent["marks"][0]["t"], sent["from"] == me.as_str()), (&json!(true), &json!("bold"), true));
    let edited = first(&ask(json!({ "do": "edit", "peer": me, "id": text, "text": "Omnigram test: edited", "marks": [] })).await);
    assert!(edited["text"] == "Omnigram test: edited" && edited["edited"] == true);
    let answer = first(&ask(json!({ "do": "send", "peer": me, "text": "Omnigram test: reply", "marks": [], "reply": text, "silent": true, "id": "4242424243" })).await);
    wrote.push(answer["id"].as_i64().unwrap());
    assert_eq!(answer["reply"]["id"], text);
    ask(json!({ "do": "pin", "peer": me, "id": text, "on": true, "silent": true })).await;
    assert_eq!(ask(json!({ "do": "search", "peer": me, "q": "", "only": "pinned", "id": 0 })).await["messages"][0]["id"], text);
    ask(json!({ "do": "pin", "peer": me, "id": text, "on": false, "silent": true })).await;

    let icon = Path::new(env!("CARGO_MANIFEST_DIR")).join("../icons/128x128@2x.png");
    let ship = async |files: Vec<Value>, plain: bool| {
        let start = Instant::now();
        let shipment = json!({ "peer": me, "files": files, "plain": plain, "text": "Omnigram test: files", "marks": [], "silent": true, "job": "up" });
        let answer = engine.send_files(&id, serde_json::from_value(shipment).unwrap()).await.unwrap();
        println!("sent {} in {} ms", answer["messages"].as_array().unwrap().iter().map(|m| m["media"]["type"].as_str().unwrap_or("?")).collect::<Vec<_>>().join(", "), start.elapsed().as_millis());
        answer
    };
    let picture = || json!({ "file": engine.attach(&icon).unwrap().file, "w": 256, "h": 256 });
    let photo = first(&ship(vec![picture()], false).await);
    let album = ship(vec![picture(), picture()], false).await;
    let big = vec![7u8; 11 << 20];
    let document = first(&ship(vec![json!({ "file": engine.paste("../ten.bin", &big).unwrap().file })], true).await);
    assert!(album["messages"].as_array().unwrap().len() == 2 && album["messages"][0]["group"] == album["messages"][1]["group"] && album["messages"][0]["group"].is_string());
    wrote.extend([&photo, &album["messages"][0], &album["messages"][1], &document].map(|m| m["id"].as_i64().unwrap()));

    let file = photo["media"]["file"].as_str().unwrap();
    for _ in 0..2 {
        let start = Instant::now();
        let served = engine.serve(&id, file, None).await.unwrap();
        println!("picture: {} bytes in {} ms", served.total, start.elapsed().as_millis());
        assert!(served.bytes.starts_with(&[0xff, 0xd8]) && served.bytes.len() == served.total);
    }
    let file = document["media"]["file"].as_str().unwrap();
    let part = engine.serve(&id, file, Some(600_000)).await.unwrap();
    assert!((part.start, part.total) == (600_000, big.len()) && part.bytes.iter().all(|b| *b == 7) && !part.bytes.is_empty());
    let start = Instant::now();
    let name = engine.download(&id, file, folder.0.join("saved"), "down").await.unwrap();
    assert!(name == "_ten.bin" && std::fs::read(engine.downloaded(&id, file).unwrap()).unwrap() == big);
    let steps = news.lock().unwrap().iter().filter(|n| n["k"] == "progress" && n["job"] == "down").count();
    println!("downloaded {name} in {} ms, {steps} steps of progress", start.elapsed().as_millis());

    let page = ask(json!({ "do": "history", "peer": me, "id": 0, "add": 0, "limit": 30 })).await;
    let ids: Vec<i64> = page["messages"].as_array().unwrap().iter().map(|m| m["id"].as_i64().unwrap()).collect();
    assert!(wrote.iter().all(|w| ids.contains(w)));
    for only in ["media", "files", "links", "voice"] {
        ask(json!({ "do": "search", "peer": me, "q": "", "only": only, "id": 0 })).await;
    }
    let stickers = ask(json!({ "do": "stickers" })).await;
    println!("  {} sticker sets, {} recent", stickers["sets"].as_array().unwrap().len(), stickers["recent"].as_array().unwrap().len());
    ask(json!({ "do": "gifs" })).await;
    ask(json!({ "do": "contacts" })).await;
    ask(json!({ "do": "searchAll", "q": "telegram" })).await;
    let channel = ask(json!({ "do": "resolve", "name": "telegram" })).await["is"].as_str().unwrap().to_string();
    let posts = ask(json!({ "do": "history", "peer": channel, "id": 0, "add": 0, "limit": 100 })).await;
    let mut kinds = std::collections::BTreeMap::<&str, usize>::new();
    for m in posts["messages"].as_array().unwrap() {
        *kinds.entry(m["media"]["type"].as_str().unwrap_or("text")).or_default() += 1;
    }
    println!("  a public channel's posts: {kinds:?}");
    let info = ask(json!({ "do": "info", "peer": channel })).await;
    assert!(info["members"].as_i64().unwrap() > 1000);
    // A file from another data centre
    if let Some(m) = posts["messages"].as_array().unwrap().iter().find(|m| m["media"]["type"] == "photo") {
        let served = engine.serve(&id, m["media"]["big"].as_str().unwrap(), None).await.unwrap();
        println!("  a channel's picture: {} bytes", served.total);
    }
    if let Some(video) = posts["messages"].as_array().unwrap().iter().find(|m| m["media"]["type"] == "video") {
        let served = engine.serve(&id, video["media"]["file"].as_str().unwrap(), Some(0)).await.unwrap();
        println!("  a channel's video: {} of {} bytes, {}", served.bytes.len(), served.total, served.mime);
    }
    // The other ways to the same account go over the open connection, or close it first.
    engine.check(vec![id.clone()]).await.unwrap();
    assert!(row(&engine, &id).state == State::Ok && engine.lives.lock().unwrap().len() == 1);
    engine.use_proxies(vec![id.clone()], vec!["Proxy 1".into()]).unwrap();
    assert!(engine.lives.lock().unwrap().is_empty());
    ask(json!({ "do": "delete", "peer": me, "ids": wrote, "all": true })).await;
    let left = ask(json!({ "do": "messages", "peer": me, "ids": wrote })).await;
    assert!(left["messages"].as_array().unwrap().is_empty());
    tokio::time::sleep(Duration::from_secs(1)).await;
    let mut told = std::collections::BTreeMap::<String, usize>::new();
    for n in news.lock().unwrap().iter() {
        *told.entry(n["k"].as_str().unwrap().into()).or_default() += 1;
    }
    println!("told: {told:?}");
}

/// Real Telegram: what it sends by itself reaches the page, also after the connection broke. Messages scheduled in Saved
/// Messages arrive that way.
#[tokio::test]
#[ignore = "needs a real login"]
async fn live_news() {
    use serde_json::{Value, json};
    let var = |name: &str| std::env::var(name).unwrap_or_else(|_| panic!("set {name}"));
    let folder = Folder::new("live-news");
    let news: Arc<Mutex<Vec<Value>>> = Arc::default();
    let heard = Arc::clone(&news);
    let engine = Engine::open(&folder.0, move |c| if let Change::Chat(_, n) = c { heard.lock().unwrap().extend(n) }).unwrap();
    // A door in front of the proxy, so that the connection can be cut
    let line = var("OMNIGRAM_LIVE_PROXY");
    let real = Proxy::parse(&line).unwrap();
    let door = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let here = line.replacen(&format!("{}:{}", real.host, real.port), &door.local_addr().unwrap().to_string(), 1);
    assert_ne!(here, line);
    let open: Arc<Mutex<Vec<tokio::task::AbortHandle>>> = Arc::default();
    let all = Arc::clone(&open);
    tokio::spawn(async move {
        while let Ok((mut from, _)) = door.accept().await {
            let to = (real.host.clone(), real.port);
            all.lock().unwrap().push(tokio::spawn(async move {
                let mut to = tokio::net::TcpStream::connect(to).await.unwrap();
                let _ = tokio::io::copy_bidirectional(&mut from, &mut to).await;
            }).abort_handle());
        }
    });
    engine.add_proxies(&here).unwrap();
    let id = engine.add_strings(&var("OMNIGRAM_LIVE_STRING"), through("Proxy 1")).unwrap().added.remove(0);
    let ask = async |v: Value| engine.chat(&id, serde_json::from_value(v).unwrap()).await.unwrap();
    ask(json!({ "do": "dialogs", "archive": false, "date": 0, "id": 0 })).await;
    let me = format!("u{}", row(&engine, &id).user_id);
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_secs();
    let text = format!("Omnigram test: pushed {now}");
    let schedule = async |at: u64| ask(json!({ "do": "send", "peer": me, "text": text, "marks": [], "silent": true, "at": at, "id": at.to_string() })).await;
    schedule(now + 12).await;
    schedule(now + 24).await;
    let count = || news.lock().unwrap().iter().filter(|n| n["k"] == "message" && n["m"]["text"] == text).map(|n| n["m"]["id"].to_string()).collect::<std::collections::BTreeSet<_>>().len();
    let mut got = [0, 0];
    for (i, n) in got.iter_mut().enumerate() {
        for _ in 0..60 {
            *n = count();
            if *n > i { break }
            tokio::time::sleep(Duration::from_millis(500)).await;
        }
        let cut: Vec<_> = open.lock().unwrap().drain(..).collect();
        println!("heard {n}, now cutting {} connections", cut.len());
        cut.iter().for_each(|c| c.abort());
    }
    let there = ask(json!({ "do": "history", "peer": me, "id": 0, "add": 0, "limit": 8 })).await;
    let ids: Vec<&Value> = there["messages"].as_array().unwrap().iter().filter(|m| m["text"] == text).map(|m| &m["id"]).collect();
    if !ids.is_empty() {
        ask(json!({ "do": "delete", "peer": me, "ids": ids, "all": true })).await;
    }
    println!("at Telegram: {}, news: {:?}", ids.len(), news.lock().unwrap().iter().map(|n| n["k"].to_string()).collect::<Vec<_>>());
    assert_eq!(got, [1, 2], "Telegram delivered them, but the app never heard");
}
