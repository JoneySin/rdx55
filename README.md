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

* Rust parses MP4/MOV, AVI and Matroska/WebM headers, computes byte ranges and Telegram chunk boundaries, and partitions normalized keys for series and quality groups.
* Python handles Telegram sessions, prefetch and retries, aiohttp, bot commands, MongoDB, Unicode filename rules, rendering and permissions. Large scan planning runs off the event loop. FFmpeg remains responsible for thumbnail decoding.
* The original UI and database schema are shared by both runtimes. The native extension is not a standalone server.

## Performance validation

Compare both modes on the same host, dataset and concurrency. Measure playback time to first byte, seek latency, peak RSS, search p95 and scan throughput. Container parsing tests operate on local bytes and do not measure Telegram, MongoDB or Koyeb performance.
