// No console window next to the app on Windows.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::path::{Path, PathBuf};
use std::sync::Arc;

use omnigram_engine::{Account, AddedLogins, AddedProxies, Ask, Attached, BROKEN, Change, Engine, LoginStep, Route, Shipment, Snapshot};
use serde_json::{Value, json};
use tauri::http::{Request, Response, StatusCode, header};
use tauri::ipc::{InvokeBody, Request as Call};
use tauri::{AppHandle, DragDropEvent, Emitter, Manager, State, WindowEvent};
use tauri_plugin_dialog::DialogExt;

/// The engine, or why there is none: the window then says so instead of the app closing without a word.
struct App(Result<Arc<Engine>, String>);
type Answer<T> = Result<T, String>;

impl App {
    /// Runs in a task of its own, so that a panic in the Telegram library becomes an answer the page gets.
    async fn run<T: Send + 'static, F: Future<Output = Answer<T>> + Send + 'static>(&self, job: impl FnOnce(Arc<Engine>) -> F) -> Answer<T> {
        tauri::async_runtime::spawn(job(self.0.clone()?)).await.unwrap_or_else(|_| Err(BROKEN.into()))
    }
}

#[tauri::command]
async fn snapshot(app: State<'_, App>) -> Answer<Snapshot> {
    app.run(async |e| Ok(e.snapshot())).await
}
#[tauri::command]
async fn set_api(app: State<'_, App>, id: String, hash: String) -> Answer<()> {
    app.run(async move |e| e.set_api(&id, &hash)).await
}
#[tauri::command]
async fn add_proxies(app: State<'_, App>, text: String) -> Answer<AddedProxies> {
    app.run(async move |e| e.add_proxies(&text)).await
}
#[tauri::command]
async fn test_proxies(app: State<'_, App>, names: Vec<String>) -> Answer<()> {
    app.run(async move |e| e.test_proxies(names).await).await
}
#[tauri::command]
async fn remove_proxies(app: State<'_, App>, names: Vec<String>) -> Answer<Vec<String>> {
    app.run(async move |e| e.remove_proxies(names)).await
}
#[tauri::command]
async fn restore_proxies(app: State<'_, App>) -> Answer<()> {
    app.run(async |e| e.restore_proxies()).await
}
#[tauri::command]
async fn use_proxies(app: State<'_, App>, ids: Vec<String>, names: Vec<String>) -> Answer<Vec<Account>> {
    app.run(async move |e| e.use_proxies(ids, names)).await
}
#[tauri::command]
async fn add_strings(app: State<'_, App>, text: String, route: Route) -> Answer<AddedLogins> {
    app.run(async move |e| e.add_strings(&text, route)).await
}
#[tauri::command]
async fn check(app: State<'_, App>, ids: Vec<String>) -> Answer<()> {
    app.run(async move |e| e.check(ids).await).await
}
#[tauri::command]
async fn remove(app: State<'_, App>, ids: Vec<String>) -> Answer<Vec<String>> {
    app.run(async move |e| e.remove(ids)).await
}
#[tauri::command]
async fn restore(app: State<'_, App>) -> Answer<()> {
    app.run(async |e| e.restore()).await
}
#[tauri::command]
async fn login_start(app: State<'_, App>, phone: String, route: Route) -> Answer<()> {
    app.run(async move |e| e.login_start(&phone, route).await).await
}
#[tauri::command]
async fn login_code(app: State<'_, App>, code: String) -> Answer<LoginStep> {
    app.run(async move |e| e.login_code(&code).await).await
}
#[tauri::command]
async fn login_password(app: State<'_, App>, password: String) -> Answer<LoginStep> {
    app.run(async move |e| e.login_password(password).await).await
}
#[tauri::command]
async fn login_cancel(app: State<'_, App>) -> Answer<()> {
    app.run(async |e| {
        e.login_cancel().await;
        Ok(())
    })
    .await
}

// ---- chats ----------------------------------------------------------------------------------------------------------

#[tauri::command]
async fn chat(app: State<'_, App>, account: String, ask: Ask) -> Answer<Value> {
    app.run(async move |e| e.chat(&account, ask).await).await
}
#[tauri::command]
async fn send_files(app: State<'_, App>, account: String, shipment: Shipment) -> Answer<Value> {
    app.run(async move |e| e.send_files(&account, shipment).await).await
}
/// Lets the user choose files in the system's own window. The page gets names and sizes, never paths.
#[tauri::command]
async fn pick_files(app: State<'_, App>, window: tauri::WebviewWindow) -> Answer<Vec<Attached>> {
    let (tx, rx) = tokio::sync::oneshot::channel();
    window.dialog().file().set_parent(&window).pick_files(move |files| {
        let _ = tx.send(files);
    });
    let files = rx.await.unwrap_or_default().unwrap_or_default();
    let engine = app.0.clone()?;
    files.into_iter().map(|f| engine.attach(&f.into_path().map_err(|e| e.to_string())?)).collect()
}
/// A pasted picture or a recording: its bytes are the call's body.
#[tauri::command]
async fn paste_file(app: State<'_, App>, call: Call<'_>) -> Answer<Attached> {
    let InvokeBody::Raw(bytes) = call.body() else { return Err("Nothing to paste.".into()) };
    let name = call.headers().get("name").and_then(|n| n.to_str().ok()).unwrap_or("file").to_string();
    app.0.clone()?.paste(&name, bytes)
}
/// Into the user's Downloads folder.
#[tauri::command]
async fn save_file(app: State<'_, App>, handle: AppHandle, account: String, file: String, job: String) -> Answer<String> {
    let folder = handle.path().download_dir().map_err(|e| e.to_string())?.join("Omnigram");
    app.run(async move |e| e.download(&account, &file, folder, &job).await).await
}
#[tauri::command]
async fn show_file(app: State<'_, App>, account: String, file: String) -> Answer<()> {
    let path = app.0.clone()?.downloaded(&account, &file).ok_or("The file isn't there any more. Save it again.")?;
    tauri_plugin_opener::reveal_item_in_dir(path).map_err(|e| e.to_string())
}
#[tauri::command]
async fn cancel_job(app: State<'_, App>, account: String, job: String) -> Answer<()> {
    app.0.clone()?.cancel(&account, &job);
    Ok(())
}
/// In the user's browser. Only addresses of the web, mail and phone: a message must not start a program.
#[tauri::command]
async fn open_link(url: String) -> Answer<()> {
    let kind = url.split(':').next().unwrap_or("").to_lowercase();
    if !["http", "https", "mailto", "tel"].contains(&kind.as_str()) {
        return Err("Omnigram opens only web links.".into());
    }
    tauri_plugin_opener::open_url(url, None::<&str>).map_err(|e| e.to_string())
}

/// `media://<account>/<file>`: the pictures, sounds and videos the page shows.
async fn media(engine: Answer<Arc<Engine>>, request: Request<Vec<u8>>) -> Response<Vec<u8>> {
    let answer = async {
        let path = request.uri().path().trim_start_matches('/').to_string();
        let (account, file) = path.split_once('/').ok_or("No file")?;
        let start = request.headers().get(header::RANGE).and_then(|r| r.to_str().ok()?.strip_prefix("bytes=")?.split('-').next()?.parse().ok());
        Ok::<_, String>((engine?.serve(account, file, start).await?, start.is_some()))
    };
    let response = Response::builder().header(header::ACCESS_CONTROL_ALLOW_ORIGIN, "*").header("X-Content-Type-Options", "nosniff");
    match answer.await {
        Ok((s, asked)) => {
            // Anything else could be a page with a script in it.
            let shown = ["image/jpeg", "image/png", "image/webp", "image/gif", "application/x-tgsticker"].contains(&s.mime.as_str()) || s.mime.starts_with("video/") || s.mime.starts_with("audio/");
            let response = response.header(header::CONTENT_TYPE, if shown { s.mime.as_str() } else { "application/octet-stream" }).header(header::ACCEPT_RANGES, "bytes");
            if asked || s.bytes.len() < s.total {
                let range = format!("bytes {}-{}/{}", s.start, (s.start + s.bytes.len()).saturating_sub(1), s.total);
                response.status(StatusCode::PARTIAL_CONTENT).header(header::CONTENT_RANGE, range).body(s.bytes)
            } else {
                response.header(header::CACHE_CONTROL, "max-age=86400").body(s.bytes)
            }
        }
        Err(why) => response.status(StatusCode::NOT_FOUND).header(header::CONTENT_TYPE, "text/plain; charset=utf-8").body(why.into_bytes()),
    }
    .expect("the headers are fine")
}

/// Files pulled over the window. The page hears where they are and, once dropped, what they are.
fn dragged(window: &tauri::Window, event: &DragDropEvent) {
    let attach = |paths: &[PathBuf]| {
        let engine = window.state::<App>().0.clone()?;
        paths.iter().map(|p: &PathBuf| engine.attach(Path::new(p))).collect::<Answer<Vec<Attached>>>()
    };
    let _ = match event {
        DragDropEvent::Enter { .. } => window.emit("drag", true),
        DragDropEvent::Leave => window.emit("drag", false),
        DragDropEvent::Drop { paths, .. } => window.emit("drop", match attach(paths) { Ok(files) => json!({ "files": files }), Err(why) => json!({ "why": why }) }),
        _ => Ok(()),
    };
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .register_asynchronous_uri_scheme_protocol("media", |context, request, responder| {
            let engine = context.app_handle().state::<App>().0.clone();
            tauri::async_runtime::spawn(async move {
                // In a task of its own: a panic in the Telegram library still gets an answer.
                let gone = || Response::builder().status(StatusCode::INTERNAL_SERVER_ERROR).body(vec![]).expect("no headers");
                responder.respond(tauri::async_runtime::spawn(media(engine, request)).await.unwrap_or_else(|_| gone()));
            });
        })
        .on_window_event(|window, event| if let WindowEvent::DragDrop(event) = event { dragged(window, event) })
        .setup(|app| {
            // OMNIGRAM_DATA: another folder, to try things out without touching the real accounts.
            let root = match std::env::var_os("OMNIGRAM_DATA") {
                Some(path) => PathBuf::from(path),
                None => app.path().app_data_dir()?,
            };
            let page = app.handle().clone();
            let engine = Engine::open(&root, move |change| {
                let _ = match change {
                    Change::Account(row) => page.emit("account", row),
                    Change::Gone(id) => page.emit("gone", id),
                    Change::Proxy(row) => page.emit("proxy", row),
                    Change::Chat(account, news) => page.emit("chat", (account, news)),
                };
            });
            app.manage(App(engine));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            snapshot, set_api, add_proxies, test_proxies, remove_proxies, restore_proxies, use_proxies, add_strings, check, remove, restore, login_start,
            login_code, login_password, login_cancel, chat, send_files, pick_files, paste_file, save_file, show_file, cancel_job, open_link
        ])
        .run(tauri::generate_context!())
        .expect("Omnigram could not start");
}
