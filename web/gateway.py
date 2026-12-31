"""Own the Rust listener and its private, request-scoped control channel."""

import asyncio
import json
import logging
import os
import secrets

from aiohttp import web
from pyrogram.file_id import FileType

logger = logging.getLogger(__name__)
_CONTROL_KEY = secrets.token_hex(32)

_DOCUMENTS = {
    FileType.VIDEO,
    FileType.DOCUMENT,
    FileType.AUDIO,
    FileType.ANIMATION,
    FileType.VOICE,
    FileType.VIDEO_NOTE,
    FileType.DOCUMENT_AS_FILE,
}


def native_plan(request, info, first, last):
    # A browser-supplied header on the fallback TCP listener is never trusted.
    if request.method != "GET" or request.remote != "127.0.0.1":
        return None
    supplied = request.headers.get("X-Rdx-Native", "")
    if not supplied.isascii() or not secrets.compare_digest(supplied, _CONTROL_KEY):
        return None
    file = info.file_id_obj
    if getattr(file, "file_type", None) not in _DOCUMENTS:
        return None
    ref = getattr(file, "file_reference", None)
    if not isinstance(ref, bytes) or not ref or len(ref) > 1024:
        return None
    if any(not isinstance(value, int) for value in (file.media_id, file.dc_id, file.access_hash)):
        return None
    return json.dumps(
        {
            "document": {
                "id": file.media_id,
                "hash": file.access_hash,
                "reference": list(ref),
                "dc": file.dc_id,
                "size": info.file_size,
            },
            "first": first,
            "last": last,
        },
        separators=(",", ":"),
    )


async def hold_lease(request, response, plan):
    # The private response carries no media bytes. Rust closes the socket when
    # its body finishes or the browser seeks, releasing the existing counters.
    response.headers["X-Rdx-Plan"] = plan
    response.force_close()
    await response.prepare(request)
    transport = request.transport
    while transport and not transport.is_closing():
        await asyncio.sleep(0.1)
    return response


async def control_site(runner):
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        sock.setblocking(False)
        site = web.SockSite(runner, sock)
        await site.start()
        return site
    except BaseException:
        sock.close()
        raise


class Gateway:
    def __init__(self, runner, port):
        self.runner, self.port = runner, port
        self.process = self.monitor = self.site = None

    async def direct(self):
        await web.TCPSite(self.runner, "0.0.0.0", self.port).start()

    async def start(self, proxy):
        if os.getenv("RDX_STREAM_TRANSPORT") != "rust" or proxy or os.getenv("RDX_ENGINE") == "python":
            if proxy:
                logger.info("Keeping the configured Telegram proxy through Kurigram")
            await self.direct()
            return
        try:
            self.site = await control_site(self.runner)
            path = self.site.name.removeprefix("http://")
            env = {
                key: os.environ[key]
                for key in ("API_ID", "BOT_TOKEN", "API_HASH", "STREAM_FETCH_CONCURRENCY", "STREAM_PREFETCH")
                if key in os.environ
            }
            env.update(RDX_CONTROL_ADDRESS=path, RDX_CONTROL_KEY=_CONTROL_KEY, PORT=str(self.port))
            self.process = await asyncio.create_subprocess_exec(
                os.getenv("RDX_STREAM_BIN", "/usr/local/bin/rdx-stream"),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                env=env,
            )
            ready = await asyncio.wait_for(self.process.stdout.readline(), 10)
            if ready.strip() != b"READY":
                raise RuntimeError("Rust listener did not start")
            self.monitor = asyncio.create_task(self.watch())
            logger.info("Rust HTTP listener ready, awaiting Telegram authorization")
        except (OSError, RuntimeError, asyncio.TimeoutError):
            logger.exception("Rust gateway unavailable, using direct aiohttp listener")
            await self.close()
            await self.direct()

    async def watch(self):
        code = await self.process.wait()
        logger.error("Rust gateway exited (%s), activating direct listener", code)
        await self.direct()

    async def close(self):
        if self.monitor:
            self.monitor.cancel()
            await asyncio.gather(self.monitor, return_exceptions=True)
            self.monitor = None
        if self.process and self.process.returncode is None:
            self.process.stdin.close()
            try:
                await asyncio.wait_for(self.process.wait(), 3)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
        if self.site and self.site in self.runner.sites:
            await self.site.stop()
