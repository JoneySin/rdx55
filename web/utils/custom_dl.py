import asyncio
import logging
import math
import os
import time
from hybrid import core
from web.utils import stream_window


from pyrogram import Client, utils, raw
import pyrogram.errors as _herr
from pyrogram.types import Message
from pyrogram.errors import FloodWait
from pyrogram.file_id import FileId, FileType, ThumbnailSource
from utils import temp

logger = logging.getLogger(__name__)

PREFETCH = max(1, int(os.environ.get("STREAM_PREFETCH", "2")))
FETCH_CONCURRENCY = max(1, int(os.environ.get("STREAM_FETCH_CONCURRENCY", "2")))

_fetch_sem = None
_engine = core or stream_window
_policy = _engine.FetchPolicy()


def _sem() -> asyncio.Semaphore:
    global _fetch_sem
    if _fetch_sem is None:
        _fetch_sem = asyncio.Semaphore(FETCH_CONCURRENCY)
    return _fetch_sem


async def _wait_for_fetch_cooldown():
    # Another in-flight request can extend the shared deadline while we sleep.
    while True:
        remaining = _policy.remaining(time.monotonic())
        if remaining <= 0:
            return
        await asyncio.sleep(remaining)


_RETRY_ERRORS = tuple(
    err
    for err in (
        asyncio.TimeoutError,
        OSError,
        getattr(_herr, "InternalServerError", None),
        getattr(_herr, "ServiceUnavailable", None),
        getattr(_herr, "BadMsgNotification", None),
    )
    if err is not None
)


def chunk_size(length):
    return 2 ** max(min(math.ceil(math.log2(length / 1024)), 10), 2) * 1024


def offset_fix(offset, chunksize):
    return offset - (offset % chunksize)


class TGCustomYield:
    _session_locks = {}
    # At most eight 1 MiB blocks. FileId identity scopes reuse to the exact
    # metadata object returned by the authenticated media lookup.
    _chunk_reads = _engine.ReadPool()
    _recent_chunks = _chunk_reads

    def __init__(self):
        self.main_bot = temp.BOT

    @staticmethod
    async def generate_file_properties(msg: Message) -> FileId:
        return FileId.decode(getattr(msg, msg.media.value).file_id)

    async def generate_media_session(self, c: Client, d: FileId):
        # Kurigram publishes the session before startup and authorization
        # finish. Even cache hits must wait for an in-progress warmup.
        lock = TGCustomYield._session_locks.setdefault(d.dc_id, asyncio.Lock())
        async with lock:
            ms = c.media_sessions.get(d.dc_id)
            if ms:
                return ms
            try:
                return await c.get_session(d.dc_id, is_media=True)
            except (Exception, asyncio.CancelledError):
                failed = c.media_sessions.pop(d.dc_id, None)
                if failed is not None:
                    try:
                        await failed.stop()
                    except Exception:
                        logger.debug("Media session cleanup failed", exc_info=True)
                raise

    @classmethod
    def warm_media_session(cls, file_id_obj: FileId):
        bot = getattr(temp, "BOT", None)
        if not bot or not isinstance(file_id_obj, FileId):
            return None
        media_sessions = getattr(bot, "media_sessions", None)
        if isinstance(media_sessions, dict) and media_sessions.get(file_id_obj.dc_id):
            return None
        if not hasattr(bot, "get_session"):
            return None

        async def _warm():
            try:
                await cls().generate_media_session(bot, file_id_obj)
            except Exception:
                pass

        try:
            return asyncio.create_task(_warm())
        except RuntimeError:
            return None

    @staticmethod
    async def get_location(f: FileId):
        if f.file_type == FileType.CHAT_PHOTO:
            if f.chat_id > 0:
                peer = raw.types.InputPeerUser(user_id=f.chat_id, access_hash=f.chat_access_hash)
            elif f.chat_access_hash == 0:
                peer = raw.types.InputPeerChat(chat_id=-f.chat_id)
            else:
                peer = raw.types.InputPeerChannel(
                    channel_id=utils.get_channel_id(f.chat_id), access_hash=f.chat_access_hash
                )
            return raw.types.InputPeerPhotoFileLocation(
                peer=peer,
                photo_id=f.media_id,
                big=f.thumbnail_source
                in (
                    ThumbnailSource.CHAT_PHOTO_BIG,
                    getattr(ThumbnailSource, "CHAT_PHOTO_BIG_LEGACY", ThumbnailSource.CHAT_PHOTO_BIG),
                ),
            )
        if f.file_type == FileType.PHOTO:
            return raw.types.InputPhotoFileLocation(
                id=f.media_id,
                access_hash=f.access_hash,
                file_reference=f.file_reference,
                thumb_size=f.thumbnail_size,
            )
        return raw.types.InputDocumentFileLocation(
            id=f.media_id,
            access_hash=f.access_hash,
            file_reference=f.file_reference,
            thumb_size=f.thumbnail_size,
        )

    async def _get_chunk(self, ms, loc, offset, limit) -> bytes:
        query = raw.functions.upload.GetFile(location=loc, offset=offset, limit=limit)
        invoke = hasattr(ms, "invoke")
        attempt = 0
        while True:
            attempt += 1
            try:
                async with _sem():
                    await _wait_for_fetch_cooldown()
                    response = (await ms.invoke(query, retries=2, sleep_threshold=0)
                                if invoke else await ms.send(query))
                if not isinstance(response, raw.types.upload.File):
                    raise RuntimeError(f"Unexpected GetFile response {type(response).__name__}")
                return response.bytes
            except FloodWait as exc:
                seconds = int(getattr(exc, "value", None) or getattr(exc, "seconds", 0) or 0)
                if _policy.retry(time.monotonic(), attempt, invoke, max(0, seconds)) is None:
                    raise
                logger.warning("Telegram requested a %ss pause at offset %s", seconds, offset)
            except _RETRY_ERRORS as exc:
                delay = _policy.retry(time.monotonic(), attempt, invoke, None)
                if delay is None:
                    raise
                logger.warning("GetFile retry %s at offset %s: %r", attempt, offset, exc)
                await asyncio.sleep(delay)

    async def _read_chunk(self, props, ms, loc, offset, limit):
        def submit():
            return asyncio.create_task(self._get_chunk(ms, loc, offset, limit))

        data, task = self._chunk_reads.acquire(props, offset, limit, submit)
        if task is None:
            return data
        try:
            data = await asyncio.shield(task)
            return data
        finally:
            if self._chunk_reads.release(props, offset, limit, data):
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                elif not task.cancelled():
                    task.exception()

    async def yield_file(self, msg, offset: int, first_cut: int, last_cut: int, parts: int, chunk_size: int):
        file_props = msg if isinstance(msg, FileId) else await self.generate_file_properties(msg)
        ms = await self.generate_media_session(self.main_bot, file_props)
        loc = await self.get_location(file_props)

        stream = _engine.Stream(offset, first_cut, last_cut, parts, chunk_size, PREFETCH)

        def submit(position, size):
            return asyncio.create_task(self._read_chunk(file_props, ms, loc, position, size))

        try:
            stream.fill(submit)
            while (task := stream.take()) is not None:
                chunk = stream.accept(await task)
                stream.fill(submit)
                yield chunk
        finally:
            pending = stream.close()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
