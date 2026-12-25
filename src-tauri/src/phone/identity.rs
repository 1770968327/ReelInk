//! A peer identity belongs to the Windows user who enrolled the phone.
//! The invitation pins the complete DER certificate, not a DNS name.
use super::*;
use rusqlite::OptionalExtension;
use rustls::{
    pki_types::{CertificateDer, PrivatePkcs8KeyDer},
    ServerConfig,
};
use windows_sys::Win32::{
    Foundation::LocalFree,
    Security::Cryptography::{
        CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
    },
};

const PRIVATE: &str = "无法读取本机配对密钥，请使用创建配对的 Windows 账户。";
pub(super) fn digest(bytes: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    Sha256::digest(bytes)
        .iter()
        .map(|n| format!("{n:02x}"))
        .collect()
}

fn dpapi(input: &[u8], seal: bool) -> Result<Vec<u8>> {
    let src = CRYPT_INTEGER_BLOB {
        cbData: input.len().try_into().map_err(|_| PRIVATE)?,
        pbData: input.as_ptr().cast_mut(),
    };
    let mut dest = CRYPT_INTEGER_BLOB::default();
    // SAFETY: DPAPI reads src synchronously. On success the caller owns
    // the output block, which must be released with LocalFree.
    unsafe {
        use std::ptr::{null, null_mut};
        let ok = if seal {
            CryptProtectData(
                &src,
                null(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut dest,
            )
        } else {
            CryptUnprotectData(
                &src,
                null_mut(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut dest,
            )
        };
        if ok == 0 || dest.pbData.is_null() {
            return Err(PRIVATE.into());
        }
        let data = std::slice::from_raw_parts(dest.pbData, dest.cbData as usize).to_vec();
        LocalFree(dest.pbData.cast());
        Ok(data)
    }
}

pub(super) fn config(db: &Connection) -> Result<(Arc<ServerConfig>, String)> {
    let pair: Option<(Vec<u8>, Vec<u8>)> = db
        .query_row("SELECT cert, secret FROM identity WHERE id=1", [], |row| {
            Ok((row.get(0)?, row.get(1)?))
        })
        .optional()
        .map_err(|_| STORAGE)?;
    let (der, secret) = match pair {
        Some((crt, key)) => (crt, dpapi(&key, false)?),
        None => {
            let key = rcgen::generate_simple_self_signed(vec!["reelink.local".into()])
                .map_err(|_| PRIVATE)?;
            let crt = key.cert.der().to_vec();
            let raw = key.signing_key.serialize_der();
            let protected = dpapi(&raw, true)?;
            db.execute(
                "INSERT INTO identity VALUES(1, ?, ?)",
                params![crt, protected],
            )
            .map_err(|_| STORAGE)?;
            (crt, raw)
        }
    };
    let pin = digest(&der);
    // Use the provider from Cargo.lock. This Windows toolchain bundles ring,
    // including its standard TLS 1.2/1.3 defaults for older Android clients.
    #[expect(
        deprecated,
        reason = "rustls 0.23 flags ring providers without hybrid key exchange"
    )]
    let provider = rustls::crypto::ring::default_provider();
    let mut tls = ServerConfig::builder_with_provider(Arc::new(provider))
        .with_safe_default_protocol_versions()
        .map_err(|_| PRIVATE)?
        .with_no_client_auth()
        .with_single_cert(
            vec![CertificateDer::from(der)],
            PrivatePkcs8KeyDer::from(secret).into(),
        )
        .map_err(|_| PRIVATE)?;
    tls.send_tls13_tickets = 0;
    Ok((Arc::new(tls), pin))
}

pub(super) fn qr(code: &str) -> Result<Value> {
    let qr = qrcode::QrCode::new(code.as_bytes()).map_err(|_| "生成配对码失败。")?;
    let side = qr.width();
    let mut path = String::new();
    for y in 0..side {
        for x in 0..side {
            if qr[(x, y)] == qrcode::Color::Dark {
                path.push_str(&format!("M{} {}h1v1h-1z", x + 4, y + 4));
            }
        }
    }
    Ok(json!({"size":side+8,"path":path}))
}
