"""Translate a single HTTP byte range into aligned Telegram reads."""
from dataclasses import dataclass
from mimetypes import guess_type
from urllib.parse import quote

from web.utils.custom_dl import chunk_size, offset_fix


@dataclass(frozen=True, slots=True)
class ByteRange:
    start: int
    stop: int
    size: int
    partial: bool

    @property
    def length(self):
        return self.stop - self.start

    @classmethod
    def parse(cls, header, size):
        if size <= 0:
            return None
        full = cls(0, size, size, False)
        if not header:
            return full
        unit, _, spec = header.partition("=")
        if unit.strip().lower() != "bytes":
            return full
        # A single range is sufficient for playback. Never concatenate ranges.
        left, dash, right = spec.split(",", 1)[0].strip().partition("-")
        if not dash or not (left or right):
            return full
        if any(s and (not s.isascii() or not s.isdigit() or len(s) > 24) for s in (left, right)):
            return full
        if not left:
            start, stop = max(0, size - int(right)), size
        else:
            start, stop = int(left), min(size, int(right) + 1) if right else size
        return cls(start, stop, size, True) if start < stop else None

    def chunks(self):
        block = chunk_size(self.length)
        base = offset_fix(self.start, block)
        count = (self.stop - base + block - 1) // block
        return base, self.start - base, (self.stop - 1) % block + 1, count, block

    def headers(self, info, *, inline, public):
        name = info.file_name or ("video.mp4" if info.is_video else "file.bin")
        mime = (info.mime_type or "").partition(";")[0].strip().lower()
        if mime in {"", "binary/octet-stream", "application/octet-stream"}:
            mime = guess_type(name)[0] or ("video/mp4" if info.is_video else "application/octet-stream")
        disposition = "inline" if inline and mime.startswith(("video/", "audio/")) else "attachment"
        encoded = quote(name, safe="")
        cache = "no-store" if public else "max-age=3600"
        result = {
            "Content-Type": mime,
            "Content-Disposition": f"{disposition}; filename=\"{encoded}\"; filename*=UTF-8''{encoded}",
            "Content-Length": str(self.length),
            "Cache-Control": f"private, {cache}, no-transform",
            "Accept-Ranges": "bytes",
            "X-Content-Type-Options": "nosniff",
        }
        if self.partial:
            result["Content-Range"] = f"bytes {self.start}-{self.stop - 1}/{self.size}"
        return result


async def transmit(response, chunks, expected):
    remaining = expected
    async for data in chunks:
        if len(data) > remaining:
            raise RuntimeError("Stream exceeded the requested range")
        await response.write(data)
        remaining -= len(data)
    if remaining:
        raise RuntimeError(f"Incomplete stream: {remaining} bytes missing")
    await response.write_eof()
