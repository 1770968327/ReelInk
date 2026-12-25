//! Each mutually enrolled session uses a fresh TLS connection per command.
//! One length-prefixed UTF-8 document per direction; file contents stay binary.
use super::*;
use rustls::{ServerConfig, ServerConnection, StreamOwned};
use std::io::{ErrorKind, Read, Write};

pub(super) type Tls = StreamOwned<ServerConnection, TcpStream>;
pub(super) enum Access {
    Reply(Value),
    Device(String),
}
const LIMIT: usize = 1024 * 1024;
const BROKEN: &str = "连接已中断。";

pub(super) fn accept(
    core: Weak<Core>,
    listener: TcpListener,
    tls: Arc<ServerConfig>,
    generation: String,
) {
    loop {
        let Some(owner) = core.upgrade() else { break };
        let mut ss = owner.phone.session.lock().unwrap();
        let Some(session) = ss.as_mut().filter(|s| s.generation == generation) else {
            break;
        };
        match listener.accept() {
            Err(e) if e.kind() == ErrorKind::WouldBlock => {
                drop(ss);
                drop(owner);
                thread::sleep(Duration::from_millis(60));
            }
            Err(_) => {
                ss.take();
                break;
            }
            Ok((stream, addr)) => {
                if !matches!(addr.ip(), std::net::IpAddr::V4(ip) if private(ip))
                    || session.clients.len() >= 8
                {
                    continue;
                }
                // Winsock inherits FIONBIO from the listening socket. TLS streams
                // are consumed by dedicated threads with bounded blocking I/O.
                if stream.set_nonblocking(false).is_err() {
                    continue;
                }
                let Ok(copy) = stream.try_clone() else {
                    continue;
                };
                let id = nonce();
                session.clients.insert(
                    id.clone(),
                    Client {
                        socket: copy,
                        device: String::new(),
                        uses_analysis: false,
                    },
                );
                let host = owner.clone();
                let tls = tls.clone();
                drop(ss);
                thread::spawn(move || {
                    let _ = serve(stream, tls, &host, &id);
                    if let Some(s) = host.phone.session.lock().unwrap().as_mut() {
                        s.clients.remove(&id);
                    }
                });
            }
        }
    }
}
pub(super) fn reply(stream: &mut Tls, data: Value) -> Result<()> {
    let bytes = serde_json::to_vec(&data).map_err(|_| INVALID)?;
    if bytes.len() > 16 * LIMIT {
        return Err("内容超过 16 MB，请减少所选项目。".into());
    }
    stream
        .write_all(&(bytes.len() as u32).to_be_bytes())
        .and_then(|_| stream.write_all(&bytes))
        .and_then(|_| stream.flush())
        .map_err(|_| BROKEN.into())
}
fn receive(stream: &mut Tls) -> Result<Value> {
    let mut size = [0u8; 4];
    stream.read_exact(&mut size).map_err(|_| BROKEN)?;
    let n = u32::from_be_bytes(size) as usize;
    if !(2..=LIMIT).contains(&n) {
        return Err(INVALID.into());
    }
    let mut body = vec![0u8; n];
    stream.read_exact(&mut body).map_err(|_| BROKEN)?;
    let req: Value = serde_json::from_slice(&body).map_err(|_| INVALID)?;
    if req["v"] != 1 || !req["data"].is_object() {
        return Err(INVALID.into());
    }
    Ok(req)
}
fn serve(stream: TcpStream, tls: Arc<ServerConfig>, core: &Arc<Core>, client: &str) -> Result<()> {
    let timeout = Some(Duration::from_secs(12));
    stream.set_read_timeout(timeout).map_err(|_| BROKEN)?;
    stream.set_write_timeout(timeout).map_err(|_| BROKEN)?;
    let _ = stream.set_nodelay(true);
    let mut tls = StreamOwned::new(ServerConnection::new(tls).map_err(|_| BROKEN)?, stream);
    let request = receive(&mut tls)?;
    let data = &request["data"];
    let result = match core.phone.authorize(client, &request) {
        Err(e) => Err(e),
        Ok(Access::Reply(r)) => Ok(r),
        Ok(Access::Device(device)) => {
            let _ = tls.sock.set_read_timeout(Some(Duration::from_secs(45)));
            let _ = tls.sock.set_write_timeout(Some(Duration::from_secs(45)));
            match request["action"].as_str().unwrap_or_default() {
                "push" => files::receive(core, &device, &mut tls, data),
                "pull" => match files::open_output(core, data) {
                    Err(e) => Err(e),
                    Ok((mut file, info)) => {
                        reply(&mut tls, json!({"ok":true,"data":info}))?;
                        let n = std::io::copy(
                            &mut Read::by_ref(&mut file)
                                .take(info["size"].as_u64().unwrap_or_default()),
                            &mut tls,
                        )
                        .map_err(|_| BROKEN)?;
                        if info["size"] != n {
                            return Err(BROKEN.into());
                        }
                        tls.conn.send_close_notify();
                        return tls.flush().map_err(|_| BROKEN.into());
                    }
                },
                action => remote::dispatch(core, &device, action, data),
            }
        }
    };
    let message = match result {
        Ok(data) => json!({"ok":true,"data":data}),
        Err(e) => {
            json!({"ok":false,"error":remote::message(&e),"code":if e==AUTH{"auth"}else{"request"}})
        }
    };
    reply(&mut tls, message)?;
    tls.conn.send_close_notify();
    tls.flush().map_err(|_| BROKEN.into())
}
