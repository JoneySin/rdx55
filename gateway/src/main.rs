mod telegram;
use axum::serve::ListenerExt;
use axum::{
    Router,
    body::{Body, Bytes},
    extract::{ConnectInfo, Request, State},
    http::{self, HeaderMap, Method, StatusCode, header},
    response::{IntoResponse, Response},
};
use futures_util::{StreamExt, stream};
use hyper_util::rt::TokioIo;
use serde::Deserialize;
use std::{env, io, net::SocketAddr, sync::Arc, time::Duration};
use telegram::{Block, Document, Telegram};
use tokio::{
    io::AsyncReadExt,
    net::{TcpListener, TcpStream},
    sync::OnceCell,
    time::timeout,
};

const PLAN: &str = "x-rdx-plan";
const NATIVE: &str = "x-rdx-native";
#[derive(Deserialize)]
struct Plan {
    document: Document,
    first: u64,
    last: u64,
}

impl Plan {
    fn blocks(self, length: u64) -> io::Result<impl Iterator<Item = (Block, usize, usize)>> {
        let Self {
            document,
            first,
            last,
        } = self;
        if first > last || last >= document.size || last - first + 1 != length || document.dc <= 0 {
            return Err(io::Error::other("Invalid stream bounds"));
        }
        let size = length.clamp(4096, 524288).next_power_of_two();
        let doc = Arc::new(document);
        Ok((first / size..=last / size).map(move |index| {
            let offset = index * size;
            let start = first.saturating_sub(offset) as usize;
            let end = (last - offset + 1).min(size) as usize;
            (
                Block {
                    doc: doc.clone(),
                    offset,
                    length: size as u32,
                },
                start,
                end,
            )
        }))
    }
}

struct Gateway {
    socket: String,
    key: http::HeaderValue,
    telegram: OnceCell<Telegram>,
    window: usize,
    #[cfg(test)]
    fixture: bool,
}

impl Gateway {
    fn ready(&self) -> bool {
        #[cfg(test)]
        if self.fixture {
            return true;
        }
        self.telegram.initialized()
    }
    async fn fetch(&self, block: Block) -> io::Result<Bytes> {
        #[cfg(test)]
        if self.fixture {
            if block.doc.id == 99 {
                return Err(io::Error::other("Fixture failure"));
            }
            if block.doc.id == 77 {
                static DATA: std::sync::OnceLock<Bytes> = std::sync::OnceLock::new();
                let data = DATA.get_or_init(|| Bytes::from(vec![7u8; 524288]));
                return Ok(data.slice(..block.length as usize));
            }
            let n = (block.doc.size - block.offset).min(block.length as u64);
            return Ok(Bytes::from(
                (0..n)
                    .map(|i| ((i + block.offset) % 251) as u8)
                    .collect::<Vec<_>>(),
            ));
        }
        let source = self
            .telegram
            .get()
            .ok_or_else(|| io::Error::other("Not ready"))?;
        source.fetch(block).await
    }
}

fn clean(headers: &mut HeaderMap) {
    for name in [
        "connection",
        "proxy-connection",
        "proxy-authorization",
        "keep-alive",
        "transfer-encoding",
        "te",
        "trailer",
        "upgrade",
        NATIVE,
        PLAN,
    ] {
        headers.remove(name);
    }
}

// Dropping the native response (including on a seek) closes the private
// connection. The bot then releases its per-IP slot and message deletion lease.
struct Lease(tokio::task::AbortHandle);
impl Drop for Lease {
    fn drop(&mut self) {
        self.0.abort()
    }
}

async fn exchange(socket: &str, request: Request) -> io::Result<(Response, Lease)> {
    let stream = TcpStream::connect(socket).await?;
    stream.set_nodelay(true)?;
    let io = TokioIo::new(stream);
    let (mut tx, driver) = hyper::client::conn::http1::handshake(io)
        .await
        .map_err(io::Error::other)?;
    let lease = Lease(
        tokio::spawn(async move {
            let _ = driver.await;
        })
        .abort_handle(),
    );
    let response = tx.send_request(request).await.map_err(io::Error::other)?;
    Ok((response.map(Body::new), lease))
}

fn relay(mut response: Response, lease: Lease) -> Response {
    clean(response.headers_mut());
    let (parts, body) = response.into_parts();
    let mut chunks = body.into_data_stream();
    let output = async_stream::stream! {
        let _connection=lease;
        while let Some(chunk)=chunks.next().await{yield chunk;}
    };
    Response::from_parts(parts, Body::from_stream(output))
}

async fn dispatch(
    gw: Arc<Gateway>,
    peer: SocketAddr,
    mut request: Request,
) -> io::Result<Response> {
    let path = request
        .uri()
        .path_and_query()
        .ok_or_else(|| io::Error::other("Missing path"))?
        .clone();
    *request.uri_mut() = http::Uri::builder()
        .path_and_query(path)
        .build()
        .map_err(io::Error::other)?;
    *request.version_mut() = http::Version::HTTP_11;
    clean(request.headers_mut());
    // Preserve the original direct peer when public. Behind a local ingress
    // retain its forwarded chain for the application's existing IP policy.
    let ip = peer.ip().to_canonical();
    let ingress = match ip {
        std::net::IpAddr::V4(a) => a.is_private() || a.is_loopback() || a.is_link_local(),
        std::net::IpAddr::V6(a) => {
            a.is_unique_local() || a.is_loopback() || a.is_unicast_link_local()
        }
    };
    if !ingress || !request.headers().contains_key("x-forwarded-for") {
        request
            .headers_mut()
            .insert("x-forwarded-for", ip.to_string().parse().unwrap());
    }
    let native = gw.ready()
        && request.method() == Method::GET
        && (request.uri().path().starts_with("/download/")
            || request.uri().path().starts_with("/share/download/"));
    let mut backup = None;
    if native {
        let mut retry = Request::new(Body::empty());
        *retry.uri_mut() = request.uri().clone();
        *retry.headers_mut() = request.headers().clone();
        retry.headers_mut().remove(header::CONTENT_LENGTH);
        backup = Some(retry);
        request.headers_mut().insert(NATIVE, gw.key.clone());
    }
    let (mut response, lease) = exchange(&gw.socket, request).await?;
    let Some(raw) = response.headers_mut().remove(PLAN) else {
        return Ok(relay(response, lease));
    };
    let Some(retry) = backup else {
        return Err(io::Error::other("Unexpected plan"));
    };
    if !matches!(
        response.status(),
        StatusCode::OK | StatusCode::PARTIAL_CONTENT
    ) {
        return Err(io::Error::other("Unauthorized stream"));
    }
    let length = response
        .headers()
        .get(header::CONTENT_LENGTH)
        .and_then(|v| v.to_str().ok()?.parse::<u64>().ok())
        .ok_or_else(|| io::Error::other("Missing length"))?;
    let plan: Plan = serde_json::from_slice(raw.as_bytes())?;
    let window = gw.window;
    let source = gw.clone();
    let mut chunks = stream::iter(plan.blocks(length)?)
        .map(move |(block, start, end)| {
            let source = source.clone();
            async move {
                let data = timeout(Duration::from_secs(40), source.fetch(block)).await??;
                if data.len() < end {
                    return Err(io::Error::other("Unexpected EOF"));
                }
                Ok(data.slice(start..end))
            }
        })
        .buffered(window);
    // A replay is safe only before the browser sees any bytes.
    let Ok(Some(Ok(first))) = timeout(Duration::from_secs(12), chunks.next()).await else {
        drop(chunks);
        drop(lease);
        drop(response);
        eprintln!("Native first read unavailable, retrying through the authenticated bot");
        tokio::time::sleep(Duration::from_millis(250)).await;
        let (response, lease) = exchange(&gw.socket, retry).await?;
        return Ok(relay(response, lease));
    };
    let (mut parts, control) = response.into_parts();
    clean(&mut parts.headers);
    parts
        .headers
        .insert("x-stream-engine", http::HeaderValue::from_static("rust"));
    let output = async_stream::stream! {
        let _hold=(control,lease);
        yield Ok::<Bytes,io::Error>(first);
        while let Some(chunk)=chunks.next().await{
            let failed=chunk.is_err();
            yield chunk;
            if failed{break}
        }
    };
    Ok(Response::from_parts(parts, Body::from_stream(output)))
}

async fn serve(
    State(gw): State<Arc<Gateway>>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    req: Request,
) -> Response {
    dispatch(gw, peer, req)
        .await
        .unwrap_or_else(|_| StatusCode::BAD_GATEWAY.into_response())
}

fn limit(key: &str) -> usize {
    env::var(key)
        .ok()
        .and_then(|v| v.parse::<usize>().ok())
        .unwrap_or(2)
        .clamp(1, 32)
}

#[tokio::main(worker_threads = 2)]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let socket = env::var("RDX_CONTROL_ADDRESS")?;
    let mut key = http::HeaderValue::from_str(&env::var("RDX_CONTROL_KEY")?)?;
    key.set_sensitive(true);
    let port = env::var("PORT")?.parse::<u16>()?;
    let listener = TcpListener::bind(("0.0.0.0", port)).await?;
    let gw = Arc::new(Gateway {
        socket,
        key,
        telegram: OnceCell::new(),
        window: limit("STREAM_PREFETCH"),
        #[cfg(test)]
        fixture: false,
    });
    let source = gw.clone();
    let token = env::var("BOT_TOKEN")?;
    let hash = env::var("API_HASH")?;
    let id = env::var("API_ID")?.parse::<i32>()?;
    tokio::spawn(async move {
        match timeout(
            Duration::from_secs(45),
            Telegram::connect(token, hash, id, limit("STREAM_FETCH_CONCURRENCY")),
        )
        .await
        {
            Ok(Ok(client)) => {
                let _ = source.telegram.set(client);
                eprintln!("Rust MTProto ready");
            }
            _ => eprintln!("Rust MTProto unavailable, using bot transport"),
        }
    });
    let listener = listener.tap_io(|socket| {
        let _ = socket.set_nodelay(true);
    });
    let app = Router::new().fallback(serve).with_state(gw);
    println!("READY");
    // The parent keeps stdin open. On exit it must never leave an orphan listener.
    let mut stdin = tokio::io::stdin();
    tokio::select! {
        result = axum::serve(listener, app.into_make_service_with_connect_info::<SocketAddr>()).into_future() => result?,
        _=stdin.read_u8()=>(),
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn plan(first: u64, last: u64) -> Plan {
        Plan {
            first,
            last,
            document: Document {
                id: 1,
                hash: 42,
                dc: 2,
                reference: vec![1],
                size: 5 << 30,
            },
        }
    }

    #[test]
    fn aligned_requests_cover_ranges() {
        for first in [0, 1, 4095, 524287, (1u64 << 32) - 13] {
            for length in [1, 4096, 4097, 524288, 2097153] {
                let mut cursor = first;
                for (block, start, end) in plan(first, first + length - 1).blocks(length).unwrap() {
                    assert!(block.length.is_power_of_two());
                    assert!((4096..=524288).contains(&block.length));
                    assert_eq!(block.offset % block.length as u64, 0);
                    assert_eq!(block.offset + start as u64, cursor);
                    cursor += (end - start) as u64;
                }
                assert_eq!(cursor, first + length);
            }
        }
    }

    #[test]
    fn invalid_metadata_is_rejected() {
        assert!(plan(100, 0).blocks(1).is_err());
        assert!(plan(1, 2).blocks(1).is_err());
        assert!(plan(0, 5 << 30).blocks((5 << 30) + 1).is_err());
    }

    #[tokio::test]
    #[ignore = "spawned by tests/gateway_integration.py with a private control socket"]
    async fn local_listener() {
        let gw = Arc::new(Gateway {
            socket: env::var("RDX_CONTROL_ADDRESS").unwrap(),
            key: env::var("RDX_CONTROL_KEY").unwrap().parse().unwrap(),
            telegram: OnceCell::new(),
            window: 3,
            fixture: true,
        });
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        println!("FIXTURE {}", listener.local_addr().unwrap());
        let listener = listener.tap_io(|socket| {
            let _ = socket.set_nodelay(true);
        });
        let app = Router::new().fallback(serve).with_state(gw);
        axum::serve(
            listener,
            app.into_make_service_with_connect_info::<SocketAddr>(),
        )
        .await
        .unwrap();
    }
}
