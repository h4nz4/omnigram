//! Telegram's answers as the rows the page shows. A person or chat goes by a key: u = user, g = basic group,
//! c = channel or supergroup, then its number. Files go by a token: where a file really is stays in the engine.
use std::collections::{BTreeSet, HashMap};

use base64::Engine as _;
use base64::prelude::BASE64_STANDARD as B64;
use grammers_client::media::{Downloadable, Photo as AnyPhoto};
use grammers_tl_types::{enums as e, types as t};
use serde_json::{Value, json};

/// Where a file is, and which message to ask again when Telegram says the address is too old.
#[derive(Clone)]
pub struct Spot {
    pub location: e::InputFileLocation,
    pub dc: i32,
    pub size: Option<usize>,
    pub mime: String,
    pub name: String,
    pub from: Option<(String, i32)>,
}

impl Downloadable for Spot {
    fn to_raw_input_location(&self) -> Option<e::InputFileLocation> {
        Some(self.location.clone())
    }
    fn size(&self) -> Option<usize> {
        self.size
    }
    fn dc_id(&self) -> Option<i32> {
        Some(self.dc)
    }
}

pub(crate) struct Known {
    input: Option<e::InputPeer>,
    row: Value,
    name: String,
    /// Telegram sent only a part of it.
    min: bool,
}

/// Everyone and every file one account has come across since Omnigram started.
#[derive(Default)]
pub struct Book {
    pub me: i64,
    pub(crate) peers: HashMap<String, Known>,
    pub files: HashMap<String, Spot>,
    /// Those the page doesn't know yet, or not as they are now.
    pub(crate) fresh: BTreeSet<String>,
}

pub fn key(peer: &e::Peer) -> String {
    match peer {
        e::Peer::User(p) => format!("u{}", p.user_id),
        e::Peer::Chat(p) => format!("g{}", p.chat_id),
        e::Peer::Channel(p) => format!("c{}", p.channel_id),
    }
}

fn stripped(bytes: &[u8]) -> Option<String> {
    let size = t::PhotoStrippedSize { r#type: "i".into(), bytes: bytes.into() }.into();
    let photo = t::Photo { has_stickers: false, id: 0, access_hash: 0, file_reference: vec![], date: 0, sizes: vec![size], video_sizes: None, dc_id: 0 };
    let data = AnyPhoto::from_raw(photo.into()).thumbs().first()?.to_data()?;
    (!data.is_empty()).then(|| format!("data:image/jpeg;base64,{}", B64.encode(data)))
}

fn thumb(sizes: &[e::PhotoSize]) -> Option<String> {
    sizes.iter().find_map(|s| if let e::PhotoSize::PhotoStrippedSize(s) = s { stripped(&s.bytes) } else { None })
}

/// Letter, width, height and bytes of the sizes that can be downloaded, small to large.
fn sizes(all: &[e::PhotoSize]) -> Vec<(String, i32, i32, i32)> {
    let mut found: Vec<_> = all.iter().filter_map(|s| match s {
        e::PhotoSize::Size(s) => Some((s.r#type.clone(), s.w, s.h, s.size)),
        e::PhotoSize::Progressive(s) => Some((s.r#type.clone(), s.w, s.h, s.sizes.last().copied().unwrap_or(0))),
        _ => None,
    }).collect();
    found.sort_by_key(|s| s.1.max(s.2));
    found
}

pub fn seen(status: &Option<e::UserStatus>) -> Value {
    match status {
        Some(e::UserStatus::Online(s)) => json!({ "kind": "online", "at": s.expires }),
        Some(e::UserStatus::Offline(s)) => json!({ "kind": "last", "at": s.was_online }),
        Some(e::UserStatus::Recently(_)) => json!({ "kind": "recently" }),
        Some(e::UserStatus::LastWeek(_)) => json!({ "kind": "week" }),
        Some(e::UserStatus::LastMonth(_)) => json!({ "kind": "month" }),
        _ => json!({ "kind": "long" }),
    }
}

fn handle(username: &Option<String>, all: &Option<Vec<e::Username>>) -> String {
    let active = || all.iter().flatten().find_map(|e::Username::Username(u)| u.active.then(|| u.username.clone()));
    username.clone().or_else(active).unwrap_or_default()
}

pub fn until(settings: &e::PeerNotifySettings) -> i32 {
    let e::PeerNotifySettings::Settings(s) = settings;
    s.mute_until.unwrap_or(0)
}

pub fn reaction(r: &e::Reaction) -> Value {
    match r {
        e::Reaction::Emoji(r) => json!({ "e": r.emoticon }),
        e::Reaction::CustomEmoji(r) => json!({ "doc": r.document_id.to_string() }),
        e::Reaction::Paid => json!({ "e": "⭐", "paid": true }),
        e::Reaction::Empty => Value::Null,
    }
}

pub fn reactions(r: &e::MessageReactions) -> Value {
    let e::MessageReactions::Reactions(r) = r;
    let mine = |row: &t::ReactionCount| row.chosen_order.is_some();
    r.results.iter().map(|e::ReactionCount::Count(c)| {
        let mut row = reaction(&c.reaction);
        row["n"] = c.count.into();
        row["mine"] = mine(c).into();
        row
    }).collect()
}

pub fn results(poll: Option<&e::Poll>, r: &e::PollResults) -> Value {
    let e::PollResults::Results(r) = r;
    let votes = |option: &[u8]| r.results.iter().flatten().find_map(|e::PollAnswerVoters::Voters(v)| (v.option == option).then_some(v));
    let mut row = json!({ "total": r.total_voters, "min": r.min, "solution": r.solution });
    if let Some(results) = &r.results {
        row["votes"] = results.iter().map(|e::PollAnswerVoters::Voters(v)| json!({ "id": B64.encode(&v.option), "n": v.voters, "mine": v.chosen, "right": v.correct })).collect();
    }
    if let Some(e::Poll::Poll(p)) = poll {
        let e::TextWithEntities::Entities(question) = &p.question;
        row["type"] = "poll".into();
        row["id"] = p.id.to_string().into();
        row["title"] = question.text.clone().into();
        row["closed"] = p.closed.into();
        row["quiz"] = p.quiz.into();
        row["many"] = p.multiple_choice.into();
        row["public"] = p.public_voters.into();
        row["answers"] = p.answers.iter().filter_map(|a| {
            let e::PollAnswer::Answer(a) = a else { return None };
            let e::TextWithEntities::Entities(text) = &a.text;
            Some(json!({ "id": B64.encode(&a.option), "text": text.text, "n": votes(&a.option).and_then(|v| v.voters).unwrap_or(0) }))
        }).collect();
    }
    row
}

pub fn entities(all: &Option<Vec<e::MessageEntity>>) -> Value {
    use e::MessageEntity as M;
    let plain = |kind: &str, offset: i32, length: i32| Some(json!({ "t": kind, "o": offset, "l": length }));
    all.iter().flatten().filter_map(|x| match x {
        M::Bold(x) => plain("bold", x.offset, x.length),
        M::Italic(x) => plain("italic", x.offset, x.length),
        M::Underline(x) => plain("under", x.offset, x.length),
        M::Strike(x) => plain("strike", x.offset, x.length),
        M::Code(x) => plain("code", x.offset, x.length),
        M::Pre(x) => Some(json!({ "t": "pre", "o": x.offset, "l": x.length, "v": x.language })),
        M::Spoiler(x) => plain("spoiler", x.offset, x.length),
        M::Blockquote(x) => plain("quote", x.offset, x.length),
        M::Url(x) => plain("url", x.offset, x.length),
        M::Email(x) => plain("email", x.offset, x.length),
        M::Phone(x) => plain("phone", x.offset, x.length),
        M::Mention(x) => plain("mention", x.offset, x.length),
        M::Hashtag(x) => plain("tag", x.offset, x.length),
        M::Cashtag(x) => plain("tag", x.offset, x.length),
        M::BotCommand(x) => plain("command", x.offset, x.length),
        M::TextUrl(x) => Some(json!({ "t": "link", "o": x.offset, "l": x.length, "v": x.url })),
        M::MentionName(x) => Some(json!({ "t": "person", "o": x.offset, "l": x.length, "v": format!("u{}", x.user_id) })),
        M::CustomEmoji(x) => Some(json!({ "t": "emoji", "o": x.offset, "l": x.length, "v": x.document_id.to_string() })),
        _ => None,
    }).collect()
}

/// A voice message's shape: five bits for each bar.
fn bars(packed: &[u8]) -> Vec<u8> {
    (0..packed.len() * 8 / 5).map(|i| {
        let (at, shift) = (i * 5 / 8, i * 5 % 8);
        let two = u16::from(packed[at]) | u16::from(packed.get(at + 1).copied().unwrap_or(0)) << 8;
        (two >> shift) as u8 & 31
    }).collect()
}
/// The other way round, for a message recorded here.
pub fn pack(bars: &[u8]) -> Vec<u8> {
    let mut packed = vec![0u8; (bars.len() * 5).div_ceil(8)];
    for (i, bar) in bars.iter().enumerate() {
        let (at, two) = (i * 5 / 8, u16::from(bar & 31) << (i * 5 % 8));
        packed[at] |= two as u8;
        if two > 255 { packed[at + 1] |= (two >> 8) as u8; }
    }
    packed
}

impl Book {
    /// The people and chats that come with every answer.
    pub fn meet(&mut self, users: &[e::User], chats: &[e::Chat]) {
        for u in users {
            let e::User::User(u) = u else { continue };
            let name = match (u.deleted, format!("{} {}", u.first_name.as_deref().unwrap_or(""), u.last_name.as_deref().unwrap_or(""))) {
                (true, _) => "Deleted Account".into(),
                (_, name) if name.trim().is_empty() => u.phone.clone().map_or("No name".into(), |p| format!("+{p}")),
                (_, name) => name.trim().to_string(),
            };
            let (photo, small) = match &u.photo {
                Some(e::UserProfilePhoto::Photo(p)) => (Some((p.photo_id, p.dc_id)), p.stripped_thumb.as_deref().and_then(stripped)),
                _ => (None, None),
            };
            let row = json!({
                "kind": if u.bot { "bot" } else { "user" }, "name": name, "first": u.first_name, "username": handle(&u.username, &u.usernames),
                "phone": u.phone, "me": u.is_self, "deleted": u.deleted, "contact": u.contact, "verified": u.verified, "premium": u.premium,
                "fake": u.scam || u.fake, "seen": seen(&u.status), "thumb": small, "post": !u.deleted, "service": u.support || u.id == 777000,
            });
            let input = if u.is_self { Some(e::InputPeer::PeerSelf) } else {
                u.access_hash.filter(|_| !u.min).map(|access_hash| t::InputPeerUser { user_id: u.id, access_hash }.into())
            };
            self.keep(format!("u{}", u.id), Known { input, row, name, min: u.min }, photo);
        }
        for c in chats {
            let small = |photo: &e::ChatPhoto| match photo {
                e::ChatPhoto::Photo(p) => (Some((p.photo_id, p.dc_id)), p.stripped_thumb.as_deref().and_then(stripped)),
                e::ChatPhoto::Empty => (None, None),
            };
            let silent = |rights: &Option<e::ChatBannedRights>| rights.as_ref().is_some_and(|e::ChatBannedRights::Rights(r)| r.send_messages);
            match c {
                e::Chat::Chat(c) => {
                    let (photo, thumb) = small(&c.photo);
                    let admin = c.creator || c.admin_rights.is_some();
                    let gone = c.left || c.deactivated;
                    let row = json!({
                        "kind": "group", "name": c.title, "members": c.participants_count, "thumb": thumb, "left": gone, "locked": c.noforwards,
                        "post": !gone && (admin || !silent(&c.default_banned_rights)), "admin": admin, "drop": admin, "pin": admin, "moved": c.migrated_to.is_some(),
                    });
                    let input = Some(t::InputPeerChat { chat_id: c.id }.into());
                    self.keep(format!("g{}", c.id), Known { input, row, name: c.title.clone(), min: false }, photo);
                }
                e::Chat::Channel(c) => {
                    let (photo, thumb) = small(&c.photo);
                    let rights = c.admin_rights.as_ref().map(|e::ChatAdminRights::Rights(r)| r);
                    let may = |right: fn(&t::ChatAdminRights) -> bool| c.creator || rights.is_some_and(right);
                    let admin = c.creator || rights.is_some();
                    let post = if c.broadcast { may(|r| r.post_messages) } else {
                        (!c.left || !c.join_to_send && c.has_link) && (admin || !silent(&c.banned_rights) && !silent(&c.default_banned_rights))
                    };
                    let row = json!({
                        "kind": if c.broadcast { "channel" } else { "group" }, "name": c.title, "username": handle(&c.username, &c.usernames), "members": c.participants_count,
                        "verified": c.verified, "fake": c.scam || c.fake, "thumb": thumb, "left": c.left, "locked": c.noforwards, "post": post, "admin": admin,
                        "drop": may(|r| r.delete_messages), "pin": may(|r| if r.post_messages { r.edit_messages } else { r.pin_messages }), "asks": c.join_request, "topics": c.forum,
                    });
                    let input = c.access_hash.filter(|_| !c.min).map(|access_hash| t::InputPeerChannel { channel_id: c.id, access_hash }.into());
                    self.keep(format!("c{}", c.id), Known { input, row, name: c.title.clone(), min: c.min }, photo);
                }
                e::Chat::Forbidden(c) => self.closed(format!("g{}", c.id), &c.title, t::InputPeerChat { chat_id: c.id }.into(), false),
                e::Chat::ChannelForbidden(c) => {
                    self.closed(format!("c{}", c.id), &c.title, t::InputPeerChannel { channel_id: c.id, access_hash: c.access_hash }.into(), c.broadcast);
                }
                _ => {}
            }
        }
    }

    /// A chat this account was removed from.
    fn closed(&mut self, key: String, title: &str, input: e::InputPeer, channel: bool) {
        let row = json!({ "kind": if channel { "channel" } else { "group" }, "name": title, "left": true, "shut": true, "post": false });
        self.keep(key, Known { input: Some(input), row, name: title.into(), min: false }, None);
    }

    fn keep(&mut self, key: String, mut new: Known, photo: Option<(i64, i32)>) {
        let old = self.peers.get(&key);
        if new.min && old.is_some_and(|o| !o.min) {
            return; // what is known already is more
        }
        if new.input.is_none() {
            new.input = old.and_then(|o| o.input.clone());
        }
        new.row["id"] = key.clone().into();
        if let (Some((photo_id, dc)), Some(peer)) = (photo, &new.input) {
            let token = format!("a{key}.{photo_id}");
            new.row["photo"] = token.clone().into();
            for (big, token) in [(false, token.clone()), (true, format!("{token}.big"))] {
                let location = t::InputPeerPhotoFileLocation { big, peer: peer.clone(), photo_id }.into();
                self.files.insert(token, Spot { location, dc, size: None, mime: "image/jpeg".into(), name: String::new(), from: None });
            }
        }
        if old.is_none_or(|o| o.row != new.row) {
            self.fresh.insert(key.clone());
        }
        self.peers.insert(key, new);
    }

    /// Those that are new or changed since the last call.
    pub fn news(&mut self) -> Vec<Value> {
        std::mem::take(&mut self.fresh).iter().filter_map(|k| Some(self.peers.get(k)?.row.clone())).collect()
    }

    pub fn input(&self, key: &str) -> Result<e::InputPeer, String> {
        self.peers.get(key).and_then(|k| k.input.clone()).ok_or_else(|| "Telegram hasn't told this account who that is. Search for them first.".into())
    }

    pub fn name(&self, key: &str) -> String {
        self.peers.get(key).map_or_else(|| "Somebody".into(), |k| k.name.clone())
    }

    pub fn is_channel(&self, key: &str) -> bool {
        self.peers.get(key).is_some_and(|k| k.row["kind"] == "channel")
    }

    // ---- files --------------------------------------------------------------------------------------------------------

    fn photo(&mut self, photo: &e::Photo, from: &Option<(String, i32)>) -> Option<Value> {
        let e::Photo::Photo(p) = photo else { return None };
        let all = sizes(&p.sizes);
        let big = all.last()?;
        // Big enough for a message on a sharp screen; the viewer takes the largest.
        let small = all.iter().find(|s| s.1.max(s.2) >= 640).unwrap_or(big);
        for s in [small, big] {
            let location = t::InputPhotoFileLocation { id: p.id, access_hash: p.access_hash, file_reference: p.file_reference.clone(), thumb_size: s.0.clone() }.into();
            let spot = Spot { location, dc: p.dc_id, size: Some(s.3 as usize), mime: "image/jpeg".into(), name: format!("photo_{}.jpg", p.id), from: from.clone() };
            self.files.insert(format!("p{}.{}", p.id, s.0), spot);
        }
        Some(json!({ "type": "photo", "file": format!("p{}.{}", p.id, small.0), "big": format!("p{}.{}", p.id, big.0), "w": big.1, "h": big.2, "thumb": thumb(&p.sizes) }))
    }

    pub fn document(&mut self, document: &e::Document, from: &Option<(String, i32)>) -> Option<Value> {
        use e::DocumentAttribute as A;
        let e::Document::Document(d) = document else { return None };
        let spot = |thumb_size: String, size: i64, mime: &str, name: String| Spot {
            location: t::InputDocumentFileLocation { id: d.id, access_hash: d.access_hash, file_reference: d.file_reference.clone(), thumb_size }.into(),
            dc: d.dc_id, size: Some(size as usize), mime: mime.into(), name, from: from.clone(),
        };
        let file = format!("d{}", d.id);
        let mut row = json!({ "type": "file", "file": file, "size": d.size, "mime": d.mime_type });
        let mut name = String::new();
        let (mut animated, mut kind) = (false, "file");
        for a in &d.attributes {
            match a {
                A::Filename(a) => name = a.file_name.clone(),
                A::Animated => animated = true,
                A::ImageSize(a) => (row["w"], row["h"]) = (a.w.into(), a.h.into()),
                A::Video(a) => {
                    kind = if a.round_message { "round" } else { "video" };
                    (row["w"], row["h"], row["dur"]) = (a.w.into(), a.h.into(), a.duration.into());
                }
                // Telegram adds this to round videos with sound too (seen live).
                A::Audio(a) if kind == "file" => {
                    kind = if a.voice { "voice" } else { "audio" };
                    (row["dur"], row["title"], row["by"]) = (a.duration.into(), json!(a.title), json!(a.performer));
                    row["bars"] = json!(a.waveform.as_deref().map(bars));
                }
                A::Sticker(a) => {
                    kind = "sticker";
                    row["emoji"] = a.alt.clone().into();
                    row["set"] = set_id(&a.stickerset);
                }
                A::CustomEmoji(a) => {
                    kind = "sticker";
                    row["emoji"] = a.alt.clone().into();
                    row["mono"] = a.text_color.into();
                }
                _ => {}
            }
        }
        if animated && matches!(kind, "video" | "file") {
            kind = if d.mime_type == "image/gif" { "file" } else { "gif" };
        }
        row["type"] = kind.into();
        row["name"] = name.clone().into();
        if let Some(sizes_of) = &d.thumbs {
            row["thumb"] = json!(thumb(sizes_of));
            if let Some(s) = sizes(sizes_of).last() {
                row["cover"] = format!("{file}.{}", s.0).into();
                let mime = if kind == "sticker" { "image/webp" } else { "image/jpeg" };
                self.files.insert(format!("{file}.{}", s.0), spot(s.0.clone(), s.3.into(), mime, String::new()));
            }
        }
        self.files.insert(file, spot(String::new(), d.size, &d.mime_type, name));
        Some(row)
    }

    /// Something in the files list that Telegram can send again as it is: a sticker, a GIF.
    pub fn again(&self, file: &str) -> Option<e::InputDocument> {
        match &self.files.get(file)?.location {
            e::InputFileLocation::InputDocumentFileLocation(l) => {
                Some(t::InputDocument { id: l.id, access_hash: l.access_hash, file_reference: l.file_reference.clone() }.into())
            }
            _ => None,
        }
    }

    pub fn media(&mut self, media: &e::MessageMedia, from: &Option<(String, i32)>) -> Value {
        use e::MessageMedia as M;
        let label = |text: &str| json!({ "type": "other", "label": text });
        let place = |geo: &e::GeoPoint| if let e::GeoPoint::Point(g) = geo { json!({ "lat": g.lat, "long": g.long }) } else { json!({}) };
        let mut row = match media {
            M::Empty => return Value::Null,
            M::Photo(m) => m.photo.as_ref().and_then(|p| self.photo(p, from)).unwrap_or_else(|| label(if m.ttl_seconds.is_some() { "A photo that has disappeared" } else { "Photo" })),
            M::Document(m) => m.document.as_ref().and_then(|d| self.document(d, from)).unwrap_or_else(|| label(if m.ttl_seconds.is_some() { "A video that has disappeared" } else { "File" })),
            M::WebPage(m) => {
                let e::WebPage::Page(w) = &m.webpage else { return Value::Null };
                let photo = w.photo.as_ref().and_then(|p| self.photo(p, from));
                let doc = w.document.as_ref().and_then(|d| self.document(d, from));
                json!({
                    "type": "page", "id": w.id.to_string(), "url": w.url, "site": w.site_name, "title": w.title, "text": w.description, "photo": photo, "doc": doc,
                    "large": !m.force_small_media && (m.force_large_media || w.has_large_media),
                })
            }
            M::Contact(m) => json!({ "type": "contact", "name": format!("{} {}", m.first_name, m.last_name).trim(), "phone": m.phone_number, "who": (m.user_id != 0).then(|| format!("u{}", m.user_id)) }),
            M::Geo(m) => json!({ "type": "place", "title": "Location", "at": place(&m.geo) }),
            M::GeoLive(m) => json!({ "type": "place", "title": "Live location", "at": place(&m.geo) }),
            M::Venue(m) => json!({ "type": "place", "title": m.title, "text": m.address, "at": place(&m.geo) }),
            M::Poll(m) => results(Some(&m.poll), &m.results),
            M::Dice(m) => json!({ "type": "dice", "emoji": m.emoticon, "value": m.value }),
            M::Game(m) => {
                let e::Game::Game(g) = &m.game;
                json!({ "type": "other", "label": format!("Game: {}", g.title), "text": g.description, "photo": self.photo(&g.photo, from) })
            }
            M::Invoice(m) => json!({ "type": "other", "label": m.title, "text": m.description }),
            M::PaidMedia(m) => label(&format!("Paid media, {} stars", m.stars_amount)),
            M::ToDo(m) => {
                let e::TodoList::List(list) = &m.todo;
                let done: Vec<i32> = m.completions.iter().flatten().map(|e::TodoCompletion::Completion(c)| c.id).collect();
                let e::TextWithEntities::Entities(title) = &list.title;
                json!({ "type": "todo", "title": title.text, "list": list.list.iter().map(|e::TodoItem::Item(i)| {
                    let e::TextWithEntities::Entities(text) = &i.title;
                    json!({ "text": text.text, "done": done.contains(&i.id) })
                }).collect::<Value>() })
            }
            M::Story(m) => label(&format!("Story from {}", self.name(&key(&m.peer)))),
            M::Giveaway(_) | M::GiveawayResults(_) => label("Giveaway"),
            _ => label("Something this version of Omnigram can't show"),
        };
        if matches!(media, M::Photo(t::MessageMediaPhoto { spoiler: true, .. }) | M::Document(t::MessageMediaDocument { spoiler: true, .. })) {
            row["spoiler"] = true.into();
        }
        row
    }

    // ---- messages -----------------------------------------------------------------------------------------------------

    pub fn message(&mut self, message: &e::Message) -> Option<Value> {
        match message {
            e::Message::Empty(_) => None,
            e::Message::Service(m) => {
                let peer = key(&m.peer_id);
                let from = self.sender(&m.from_id, &m.peer_id, m.out);
                let photo = match &m.action {
                    e::MessageAction::ChatEditPhoto(a) => self.photo(&a.photo, &Some((peer.clone(), m.id))),
                    _ => None,
                };
                Some(json!({ "id": m.id, "peer": peer, "from": from, "out": m.out, "date": m.date, "text": "", "action": self.action(&m.action, &from, &peer), "media": photo, "mentioned": m.mentioned }))
            }
            e::Message::Message(m) => {
                let peer = key(&m.peer_id);
                let at = Some((peer.clone(), m.id));
                if let (Some(from), Some(chat)) = (&m.from_id, self.peers.get(&peer).and_then(|k| k.input.clone())) {
                    // Known only through this message: Telegram takes the message as the introduction.
                    if let (e::Peer::User(u), Some(Known { input: input @ None, .. })) = (from, self.peers.get_mut(&key(from))) {
                        *input = Some(t::InputPeerUserFromMessage { peer: chat, msg_id: m.id, user_id: u.user_id }.into());
                    }
                }
                let mut media = m.media.as_ref().map_or(Value::Null, |x| self.media(x, &at));
                if m.rich_message.is_some() && m.message.is_empty() && media.is_null() {
                    media = json!({ "type": "other", "label": "Something this version of Omnigram can't show" });
                }
                // Telegram doesn't mark notes to oneself as sent.
                let out = m.out || peer == format!("u{}", self.me) && m.fwd_from.is_none();
                Some(json!({
                    "id": m.id, "peer": peer, "from": self.sender(&m.from_id, &m.peer_id, out), "out": out, "date": m.date, "edited": m.edit_date.is_some() && !m.edit_hide,
                    "text": m.message, "marks": entities(&m.entities), "media": media, "reply": m.reply_to.as_ref().and_then(|r| self.reply(r)), "fwd": m.fwd_from.as_ref().map(|f| self.forward(f)),
                    "views": m.views, "comments": m.replies.as_ref().and_then(|e::MessageReplies::Replies(r)| (r.comments).then_some(r.replies)), "sign": m.post_author, "group": m.grouped_id.map(|g| g.to_string()),
                    "reactions": m.reactions.as_ref().map(reactions), "keys": m.reply_markup.as_ref().map(keys), "pinned": m.pinned, "silent": m.silent, "locked": m.noforwards,
                    "mentioned": m.mentioned, "unheard": m.media_unread, "via": m.via_bot_id.map(|id| self.name(&format!("u{id}"))),
                }))
            }
        }
    }

    pub fn messages(&mut self, all: &[e::Message]) -> Vec<Value> {
        all.iter().filter_map(|m| self.message(m)).collect()
    }

    fn sender(&self, from: &Option<e::Peer>, peer: &e::Peer, out: bool) -> String {
        match (from, peer) {
            (Some(from), _) => key(from),
            (None, e::Peer::User(_)) if out => format!("u{}", self.me),
            _ => key(peer),
        }
    }

    fn reply(&self, reply: &e::MessageReplyHeader) -> Option<Value> {
        let e::MessageReplyHeader::Header(r) = reply else { return None };
        if r.forum_topic && r.reply_to_top_id.is_none() {
            return None; // that is only the topic it was written in
        }
        Some(json!({ "id": r.reply_to_msg_id?, "peer": r.reply_to_peer_id.as_ref().map(key), "quote": r.quote_text }))
    }

    fn forward(&self, forward: &e::MessageFwdHeader) -> Value {
        let e::MessageFwdHeader::Header(f) = forward;
        let from = f.from_id.as_ref().map(key);
        let name = f.from_name.clone().unwrap_or_else(|| from.as_deref().map_or("Somebody".into(), |k| self.name(k)));
        json!({ "from": from, "name": name, "post": f.channel_post, "date": f.date })
    }

    /// The line in the middle: who did what.
    fn action(&self, action: &e::MessageAction, from: &str, peer: &str) -> String {
        use e::MessageAction as A;
        let who = self.name(from);
        let channel = self.is_channel(peer);
        let place = if channel { "channel" } else { "group" };
        let names = |ids: &[i64]| ids.iter().map(|id| self.name(&format!("u{id}"))).collect::<Vec<_>>().join(", ");
        let long = |seconds: i32| match seconds { 0..60 => format!("{seconds} seconds"), 60..3600 => format!("{} minutes", seconds / 60), 3600..86400 => format!("{} hours", seconds / 3600), _ => format!("{} days", seconds / 86400) };
        match action {
            A::ChatCreate(a) => format!("{who} created the group “{}”", a.title),
            A::ChannelCreate(_) => format!("The {place} was created"),
            A::ChatEditTitle(a) if channel => format!("The channel is now called “{}”", a.title),
            A::ChatEditTitle(a) => format!("{who} changed the group name to “{}”", a.title),
            A::ChatEditPhoto(_) if channel => "The channel photo was changed".into(),
            A::ChatEditPhoto(_) => format!("{who} changed the group photo"),
            A::ChatDeletePhoto => format!("{who} removed the {place} photo"),
            A::ChatAddUser(a) if a.users.len() == 1 && format!("u{}", a.users[0]) == from => format!("{who} joined the group"),
            A::ChatAddUser(a) => format!("{who} added {}", names(&a.users)),
            A::ChatDeleteUser(a) if format!("u{}", a.user_id) == from => format!("{who} left the group"),
            A::ChatDeleteUser(a) => format!("{who} removed {}", names(&[a.user_id])),
            A::ChatJoinedByLink(_) => format!("{who} joined the group through an invite link"),
            A::ChatJoinedByRequest => format!("{who} was accepted into the {place}"),
            A::ChatMigrateTo(_) | A::ChannelMigrateFrom(_) => "The group became a supergroup".into(),
            A::PinMessage => format!("{who} pinned a message"),
            A::HistoryClear => "The history was cleared".into(),
            A::GameScore(a) => format!("{who} scored {}", a.score),
            A::PhoneCall(a) => {
                let kind = if a.video { "Video call" } else { "Call" };
                match (&a.reason, a.duration) {
                    (Some(e::PhoneCallDiscardReason::Missed), _) => format!("Missed {}", kind.to_lowercase()),
                    (Some(e::PhoneCallDiscardReason::Busy), _) => format!("Declined {}", kind.to_lowercase()),
                    (_, Some(d)) => format!("{kind}, {}", long(d)),
                    _ => kind.into(),
                }
            }
            A::ScreenshotTaken => format!("{who} took a screenshot"),
            A::CustomAction(a) => a.message.clone(),
            A::BotAllowed(_) => "You allowed this bot to message you".into(),
            A::ContactSignUp => format!("{who} joined Telegram"),
            A::GroupCall(a) => a.duration.map_or_else(|| format!("{who} started a video chat"), |d| format!("Video chat ended, {}", long(d))),
            A::GroupCallScheduled(_) => format!("{who} scheduled a video chat"),
            A::InviteToGroupCall(a) => format!("{who} invited {} to the video chat", names(&a.users)),
            A::ConferenceCall(a) => if a.missed { "Missed group call".into() } else { "Group call".into() },
            A::SetMessagesTtl(a) if a.period == 0 => format!("{who} turned off automatic deletion"),
            A::SetMessagesTtl(a) => format!("{who} set messages to delete themselves after {}", long(a.period)),
            A::SetChatTheme(_) => format!("{who} changed the chat theme"),
            A::SetChatWallPaper(_) => format!("{who} set a new background for this chat"),
            A::TopicCreate(a) => format!("The topic “{}” was created", a.title),
            A::TopicEdit(a) => a.title.as_ref().map_or_else(|| format!("{who} changed the topic"), |t| format!("{who} renamed the topic to “{t}”")),
            A::GiftPremium(_) | A::GiftCode(_) => format!("{who} gave Telegram Premium"),
            A::GiftStars(a) => format!("{who} gave {} stars", a.stars),
            A::StarGift(_) | A::StarGiftUnique(_) => format!("{who} sent a gift"),
            A::BoostApply(a) => format!("{who} boosted the group {} times", a.boosts),
            A::GiveawayLaunch(_) => format!("{who} started a giveaway"),
            A::GiveawayResults(a) => format!("{} winners of the giveaway were chosen", a.winners_count),
            A::PaymentSent(_) => "Payment sent".into(),
            _ => format!("{who} did something this version of Omnigram can't show"),
        }
    }

    pub fn draft(&self, draft: &e::DraftMessage) -> Value {
        match draft {
            e::DraftMessage::Message(d) => {
                let reply = match &d.reply_to { Some(e::InputReplyTo::Message(r)) => Some(r.reply_to_msg_id), _ => None };
                json!({ "text": d.message, "marks": entities(&d.entities), "reply": reply })
            }
            e::DraftMessage::Empty(_) => Value::Null,
        }
    }

    /// The chat list. `messages` holds the last message of each.
    pub fn dialogs(&mut self, dialogs: &[e::Dialog], messages: &[e::Message]) -> Vec<Value> {
        let tops: HashMap<(String, i32), Value> = self.messages(messages).into_iter().map(|m| ((m["peer"].as_str().unwrap_or("").into(), m["id"].as_i64().unwrap_or(0) as i32), m)).collect();
        dialogs.iter().filter_map(|d| {
            let e::Dialog::Dialog(d) = d else { return None };
            let peer = key(&d.peer);
            Some(json!({
                "top": tops.get(&(peer.clone(), d.top_message)), "peer": peer, "pinned": d.pinned, "marked": d.unread_mark, "unread": d.unread_count, "mentions": d.unread_mentions_count,
                "readIn": d.read_inbox_max_id, "readOut": d.read_outbox_max_id, "mute": until(&d.notify_settings), "archived": d.folder_id == Some(1), "draft": d.draft.as_ref().map(|x| self.draft(x)),
            }))
        }).collect()
    }
}

pub fn set_id(set: &e::InputStickerSet) -> Value {
    match set {
        e::InputStickerSet::Id(s) => json!({ "id": s.id.to_string(), "hash": s.access_hash.to_string() }),
        _ => Value::Null,
    }
}

fn keys(markup: &e::ReplyMarkup) -> Value {
    use e::InlineButtonType as I;
    use e::ReplyMarkup as R;
    match markup {
        R::ReplyKeyboardHide(_) => json!({ "kind": "hide" }),
        R::ReplyKeyboardForceReply(k) => json!({ "kind": "reply", "hint": k.placeholder }),
        R::ReplyKeyboardMarkup(k) => json!({
            "kind": "keyboard", "once": k.single_use, "hint": k.placeholder,
            "rows": k.rows.iter().map(|e::KeyboardButtonRow::Row(r)| r.buttons.iter().map(|e::KeyboardButton::Button(b)| {
                json!({ "text": b.text, "do": if matches!(b.r#type, e::ButtonType::Default) { "text" } else { "other" } })
            }).collect::<Value>()).collect::<Value>(),
        }),
        R::ReplyInlineMarkup(k) => json!({
            "kind": "inline",
            "rows": k.rows.iter().map(|e::KeyboardInlineButtonRow::Row(r)| r.buttons.iter().map(|e::KeyboardInlineButton::Button(b)| {
                let (what, value) = match &b.r#type {
                    I::Url(x) => ("url", x.url.clone()),
                    I::UrlAuth(x) => ("url", x.url.clone()),
                    I::Callback(x) if !x.requires_password => ("press", B64.encode(&x.data)),
                    I::Copy(x) => ("copy", x.copy_text.clone()),
                    I::UserProfile(x) => ("person", format!("u{}", x.user_id)),
                    _ => ("other", String::new()),
                };
                json!({ "text": b.text, "do": what, "v": value })
            }).collect::<Value>()).collect::<Value>(),
        }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_voice_messages_bars_are_unpacked() {
        // 31, 0, 31, 0 ... in five-bit groups, lowest bit first
        assert_eq!(bars(&[0b0001_1111, 0b0111_1100, 0, 0, 0]), [31, 0, 31, 0, 0, 0, 0, 0]);
        assert_eq!(bars(&[]), [0u8; 0]);
        let wave: Vec<u8> = (0..96).map(|i| i % 32).collect();
        assert_eq!(bars(&pack(&wave)), wave);
    }

    #[test]
    fn a_round_video_with_sound_stays_round() {
        let video = t::DocumentAttributeVideo { round_message: true, supports_streaming: false, nosound: false, duration: 5.0, w: 384, h: 384, preload_prefix_size: None, video_start_ts: None, video_codec: None };
        let sound = t::DocumentAttributeAudio { voice: false, duration: 5, title: None, performer: None, waveform: None };
        for attributes in [vec![video.clone().into(), sound.clone().into()], vec![sound.into(), video.into()]] {
            let document = t::Document { id: 1, access_hash: 1, file_reference: vec![], date: 0, mime_type: "video/mp4".into(), size: 1, thumbs: None, video_thumbs: None, dc_id: 2, attributes };
            assert_eq!(Book::default().document(&document.into(), &None).unwrap()["type"], "round");
        }
    }

    #[test]
    fn half_known_people_never_replace_known_ones() {
        let user = |min: bool, name: &str| {
            let mut u = person(5, name);
            u.min = min;
            e::User::User(u)
        };
        let mut book = Book::default();
        book.meet(&[user(true, "Half")], &[]);
        assert!(book.input("u5").is_err() && book.name("u5") == "Half");
        book.meet(&[user(false, "Whole")], &[]);
        assert!(book.input("u5").is_ok());
        assert_eq!(book.news().len(), 1);
        book.meet(&[user(true, "Half")], &[]);
        assert!(book.input("u5").is_ok() && book.name("u5") == "Whole" && book.news().is_empty());
    }

    fn person(id: i64, name: &str) -> t::User {
        use grammers_tl_types::Deserializable;
        // flags: first_name and access_hash; then id, hash and name, as Telegram sends them
        let mut bytes = vec![];
        for word in [0xb1b8cc83u32, 0b11, 0] {
            bytes.extend(word.to_le_bytes());
        }
        bytes.extend(id.to_le_bytes());
        bytes.extend(77i64.to_le_bytes());
        bytes.push(name.len() as u8);
        bytes.extend(name.as_bytes());
        bytes.resize(bytes.len().next_multiple_of(4), 0);
        match e::User::from_bytes(&bytes).unwrap() {
            e::User::User(u) => u,
            e::User::Empty(_) => unreachable!(),
        }
    }
}
