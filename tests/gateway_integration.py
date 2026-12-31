"""Loopback-only test. Uses the actual Rust HTTP server with synthetic Telegram blocks."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import statistics
import time
import sys

from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(
    API_ID="1",
    API_HASH="test",
    BOT_TOKEN="1:test",
    ADMINS="1",
    LOG_CHANNEL="-1001",
    BIN_CHANNEL="-1002",
    DATABASE_URL="mongodb://localhost:27017",
    URL="https://example.com",
)
from aiohttp import ClientSession, ClientTimeout, web
from pyrogram.file_id import FileType
from web import stream_routes as routes, gateway
import stream_security

SIZE = (5 << 30) + 23


async def info(mid):
    file = SimpleNamespace(
        file_type=FileType.VIDEO, dc_id=2, media_id=mid, access_hash=-123, file_reference=b"ref"
    )
    return SimpleNamespace(
        file_id_obj=file, file_size=SIZE, file_name="Film.mp4", mime_type="video/mp4", is_video=True
    )


async def fallback(self, *args):
    yield b"fallback"


async def echo(req):
    assert "X-Rdx-Native" not in req.headers and "X-Rdx-Plan" not in req.headers
    return web.Response(body=await req.read())


async def exercise(base):
    async with ClientSession(timeout=ClientTimeout(total=10)) as client:
        async with client.post(
            base + "/echo", data=b"upload" * 5000, headers={"X-Rdx-Native": "1", "X-Rdx-Plan": "spoof"}
        ) as response:
            assert await response.read() == b"upload" * 5000
        for prefix in ("/download/", "/share/download/"):
            url = base + prefix + "72?"
            async with client.get(url + "e=0&s=invalid") as response:
                assert response.status == 403 and "X-Rdx-Plan" not in response.headers
            url += stream_security.sign_params(72, public=prefix.startswith("/share"))
            async with client.head(url) as response:
                assert response.status == 200 and response.content_length == SIZE
            async with client.get(url, headers={"Range": "bytes=-0"}) as response:
                assert response.status == 416
            for start, length in [(0, 1), (4095, 7), ((1 << 32) - 21, 2**20 + 123), (SIZE - 55, 55)]:
                end = start + length - 1
                async with client.get(url, headers={"Range": f"bytes={start}-{end}"}) as response:
                    assert response.status == 206, response
                    assert response.headers.get("X-Stream-Engine") == "rust", response.headers
                    assert "X-Rdx-Plan" not in response.headers
                    assert response.headers["Content-Range"] == f"bytes {start}-{end}/{SIZE}"
                    assert await response.read() == bytes(i % 251 for i in range(start, end + 1))
            await asyncio.sleep(0.25)
            assert not routes._ACTIVE_STREAMS
            async with client.get(url) as response:
                assert response.status == 200 and response.content_length == SIZE
                await response.content.readexactly(1024)
            await asyncio.sleep(0.4)
            assert not routes._ACTIVE_STREAMS and not routes._ACTIVE_BY_IP
        url = base + "/download/99?" + stream_security.sign_params(99)
        async with client.get(url, headers={"Range": "bytes=0-7"}) as response:
            assert response.status == 206
            assert await response.read() == b"fallback"
            assert "X-Rdx-Plan" not in response.headers


async def benchmark(direct, gateway_url):
    """Isolate HTTP delivery overhead using identical in-memory 512 KiB blocks."""
    block = bytes([7]) * 524288
    count = 32
    total = count * len(block)

    async def memory(self, *args):
        for _ in range(count):
            yield block

    suffix = "/download/77?" + stream_security.sign_params(77)
    with patch.object(routes.TGCustomYield, "yield_file", memory):
        # The client must not share an event loop or GIL with either server.
        proc = await asyncio.create_subprocess_exec(
            sys.executable, __file__, "--client", direct, gateway_url, suffix, str(total)
        )
        if await proc.wait():
            raise RuntimeError("Benchmark request failed")


async def measure(direct, gateway_url, suffix, length):
    total = int(length)
    async with ClientSession(timeout=ClientTimeout(total=15)) as client:

        async def run(name, base):
            start = time.perf_counter()
            async with client.get(base + suffix, headers={"Range": f"bytes=0-{total - 1}"}) as response:
                assert response.status == 206
                assert (response.headers.get("X-Stream-Engine") == "rust") == (name == "rust")
                size = 0
                async for data in response.content.iter_chunked(65536):
                    size += len(data)
                assert size == total
            return (time.perf_counter() - start) * 1000

        for concurrency in (1, 4):
            samples = {"aiohttp": [], "rust": []}
            for i in range(22):
                order = [("aiohttp", direct), ("rust", gateway_url)]
                for name, base in order if i % 2 else reversed(order):
                    elapsed = await asyncio.gather(*(run(name, base) for _ in range(concurrency)))
                    if i >= 2:
                        samples[name].extend(elapsed)
                await asyncio.sleep(0.15)
            for name, times in samples.items():
                print(name, "concurrency", concurrency, "median 16 MiB (ms)",
                      round(statistics.median(times), 2), "p95 (ms)",
                      round(sorted(times)[len(times)*95//100-1], 2), flush=True)


async def main(binary):
    app = web.Application()
    app.add_routes(routes.routes)
    app.router.add_post("/echo", echo)
    runner = web.AppRunner(app, shutdown_timeout=1)
    await runner.setup()
    site = await gateway.control_site(runner)
    path = site.name.removeprefix("http://")
    child = await asyncio.create_subprocess_exec(
        binary,
        "--ignored",
        "--nocapture",
        "tests::local_listener",
        env={"RDX_CONTROL_ADDRESS": path, "RDX_CONTROL_KEY": gateway._CONTROL_KEY},
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        while line := await asyncio.wait_for(child.stdout.readline(), 10):
            if b"FIXTURE " in line:
                base = "http://" + line.decode().split("FIXTURE ")[1].strip()
                break
        else:
            raise RuntimeError("test gateway did not start")
        with (
            patch.object(routes, "get_media_info", info),
            patch.object(routes.TGCustomYield, "yield_file", fallback),
        ):
            await exercise(base)
            async with ClientSession() as client:
                path = "/download/72?" + stream_security.sign_params(72)
                async with client.get(
                    site.name + path, headers={"Range": "bytes=0-7", "X-Rdx-Native": "1"}
                ) as response:
                    assert "X-Rdx-Plan" not in response.headers
                    assert await response.read() == b"fallback"
            if "--bench" in sys.argv:
                await benchmark(site.name, base)
        print("Rust HTTP → private aiohttp authorization → synthetic media: PASS")
    finally:
        if child.returncode is None:
            child.terminate()
        await child.wait()
        await runner.cleanup()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--client"]:
        asyncio.run(measure(*sys.argv[2:]))
        sys.exit(0)
    artifacts = subprocess.check_output(
        ["cargo", "test", "--release", "--locked", "--no-run", "--message-format=json"], cwd=ROOT / "gateway"
    )
    binary = next(
        item["executable"]
        for item in map(json.loads, artifacts.splitlines())
        if item.get("executable") and item["target"]["name"] == "rdx-stream"
    )
    asyncio.run(main(binary))
