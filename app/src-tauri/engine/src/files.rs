//! Every file in the data folder is read and written here.
use std::io::{Error, ErrorKind, Result, Write};
use std::path::{Path, PathBuf};
use std::time::Duration;

/// Windows refuses to touch a file another program has open, usually a virus scanner for a moment.
fn when_free<T>(mut job: impl FnMut() -> Result<T>) -> Result<T> {
    for _ in 0..20 {
        match job() {
            Err(e) if cfg!(windows) && (e.kind() == ErrorKind::PermissionDenied || matches!(e.raw_os_error(), Some(32 | 33))) => {
                std::thread::sleep(Duration::from_millis(50));
            }
            other => return other,
        }
    }
    job()
}

pub fn read(path: &Path) -> Result<String> {
    when_free(|| std::fs::read_to_string(path))
}

/// Written next to the old file and then swapped, so a crash never leaves half a file. Only this user can read it.
pub fn write(path: &Path, text: &str) -> Result<()> {
    write_bytes(path, text.as_bytes())
}

pub fn write_bytes(path: &Path, bytes: &[u8]) -> Result<()> {
    let name = path.file_name().ok_or(Error::from(ErrorKind::InvalidInput))?;
    let fresh = path.with_file_name(format!("{}.tmp", name.to_string_lossy()));
    let mut options = std::fs::OpenOptions::new();
    options.write(true).create(true).truncate(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
    let mut file = options.open(&fresh)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    drop(file);
    when_free(|| std::fs::rename(&fresh, path))
}

pub fn rename(from: &Path, to: &Path) -> Result<()> {
    when_free(|| std::fs::rename(from, to))
}

pub fn folder(path: &Path) -> Result<()> {
    let mut builder = std::fs::DirBuilder::new();
    builder.recursive(true);
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(path)
}

/// A name somebody else chose, made harmless: no folders, no hidden characters, nothing Windows keeps for itself.
pub fn clean(name: &str) -> String {
    let name: String = name.chars().filter(|c| !c.is_control() && !matches!(c, '\u{200e}' | '\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}'))
        .map(|c| if r#"/\:*?"<>|"#.contains(c) { '_' } else { c }).collect();
    let name = name.trim_matches(|c: char| c == '.' || c.is_whitespace());
    let stem = name.split('.').next().unwrap_or("").trim_end().to_uppercase();
    let taken = matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL") || stem.len() == 4 && (stem.starts_with("COM") || stem.starts_with("LPT"));
    // The end of a long name goes, not its ending.
    let (stem, ending) = name.rsplit_once('.').filter(|(_, e)| e.chars().count() <= 10).map_or((name, String::new()), |(s, e)| (s, format!(".{e}")));
    let stem: String = stem.chars().take(120).collect();
    match (stem.is_empty(), taken) {
        (true, _) => format!("file{ending}"),
        (_, true) => format!("_{stem}{ending}"),
        _ => format!("{stem}{ending}"),
    }
}

/// Makes a new file under this name, or under "name (2)" if there is one already.
pub fn free(folder: &Path, name: &str) -> Result<(PathBuf, std::fs::File)> {
    let name = clean(name);
    let (stem, ending) = name.rsplit_once('.').map_or((name.as_str(), String::new()), |(s, e)| (s, format!(".{e}")));
    for n in 1.. {
        let path = folder.join(if n == 1 { name.clone() } else { format!("{stem} ({n}){ending}") });
        match std::fs::OpenOptions::new().write(true).create_new(true).open(&path) {
            Err(e) if e.kind() == ErrorKind::AlreadyExists && n < 10_000 => {}
            other => return other.map(|file| (path, file)),
        }
    }
    unreachable!()
}

/// Up to a megabyte of a file from `start`, where that began, and how long the whole file is.
pub fn piece(path: &Path, start: usize) -> Result<(Vec<u8>, usize, usize)> {
    use std::io::{Read, Seek};
    let mut file = std::fs::File::open(path)?;
    let total = file.metadata()?.len() as usize;
    let start = start.min(total);
    file.seek(std::io::SeekFrom::Start(start as u64))?;
    // A picture is asked for whole, a video in pieces.
    let limit = if total <= 20 << 20 { total } else { 1 << 20 };
    let mut bytes = vec![];
    file.take(limit as u64).read_to_end(&mut bytes)?;
    Ok((bytes, start, total))
}

/// Removes the file again unless it was taken out.
pub struct Unfinished(pub Option<PathBuf>);

impl Drop for Unfinished {
    fn drop(&mut self) {
        if let Some(path) = &self.0 {
            let _ = std::fs::remove_file(path);
        }
    }
}

/// Windows then warns before it runs a program that came from somebody.
pub fn from_the_internet(path: &Path) {
    if cfg!(windows) {
        let _ = std::fs::write(format!("{}:Zone.Identifier", path.display()), "[ZoneTransfer]\r\nZoneId=3\r\n");
    }
}

/// Keeps the pictures of all accounts under `limit` bytes: the ones fetched longest ago go first.
pub fn prune(folder: &Path, limit: u64) {
    let list = |path: &Path| std::fs::read_dir(path).into_iter().flatten().flatten();
    let mut all: Vec<_> = list(folder).flat_map(|account| list(&account.path()).collect::<Vec<_>>())
        .filter_map(|f| f.metadata().ok().map(|m| (m.modified().unwrap_or(std::time::UNIX_EPOCH), m.len(), f.path()))).collect();
    all.sort();
    let mut total: u64 = all.iter().map(|f| f.1).sum();
    for (_, size, path) in all {
        if total <= limit {
            break;
        }
        if std::fs::remove_file(path).is_ok() {
            total -= size;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_from_strangers_stay_in_the_folder() {
        for (from, to) in [("../../evil.exe", "_.._evil.exe"), ("a\u{202e}gpj.exe", "agpj.exe"), ("con.txt", "_con.txt"), ("  ...  ", "file"), ("", "file"), ("C:\\x", "C__x"), ("ok name.pdf", "ok name.pdf")] {
            assert_eq!(clean(from), to);
        }
        assert!(clean(&format!("{}.pdf", "x".repeat(500))).ends_with("x.pdf") && clean(&"y".repeat(500)).len() == 120);
    }
}
