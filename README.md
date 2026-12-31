# RdxTv hybrid backend

The Dockerfile builds the locked PyO3 extension in a separate Rust stage and copies only the shared library into the Python runtime. Keep the existing RdxTv environment variables and MongoDB collections. No migration is needed.

## Local Linux build

Use Python 3.11 or 3.12, Rust stable, FFmpeg and the existing application configuration.

```sh
python -m pip install -r requirements.txt -r tests/requirements.txt
PYO3_NO_PYTHON=1 cargo build --manifest-path native/Cargo.toml --release --locked
cp native/target/release/librdx_core.so rdx_core.so
RDX_ENGINE=rust python tests/run_suite.py
RDX_ENGINE=python python tests/run_suite.py
```

Docker requires the extension by default. Set RDX_ENGINE=python and restart for the portable path. Outside Docker, leaving RDX_ENGINE unset loads the extension when present. Rebuild it after modifying Rust code.

## Runtime responsibilities

* Rust parses MP4/MOV, AVI and Matroska/WebM headers, manages stream windows, byte ranges, chunk leases, cache eviction, retry limits and flood deadlines, and partitions normalized keys for series and quality groups.
* Python handles Kurigram sessions and GetFile I/O, asyncio task execution, aiohttp, bot commands, MongoDB, Unicode filename rules, rendering and permissions. Large scan planning runs off the event loop. FFmpeg remains responsible for thumbnail decoding.
* The original UI and database schema are shared by both runtimes. The native extension is not a standalone server.

## Backend structure

* The database connection module owns one application pool. Search plans project only the requested fields. Counted pages use concurrent source intersections and uncounted pages read one extra row. Recycle, recovery, metadata, indexing, catalog, suggestions and timeline code live in separate modules.
* Pyrogram decorators stay in plugins. The service functions under services/bot receive the plugin context to access the active bot, queues, settings and database adapters. The route modules use the same pattern for services/admin and services/catalog. Telegram and web status views share the metrics reader.
* Native streaming uses the existing authorization and session boundary. The Rust producer retains at most 32 pending chunks per request and caches up to eight complete blocks across requests. Default prefetch is two. Seek cancellation only stops an upstream read after its last consumer leaves.

## Performance validation

Compare both modes on the same host, dataset and concurrency. Measure playback time to first byte, seek latency, peak RSS, search p95 and scan throughput. Container parsing tests operate on local bytes and do not measure Telegram, MongoDB or Koyeb performance.
