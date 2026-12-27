//! Proxies: reading the lines sellers hand out, connecting through one, and the relay that gives the Telegram library
//! (which knows only SOCKS5) every kind of proxy.
use std::pin::pin;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use base64::{Engine as _, engine::general_purpose::STANDARD};
use serde::{Deserialize, Serialize};
use tokio::io::{AsyncReadExt, AsyncWriteExt, copy_bidirectional};
use tokio::net::{TcpListener, TcpStream};
use tokio::task::{AbortHandle, JoinSet};
use tokio::time::timeout;
use tokio_socks::Error as Socks;
use tokio_socks::tcp::{Socks4Stream, Socks5Stream};

const PATIENCE: Duration = Duration::from_secs(10);
const REFUSED: &str = "The proxy refused its login. Check the user name and password.";

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    /// The line didn't say. The first test finds out.
    Auto,
    Socks5,
    Socks4,
    Http,
}

/// Accounts refer to a proxy by its name. No Debug: it holds a login.
#[derive(Clone, Serialize, Deserialize)]
pub struct Proxy {
    pub name: String,
    pub kind: Kind,
    pub host: String,
    pub port: u16,
    pub user: String,
    pub pass: String,
    /// The last test: None = never tested.
    pub ok: Option<bool>,
    pub ms: u32,
    /// Where Telegram sees this proxy, as two letters. Empty = not known.
    #[serde(default)]
    pub country: String,
}

impl Proxy {
    /// One line of a proxy list: host:port, host:port:user:password, user:password@host:port, or any of them as a link.
    pub fn parse(line: &str) -> Option<Proxy> {
        let (scheme, rest) = match line.trim().split_once("://") {
            Some((scheme, rest)) => (scheme.to_lowercase(), rest),
            None => (String::new(), line.trim()),
        };
        let kind = match scheme.as_str() {
            "" => Kind::Auto,
            "socks5" | "socks5h" | "socks" => Kind::Socks5,
            "socks4" | "socks4a" => Kind::Socks4,
            "http" | "https" => Kind::Http,
            _ => return None,
        };
        let rest = rest.trim_end_matches('/');
        let decode = |s: &str| percent_encoding::percent_decode_str(s).decode_utf8().ok().map(String::from);
        let parts: Vec<&str> = rest.splitn(4, ':').collect();
        let number = |s: &str| s.parse::<u16>().ok().filter(|&port| port > 0);
        // The password of host:port:user:password may itself hold ":" or "@".
        let (host, port, user, pass) = if let [host, port, user, pass] = parts[..]
            && !rest.starts_with('[')
            && let Some(port) = number(port)
        {
            (host, port, user.to_string(), pass.to_string())
        } else {
            let (login, address) = rest.rsplit_once('@').unwrap_or(("", rest));
            let (user, pass) = login.split_once(':').unwrap_or((login, ""));
            let (host, port) = address.rsplit_once(':')?;
            (host, number(port)?, decode(user)?, decode(pass)?)
        };
        let host = host.trim_start_matches('[').trim_end_matches(']');
        let clean = |c: char| c.is_ascii_alphanumeric() || ".-_:".contains(c);
        if host.is_empty() || !host.chars().all(clean) {
            return None;
        }
        Some(Proxy { name: String::new(), kind, host: host.into(), port, user, pass, ok: None, ms: 0, country: String::new() })
    }

    /// What makes it a proxy of its own. The password counts: many sellers have one address and one user name for
    /// everything, and choose the way out by the password.
    pub fn key(&self) -> (String, u16, String, String) {
        (self.host.clone(), self.port, self.user.clone(), self.pass.clone())
    }

    /// Connect to `host:port` through the proxy. Says which kind worked. The error never holds the login.
    pub async fn dial(&self, host: &str, port: u16) -> Result<(TcpStream, Kind), String> {
        if self.kind != Kind::Auto {
            return Ok((self.dial_as(self.kind, host, port).await?, self.kind));
        }
        // Both at once: a proxy of the other kind often just stays silent until the time is up.
        let mut socks = pin!(self.dial_as(Kind::Socks5, host, port));
        let mut http = pin!(self.dial_as(Kind::Http, host, port));
        let (failed, why) = tokio::select! {
            answer = &mut socks => match answer { Ok(stream) => return Ok((stream, Kind::Socks5)), Err(why) => (Kind::Socks5, why) },
            answer = &mut http => match answer { Ok(stream) => return Ok((stream, Kind::Http)), Err(why) => (Kind::Http, why) },
        };
        let other = match failed {
            Kind::Socks5 => http.await.map(|stream| (stream, Kind::Http)),
            _ => socks.await.map(|stream| (stream, Kind::Socks5)),
        };
        // Of two reasons, a refused login says most.
        other.map_err(|other| if why == REFUSED { why } else { other })
    }

    async fn dial_as(&self, kind: Kind, host: &str, port: u16) -> Result<TcpStream, String> {
        timeout(PATIENCE, self.handshake(kind, host, port))
            .await
            .unwrap_or_else(|_| Err(format!("The proxy didn't answer within {} seconds.", PATIENCE.as_secs())))
    }

    async fn handshake(&self, kind: Kind, host: &str, port: u16) -> Result<TcpStream, String> {
        let mut stream = TcpStream::connect((self.host.as_str(), self.port))
            .await
            .map_err(|_| "The proxy can't be reached. It may be switched off, or its address is wrong.".to_string())?;
        let socks = |e: Socks| match e {
            Socks::PasswordAuthFailure(_) | Socks::NoAcceptableAuthMethods | Socks::InvalidAuthValues(_) => REFUSED.into(),
            _ => "The proxy answered, but it won't connect to Telegram.".to_string(),
        };
        let to = (host, port);
        match (kind, self.user.is_empty()) {
            (Kind::Socks4, true) => return Ok(Socks4Stream::connect_with_socket(stream, to).await.map_err(socks)?.into_inner()),
            (Kind::Socks4, false) => {
                let s = Socks4Stream::connect_with_userid_and_socket(stream, to, &self.user).await;
                return Ok(s.map_err(socks)?.into_inner());
            }
            (Kind::Socks5, true) => return Ok(Socks5Stream::connect_with_socket(stream, to).await.map_err(socks)?.into_inner()),
            (Kind::Socks5, false) => {
                let s = Socks5Stream::connect_with_password_and_socket(stream, to, &self.user, &self.pass).await;
                return Ok(s.map_err(socks)?.into_inner());
            }
            (Kind::Http | Kind::Auto, _) => {}
        }
        let mut ask = format!("CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n");
        if !self.user.is_empty() {
            ask += &format!("Proxy-Authorization: Basic {}\r\n", STANDARD.encode(format!("{}:{}", self.user, self.pass)));
        }
        let broken = |_| "The proxy closed the connection.".to_string();
        stream.write_all((ask + "\r\n").as_bytes()).await.map_err(broken)?;
        // Byte by byte: whatever follows the answer already belongs to Telegram.
        let mut answer = Vec::new();
        while !answer.ends_with(b"\r\n\r\n") {
            if answer.len() > 8192 {
                return Err("The proxy's answer makes no sense.".into());
            }
            answer.push(stream.read_u8().await.map_err(broken)?);
        }
        match String::from_utf8_lossy(&answer).split_whitespace().nth(1) {
            Some(code) if code.starts_with('2') => Ok(stream),
            Some("407" | "401") => Err(REFUSED.into()),
            Some(code) => Err(format!("The proxy won't connect to Telegram (it answered {}).", code.chars().take(8).collect::<String>())),
            None => Err("The proxy's answer makes no sense.".into()),
        }
    }
}

/// A SOCKS5 door on this computer that leads through one proxy. Only who knows its random password gets in, and it
/// closes, with every connection through it, when dropped. There is no way around the proxy: if that fails, so does this.
pub struct Relay {
    pub url: String,
    problem: Arc<Mutex<Option<String>>>,
    task: AbortHandle,
}

impl Relay {
    pub async fn open(proxy: Proxy) -> std::io::Result<Relay> {
        let mut random = [0u8; 32];
        getrandom::fill(&mut random).map_err(std::io::Error::other)?;
        let word: String = random.iter().map(|b| format!("{b:02x}")).collect();
        let (user, pass) = word.split_at(32);
        let door = TcpListener::bind(("127.0.0.1", 0)).await?;
        let url = format!("socks5://{user}:{pass}@{}", door.local_addr()?);
        let login = [&[1, 32], user.as_bytes(), &[32], pass.as_bytes()].concat();
        let problem = Arc::new(Mutex::new(None));
        let (shared, proxy) = (Arc::clone(&problem), Arc::new((proxy, login)));
        let task = tokio::spawn(async move {
            let mut open = JoinSet::new(); // dropped with this task, and the connections with it
            while let Ok((stream, _)) = door.accept().await {
                while open.try_join_next().is_some() {}
                let (shared, proxy) = (Arc::clone(&shared), Arc::clone(&proxy));
                open.spawn(async move {
                    let _ = serve(stream, &proxy.0, &proxy.1, &shared).await;
                });
            }
        });
        Ok(Relay { url, problem, task: task.abort_handle() })
    }

    /// Why the proxy didn't let the last connection through.
    pub fn problem(&self) -> Option<String> {
        self.problem.lock().unwrap().clone()
    }
}

impl Drop for Relay {
    fn drop(&mut self) {
        self.task.abort();
    }
}

async fn serve(mut from: TcpStream, proxy: &Proxy, login: &[u8], problem: &Mutex<Option<String>>) -> std::io::Result<()> {
    let refuse = || std::io::Error::from(std::io::ErrorKind::PermissionDenied);
    let mut head = [0u8; 2];
    from.read_exact(&mut head).await?;
    let mut methods = vec![0u8; head[1] as usize];
    from.read_exact(&mut methods).await?;
    if head[0] != 5 || !methods.contains(&2) {
        return Err(refuse());
    }
    from.write_all(&[5, 2]).await?;
    let mut given = vec![0u8; login.len()];
    from.read_exact(&mut given).await?;
    if given != login {
        return Err(refuse());
    }
    from.write_all(&[1, 0]).await?;
    let mut ask = [0u8; 4];
    from.read_exact(&mut ask).await?;
    let host = match ask {
        [5, 1, _, 1] => {
            let mut ip = [0u8; 4];
            from.read_exact(&mut ip).await?;
            std::net::Ipv4Addr::from(ip).to_string()
        }
        [5, 1, _, 4] => {
            let mut ip = [0u8; 16];
            from.read_exact(&mut ip).await?;
            std::net::Ipv6Addr::from(ip).to_string()
        }
        _ => return Err(refuse()),
    };
    let port = from.read_u16().await?;
    match proxy.dial(&host, port).await {
        Ok((mut to, _)) => {
            from.write_all(&[5, 0, 0, 1, 0, 0, 0, 0, 0, 0]).await?;
            copy_bidirectional(&mut from, &mut to).await?;
        }
        Err(why) => {
            *problem.lock().unwrap() = Some(why);
            from.write_all(&[5, 1, 0, 1, 0, 0, 0, 0, 0, 0]).await?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(line: &str) -> Option<(Kind, String, u16, String, String)> {
        Proxy::parse(line).map(|p| (p.kind, p.host, p.port, p.user, p.pass))
    }
    fn is(kind: Kind, host: &str, port: u16, user: &str, pass: &str) -> Option<(Kind, String, u16, String, String)> {
        Some((kind, host.into(), port, user.into(), pass.into()))
    }

    #[test]
    fn lines_as_sellers_write_them() {
        assert_eq!(read(" 192.0.2.10:1080 "), is(Kind::Auto, "192.0.2.10", 1080, "", ""));
        assert_eq!(read("192.0.2.10:1080:anna:p@ss:word"), is(Kind::Auto, "192.0.2.10", 1080, "anna", "p@ss:word"));
        assert_eq!(read("http://anna:p%40ss@proxy.example:8080/"), is(Kind::Http, "proxy.example", 8080, "anna", "p@ss"));
        assert_eq!(read("socks5h://[2001:db8::1]:1080"), is(Kind::Socks5, "2001:db8::1", 1080, "", ""));
        for bad in ["", "hello", "192.0.2.10", "192.0.2.10:0", "192.0.2.10:99999", "ftp://192.0.2.10:21", "a b:80", "h\r\nX: y:80"] {
            assert!(read(bad).is_none(), "{bad:?}");
        }
    }

    /// An HTTP proxy that wants "anna:secret" and then answers every connection with "hello" itself.
    async fn http_proxy() -> u16 {
        let door = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = door.local_addr().unwrap().port();
        tokio::spawn(async move {
            while let Ok((mut s, _)) = door.accept().await {
                let mut head = Vec::new();
                while !head.ends_with(b"\r\n\r\n") {
                    match s.read_u8().await {
                        Ok(5) if head.is_empty() => break, // a SOCKS5 greeting: hang up, as real ones do
                        Ok(b) => head.push(b),
                        Err(_) => break,
                    }
                }
                let head = String::from_utf8_lossy(&head).to_string();
                if head.contains("CONNECT 192.0.2.1:443 ") && head.contains(&STANDARD.encode("anna:secret")) {
                    let _ = s.write_all(b"HTTP/1.1 200 OK\r\n\r\nhello").await;
                } else if !head.is_empty() {
                    let _ = s.write_all(b"HTTP/1.1 407 Proxy Authentication Required\r\n\r\n").await;
                }
            }
        });
        port
    }

    #[tokio::test]
    async fn an_unnamed_kind_is_found_out_and_a_wrong_login_is_named() {
        let port = http_proxy().await;
        let good = Proxy::parse(&format!("127.0.0.1:{port}:anna:secret")).unwrap();
        assert_eq!(good.dial("192.0.2.1", 443).await.unwrap().1, Kind::Http);
        let bad = Proxy::parse(&format!("127.0.0.1:{port}:anna:wrong")).unwrap();
        let why = bad.dial("192.0.2.1", 443).await.unwrap_err();
        assert!(why.contains("refused its login") && !why.contains("wrong"), "{why}");
    }

    #[tokio::test]
    async fn the_relay_leads_through_the_proxy_and_only_for_us() {
        let port = http_proxy().await;
        let relay = Relay::open(Proxy::parse(&format!("127.0.0.1:{port}:anna:secret")).unwrap()).await.unwrap();
        let (login, address) = relay.url.strip_prefix("socks5://").unwrap().split_once('@').unwrap();
        let (user, pass) = login.split_once(':').unwrap();
        let mut through = Socks5Stream::connect_with_password(address, "192.0.2.1:443", user, pass).await.unwrap();
        let mut hello = [0u8; 5];
        through.read_exact(&mut hello).await.unwrap();
        assert_eq!(&hello, b"hello");
        assert!(Socks5Stream::connect(address, "192.0.2.1:443").await.is_err());
        assert!(Socks5Stream::connect_with_password(address, "192.0.2.1:443", user, "0".repeat(32).as_str()).await.is_err());

        assert!(Socks5Stream::connect_with_password(address, "192.0.2.2:443", user, pass).await.is_err());
        assert!(relay.problem().unwrap().contains("refused its login"));
        let address = address.to_string();
        drop(relay);
        tokio::time::sleep(Duration::from_millis(50)).await;
        assert!(TcpStream::connect(address).await.is_err());
    }
}
