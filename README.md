# RdxTv hybrid backend

The Dockerfile builds both the PyO3 extension and the Rust HTTP/MTProto gateway in separate build stages. Keep the existing RdxTv environment variables and MongoDB collections. No migration is needed.

## Local Linux build

Use Python 3.11 or 3.12, Rust stable, FFmpeg and the existing application configuration.

```sh
python -m pip install -r requirements.txt -r tests/requirements.txt
PYO3_NO_PYTHON=1 cargo build --manifest-path native/Cargo.toml --release --locked
cp native/target/release/librdx_core.so rdx_core.so
cargo build --release --locked --manifest-path gateway/Cargo.toml
cargo test --release --locked --manifest-path gateway/Cargo.toml
python tests/gateway_integration.py --bench
RDX_ENGINE=rust python tests/run_suite.py
RDX_ENGINE=python python tests/run_suite.py
```

Docker requires the extension by default. Set RDX_ENGINE=python and restart for the portable path. Outside Docker, leaving RDX_ENGINE unset loads the extension when present. Rebuild it after modifying Rust code.

## Streaming gateway

Docker enables RDX_STREAM_TRANSPORT=rust. To start locally after building, run the following with the normal bot environment.

```sh
RDX_STREAM_BIN="$PWD/gateway/target/release/rdx-stream" RDX_STREAM_TRANSPORT=rust python bot.py
```

Axum owns the public PORT. The Python application listens on an ephemeral loopback port. It verifies the session and link signature, looks up metadata, checks the range and holds the connection slot and auto-delete lease. Only authenticated requests from the gateway can obtain the internal document descriptor. It is removed before returning public headers.

The gateway uses grammers and a separate in-memory bot session with the existing API_ID, API_HASH and BOT_TOKEN. Each process start needs fresh Telegram authorization. After the log reports “Rust MTProto ready”, eligible video and document responses carry the header `X-Stream-Engine: rust`. On this path Rust fetches Telegram blocks and sends HTTP bytes directly. STREAM_FETCH_CONCURRENCY and STREAM_PREFETCH each default to 2 and are capped at 32. Complete blocks use a 16-entry, 15-second cache, with a maximum payload size of 8 MiB.

During login, after login failure or for unsupported media, the gateway relays aiohttp responses. The first native read has a 12-second deadline. A failed first read retries through the signed Python route. After headers are committed, an upstream error interrupts the response so a player can issue a new range request. A configured PROXY keeps Kurigram in charge of networking. Set RDX_STREAM_TRANSPORT=python and restart to bypass the gateway while keeping the native extension.

The integration test starts a loopback-only test executable. It substitutes deterministic bytes for Telegram, exercises signed links, ranges across 4 GiB, disconnect cleanup and first-read fallback. The optional benchmark uses a separate client process, two warmups and 20 measured rounds of 16 MiB transfers at one and four simultaneous requests. It excludes Telegram latency and real video decoding.

## Runtime responsibilities

* Rust parses MP4/MOV, AVI and Matroska/WebM headers, manages stream windows, byte ranges, chunk leases, cache eviction, retry limits and flood deadlines, and partitions normalized keys for series and quality groups.
* Python handles bot sessions and fallback GetFile I/O, asyncio task execution, aiohttp, bot commands, MongoDB, Unicode filename rules, rendering and permissions. Large scan planning runs off the event loop. FFmpeg remains responsible for thumbnail decoding.
* The original UI and database schema are shared by both runtimes. The native extension is not a standalone server.

## Backend structure

* The database connection module owns one application pool. Search plans project only the requested fields. Counted pages use concurrent source intersections and uncounted pages read one extra row. Recycle, recovery, metadata, indexing, catalog, suggestions and timeline code live in separate modules.
* Pyrogram decorators stay in plugins. The service functions under services/bot receive the plugin context to access the active bot, queues, settings and database adapters. The route modules use the same pattern for services/admin and services/catalog. Telegram and web status views share the metrics reader.
* The Kurigram fallback uses the existing authorization and session boundary. Its PyO3 producer retains at most 32 pending chunks per request and caches up to eight complete blocks across requests. Default prefetch is two. Seek cancellation only stops an upstream read after its last consumer leaves.

## Performance validation

Compare both modes on the same host, dataset and concurrency. Measure playback time to first byte, seek latency, peak RSS, search p95 and scan throughput. Container parsing tests operate on local bytes and do not measure Telegram, MongoDB or Koyeb performance.
