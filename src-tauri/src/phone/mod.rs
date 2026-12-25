//! Opt-in, single-interface phone companion. The local WebView controls
//! enrollment. The wire protocol never exposes the WebView command router.
mod files;
mod identity;
mod remote;
mod wire;
use crate::{Core, Result};
use rusqlite::{params, Connection, OptionalExtension};
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    fs,
    net::{Ipv4Addr, Shutdown, TcpListener, TcpStream},
    path::PathBuf,
    sync::{Arc, Mutex, Weak},
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use uuid::Uuid;

const STORAGE: &str = "无法保存手机连接信息，请检查数据目录。";
const OFF: &str = "手机连接已关闭。";
const AUTH: &str = "此手机尚未授权或已解绑，请重新扫码。";
const INVALID: &str = "请求无效，请检查两端版本。";
const PORT: u16 = 24682;

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}
fn nonce() -> String {
    Uuid::new_v4().simple().to_string()
}
fn private(ip: Ipv4Addr) -> bool {
    ip.is_private()
        || ip.is_loopback()
        || ip.to_bits() >> 22 == Ipv4Addr::new(100, 64, 0, 0).to_bits() >> 22
}
fn addresses() -> Vec<String> {
    let mut list: Vec<_> = if_addrs::get_if_addrs()
        .unwrap_or_default()
        .into_iter()
        .filter_map(|nic| match nic.ip() {
            std::net::IpAddr::V4(ip) if private(ip) && !ip.is_loopback() => Some(ip.to_string()),
            _ => None,
        })
        .collect();
    list.sort_by_key(|ip| (!ip.starts_with("192.168."), ip.clone()));
    list.dedup();
    list
}
struct Pending {
    id: String,
    label: String,
    proof: String,
    check: String,
    expires: u64,
}
struct Invitation {
    ticket: String,
    expires: u64,
    qr: Value,
}
struct Session {
    host: Ipv4Addr,
    port: u16,
    pin: String,
    generation: String,
    invite: Option<Invitation>,
    pending: Option<Pending>,
    clients: HashMap<String, Client>,
}
struct Client {
    socket: TcpStream,
    device: String,
    uses_analysis: bool,
}
impl Session {
    fn expire(&mut self) {
        let t = now();
        if self.invite.as_ref().is_some_and(|i| i.expires <= t) {
            self.invite = None;
        }
        if self.pending.as_ref().is_some_and(|i| i.expires <= t) {
            self.pending = None;
        }
    }
}
impl Drop for Session {
    fn drop(&mut self) {
        for c in self.clients.values() {
            let _ = c.socket.shutdown(Shutdown::Both);
        }
    }
}
pub(crate) struct Phone {
    file: PathBuf,
    session: Mutex<Option<Session>>,
}

impl Phone {
    pub(crate) fn new(data: &std::path::Path) -> Self {
        Self {
            file: data.join("phone.sqlite3"),
            session: Mutex::default(),
        }
    }
    fn db(&self) -> Result<Connection> {
        let db = Connection::open(&self.file).map_err(|_| STORAGE)?;
        db.execute_batch("PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS identity(id INTEGER PRIMARY KEY,cert BLOB NOT NULL,secret BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, label TEXT NOT NULL, proof TEXT NOT NULL UNIQUE, created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS analysis(device TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS inbox(id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                path TEXT NOT NULL, title TEXT NOT NULL, size INTEGER NOT NULL, created INTEGER NOT NULL);").map_err(|_|STORAGE)?;
        Ok(db)
    }
    pub(crate) fn close(&self) {
        self.session.lock().unwrap().take();
    }
    fn start(&self, core: &Arc<Core>, host: Ipv4Addr, port: u16) -> Result<()> {
        if !private(host) || (!host.is_loopback() && !addresses().contains(&host.to_string())) {
            return Err("请选择本机的局域网或专用网络 IPv4 地址。".into());
        }
        if !(1024..=65535).contains(&port) && !(host.is_loopback() && port == 0) {
            return Err("请使用 1024 至 65535 之间的端口。".into());
        }
        let mut s = self.session.lock().unwrap();
        if s.is_some() {
            return Err("请先关闭当前连接。".into());
        }
        let (cfg, pin) = identity::config(&self.db()?)?;
        let listener = TcpListener::bind((host, port))
            .map_err(|_| "无法监听该地址，请检查网络或更改端口。")?;
        let port = listener.local_addr().map_err(|_| OFF)?.port();
        listener.set_nonblocking(true).map_err(|_| OFF)?;
        let generation = nonce();
        *s = Some(Session {
            host,
            port,
            pin,
            generation: generation.clone(),
            invite: None,
            pending: None,
            clients: HashMap::new(),
        });
        let weak = Arc::downgrade(core);
        thread::spawn(move || wire::accept(weak, listener, cfg, generation));
        Ok(())
    }
    fn status(&self) -> Result<Value> {
        let mut ss = self.session.lock().unwrap();
        let mut view = json!({"enabled":false,"addresses":addresses(),"port":PORT,"devices":[]});
        if self.file.exists() {
            let db = self.db()?;
            let mut stmt=db.prepare("SELECT id,label,created,EXISTS(SELECT 1 FROM analysis WHERE device=devices.id) FROM devices ORDER BY created DESC").map_err(|_|STORAGE)?;
            let rows=stmt.query_map([],|r|Ok(json!({"id":r.get::<_,String>(0)?,"label":r.get::<_,String>(1)?,"created":r.get::<_,i64>(2)?,"ai":r.get::<_,bool>(3)?}))).map_err(|_|STORAGE)?;
            view["devices"] = Value::Array(
                rows.collect::<std::result::Result<Vec<_>, _>>()
                    .map_err(|_| STORAGE)?,
            );
        }
        if let Some(s) = ss.as_mut() {
            s.expire();
            view["enabled"] = json!(true);
            view["host"] = json!(s.host.to_string());
            view["port"] = json!(s.port);
            if let Some(i) = s.invite.as_ref() {
                view["invitation"] =
                    json!({"code":i.ticket,"qr":i.qr,"seconds":i.expires.saturating_sub(now())});
            }
            if let Some(p) = s.pending.as_ref() {
                view["pending"] = json!({"id":p.id,"label":p.label,"check":p.check,"seconds":p.expires.saturating_sub(now())});
            }
        }
        Ok(view)
    }
    pub(crate) fn control(&self, core: &Arc<Core>, action: &str, p: &Value) -> Result<Value> {
        let id = p["id"].as_str().unwrap_or("");
        match action {
            "phone.status" => {}
            "phone.start" => {
                let host = p["host"]
                    .as_str()
                    .and_then(|x| x.parse().ok())
                    .ok_or("请选择网络地址。")?;
                let port = p
                    .get("port")
                    .map(|v| {
                        v.as_u64()
                            .and_then(|n| n.try_into().ok())
                            .ok_or("端口无效。")
                    })
                    .transpose()?
                    .unwrap_or(PORT);
                self.start(core, host, port)?;
            }
            "phone.stop" => self.close(),
            "phone.invite" | "phone.dismiss" => {
                let mut ss = self.session.lock().unwrap();
                let s = ss.as_mut().ok_or(OFF)?;
                s.expire();
                s.pending = None;
                s.invite = None;
                if action == "phone.invite" {
                    let ticket = format!("reelink1|{}|{}|{}|{}", s.host, s.port, s.pin, nonce());
                    s.invite = Some(Invitation {
                        qr: identity::qr(&ticket)?,
                        ticket,
                        expires: now() + 120,
                    });
                }
            }
            "phone.approve" | "phone.deny" => {
                let mut ss = self.session.lock().unwrap();
                let s = ss.as_mut().ok_or(OFF)?;
                s.expire();
                let item = s
                    .pending
                    .as_ref()
                    .filter(|i| i.id == id)
                    .ok_or("申请已失效，请重新扫码。")?;
                if action == "phone.approve" {
                    self.db()?
                        .execute(
                            "INSERT INTO devices VALUES(?,?,?,?)",
                            params![item.id, item.label, item.proof, now() as i64],
                        )
                        .map_err(|_| "无法添加设备，请重新扫码。")?;
                }
                s.pending = None;
            }
            "phone.analysis" => {
                let ss = self.session.lock().unwrap();
                let enabled = p["enabled"].as_bool().ok_or(INVALID)?;
                let db = self.db()?;
                if enabled {
                    db.execute("INSERT OR IGNORE INTO analysis VALUES(?)", [id])
                        .map_err(|_| STORAGE)?;
                } else {
                    db.execute("DELETE FROM analysis WHERE device=?", [id])
                        .map_err(|_| STORAGE)?;
                    if let Some(s) = ss.as_ref() {
                        for c in s.clients.values() {
                            if c.device == id && c.uses_analysis {
                                let _ = c.socket.shutdown(Shutdown::Both);
                            }
                        }
                    }
                }
            }
            "phone.revoke" => {
                let ss = self.session.lock().unwrap();
                self.db()?
                    .execute("DELETE FROM devices WHERE id=?", [id])
                    .map_err(|_| STORAGE)?;
                if let Some(s) = ss.as_ref() {
                    for c in s.clients.values() {
                        if c.device == id {
                            let _ = c.socket.shutdown(Shutdown::Both);
                        }
                    }
                }
            }
            _ => return Err(INVALID.into()),
        }
        self.status()
    }
    fn ai_allowed(&self, device: &str) -> Result<bool> {
        self.db()?
            .query_row(
                "SELECT EXISTS(SELECT 1 FROM analysis WHERE device=?)",
                [device],
                |r| r.get(0),
            )
            .map_err(|_| STORAGE.into())
    }
    fn pair(&self, session: &mut Session, p: &Value, proof: String) -> Result<Value> {
        session.expire();
        let code = p["ticket"].as_str().ok_or(INVALID)?;
        let allowed = session
            .invite
            .as_ref()
            .is_some_and(|i| i.ticket.ends_with(&format!("|{code}")) && code.len() == 32);
        if !allowed {
            return Err("配对码无效、已使用或已过期，请在电脑上刷新。".into());
        }
        let label: String = p["name"]
            .as_str()
            .unwrap_or("")
            .chars()
            .filter(|c| c.is_alphanumeric() || " _-.".contains(*c))
            .take(40)
            .collect();
        let label = if label.trim().is_empty() {
            "Android".to_owned()
        } else {
            label
        };
        let id = nonce();
        let check = format!("{:06}", Uuid::new_v4().as_u128() % 1_000_000);
        let reply = json!({"id":id,"check":check});
        session.invite = None;
        session.pending = Some(Pending {
            id,
            label,
            proof,
            check,
            expires: now() + 90,
        });
        Ok(reply)
    }
    fn authorize(&self, client: &str, req: &Value) -> Result<wire::Access> {
        let action = req["action"].as_str().ok_or(INVALID)?;
        let key = req["key"]
            .as_str()
            .filter(|k| k.len() == 64 && k.bytes().all(|b| b.is_ascii_hexdigit()))
            .ok_or(AUTH)?;
        let proof = identity::digest(key.as_bytes());
        let mut ss = self.session.lock().unwrap();
        let s = ss
            .as_mut()
            .filter(|s| s.clients.contains_key(client))
            .ok_or(OFF)?;
        s.expire();
        if action == "pair" {
            return self.pair(s, &req["data"], proof).map(wire::Access::Reply);
        }
        if action == "check" && s.pending.as_ref().is_some_and(|p| p.proof == proof) {
            return Ok(wire::Access::Reply(json!({"approved":false})));
        }
        let db = self.db()?;
        let id: String = db
            .query_row("SELECT id FROM devices WHERE proof=?", [&proof], |r| {
                r.get(0)
            })
            .optional()
            .map_err(|_| STORAGE)?
            .ok_or(AUTH)?;
        let current = s.clients.get_mut(client).ok_or(OFF)?;
        current.device.clone_from(&id);
        current.uses_analysis = action.starts_with("ai.")
            || (action == "state" && req["data"]["ai"] == true)
            || (action == "add" && req["data"]["summary"].is_object());
        match action {
            "check" => Ok(wire::Access::Reply(json!({"approved":true,"id":id}))),
            "unpair" => {
                db.execute("DELETE FROM devices WHERE id=?", [&id])
                    .map_err(|_| STORAGE)?;
                for (name, c) in &s.clients {
                    if c.device == id && name != client {
                        let _ = c.socket.shutdown(Shutdown::Both);
                    }
                }
                Ok(wire::Access::Reply(json!(true)))
            }
            _ => Ok(wire::Access::Device(id)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn interfaces_are_restricted_to_loopback_lan_or_private_overlay() {
        for address in [
            "127.0.0.1",
            "10.8.0.1",
            "172.31.255.12",
            "192.168.22.5",
            "100.64.0.1",
            "100.127.255.254",
        ] {
            assert!(private(address.parse().unwrap()), "{address}");
        }
        for address in [
            "0.0.0.0",
            "100.63.255.254",
            "100.128.0.1",
            "169.254.0.1",
            "172.32.0.1",
            "192.0.2.1",
            "224.0.0.1",
        ] {
            assert!(!private(address.parse().unwrap()), "{address}");
        }
    }
    #[test]
    fn qr_contains_quiet_zone_and_no_raw_invitation() {
        let text = "reelink1|192.168.10.5|24682|example|one-time";
        let qr = identity::qr(text).unwrap();
        assert!(qr["size"].as_u64().unwrap() > 29);
        let svg = qr["path"].as_str().unwrap();
        assert!(svg.starts_with("M4 4h1v1h-1z"));
        assert!(!svg.contains(text));
    }
}
