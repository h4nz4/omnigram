//! A login: the data centre and the key Telegram knows it by. Whoever has it uses the account without a code, so it is
//! never logged, never sent to the page, and lives in a file only this user can read.
use std::path::Path;

use base64::Engine as _;
use base64::alphabet;
use base64::engine::{DecodePaddingMode, GeneralPurpose, GeneralPurposeConfig};
use grammers_session::SessionData;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

/// Session strings come with and without padding, and some writers leave stray bits at the end.
const BASE64: GeneralPurpose = GeneralPurpose::new(
    &alphabet::STANDARD,
    GeneralPurposeConfig::new().with_decode_padding_mode(DecodePaddingMode::Indifferent).with_decode_allow_trailing_bits(true),
);

#[derive(Clone)]
pub struct Login {
    pub dc: i32,
    pub key: [u8; 256],
}

#[derive(Serialize, Deserialize)]
struct Saved {
    dc: i32,
    key: String,
}

impl Login {
    fn new(dc: i32, key: &[u8]) -> Option<Login> {
        let key: [u8; 256] = key.try_into().ok()?;
        (key.iter().any(|&b| b != 0) && (1..=5).contains(&dc)).then_some(Login { dc, key })
    }

    /// The same login always gets the same id, so it can't be added twice.
    pub fn id(&self) -> String {
        Sha256::digest(self.key).iter().take(8).map(|b| format!("{b:02x}")).collect()
    }

    /// A GramJS, Telethon or Pyrogram session string. The address in it is ignored: whoever made the string chose it.
    pub fn from_string(text: &str) -> Result<Login, String> {
        let wrong = || "This isn't a session string from GramJS, Telethon or Pyrogram.".to_string();
        let body = text.strip_prefix('1').unwrap_or(text).replace('-', "+").replace('_', "/");
        let data = BASE64.decode(body).map_err(|_| wrong())?;
        let login = if text.starts_with('1') {
            // GramJS: dc, address length, address, port, key. Telethon: dc, 4 or 16 bytes of address, port, key.
            let named = data.get(1..3).map(|n| 261 + usize::from(u16::from_be_bytes([n[0], n[1]])));
            if ![263, 275].contains(&data.len()) && Some(data.len()) != named {
                return Err(wrong());
            }
            Login::new(data[0].into(), &data[data.len() - 256..])
        } else {
            // Pyrogram: dc, (app id,) test servers?, key, user, bot?. Two older layouts and today's.
            let test = match data.len() {
                263 | 267 => 1,
                271 => 5,
                _ => return Err(wrong()),
            };
            if data[test] != 0 {
                return Err("This login belongs to Telegram's test servers.".into());
            }
            Login::new(data[0].into(), &data[test + 1..test + 257])
        };
        login.ok_or_else(wrong)
    }

    pub fn load(path: &Path) -> Option<Login> {
        let saved: Saved = serde_json::from_str(&crate::files::read(path).ok()?).ok()?;
        let key: Option<Vec<u8>> =
            (0..saved.key.len()).step_by(2).map(|i| u8::from_str_radix(saved.key.get(i..i + 2)?, 16).ok()).collect();
        Login::new(saved.dc, &key?)
    }

    pub fn save(&self, path: &Path) -> std::io::Result<()> {
        let key = self.key.iter().map(|b| format!("{b:02x}")).collect();
        crate::files::write(path, &serde_json::to_string(&Saved { dc: self.dc, key })?)
    }

    pub(crate) fn session(&self) -> SessionData {
        let mut data = SessionData { home_dc: self.dc, ..Default::default() };
        if let Some(option) = data.dc_options.get_mut(&self.dc) {
            option.auth_key = Some(self.key);
        }
        data
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    pub fn telethon(dc: u8, key: &[u8; 256]) -> String {
        format!("1{}", BASE64.encode([&[dc, 149, 154, 167, 51, 1, 187], &key[..]].concat()))
    }

    #[test]
    fn every_kind_of_string() {
        let key: [u8; 256] = std::array::from_fn(|i| (i * 7 + 3) as u8);
        let host = b"venus.web.telegram.org";
        let gramjs = format!("1{}", BASE64.encode([&[2, 0, host.len() as u8], &host[..], &[1, 187], &key[..]].concat()));
        let pyrogram = BASE64.encode([&[2, 0, 0, 8, 0, 0], &key[..], &[0; 8], &[0]].concat());
        let safe = |s: &str| s.replace('+', "-").replace('/', "_").trim_end_matches('=').to_string();
        for text in [telethon(2, &key), gramjs, pyrogram.clone(), safe(&telethon(2, &key)), safe(&pyrogram)] {
            let login = Login::from_string(&text).unwrap();
            assert!(login.dc == 2 && login.key == key);
        }
        let test = BASE64.encode([&[2, 0, 0, 8, 0, 1], &key[..], &[0; 8], &[0]].concat());
        assert!(Login::from_string(&test).err().unwrap().contains("test servers"));
        for bad in ["", "1", "hello", "1AAAA", &telethon(9, &key), &telethon(2, &[0; 256]), "привет"] {
            assert!(Login::from_string(bad).is_err());
        }
    }
}
