import os, logging, gc, ctypes, asyncio, time
from contextlib import aclosing, contextmanager
from web.transfer import ByteRange, transmit
from urllib.parse import urlencode
from aiohttp import web
from web.utils.custom_dl import TGCustomYield
from web.utils.render_template import media_watch
from web.utils.media_info import get_media_info
from web.web_assets import get_auth, get_client_ip
from web.login_routes import login_user
from stream_security import verify

routes = web.RouteTableDef()
PUBLIC_WATCH = "/share/watch/{message_id}"
PUBLIC_DOWNLOAD = "/share/download/{message_id}"
PUBLIC_MEDIA_ROUTES = frozenset((PUBLIC_WATCH, PUBLIC_DOWNLOAD))
logger = logging.getLogger(__name__)

@routes.get("/", allow_head=True)
async def root_route_handler(request):
    role, _ = await get_auth(request)
    if role:
        raise web.HTTPFound('/dashboard')
    return await login_user(request)


# Previously sent PM buttons may still use this path. Validate their existing
# signatures and navigate directly to the local player without a handoff page.
@routes.get("/open-watch/{message_id}")
async def open_watch_handler(request):
    try:
        mid = int(request.match_info["message_id"])
        exp, signature = request.query.get("e"), request.query.get("s")
        if not verify(mid, exp, signature):
            return web.Response(status=403, text="Link expired or invalid", content_type="text/plain",
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        query = urlencode({"e": str(int(exp)), "s": signature})
        raise web.HTTPFound(f"/watch/{mid}?{query}", headers={"Cache-Control": "no-store",
                                                               "Referrer-Policy": "no-referrer"})
    except ValueError:
        return web.Response(status=400, text="Invalid Message ID", content_type="text/plain")


@routes.get(PUBLIC_WATCH)
@routes.get("/watch/{message_id}")
async def watch_handler(request):
    try:
        mid = int(request.match_info['message_id'])
        e, s = request.query.get("e"), request.query.get("s")
        public = request.match_info.route.resource.canonical in PUBLIC_MEDIA_ROUTES
        if not verify(mid, e, s, public=public):
            return web.Response(status=403, text="Link expired or invalid", content_type='text/plain')
        _touch_stream(mid)
        return web.Response(
            text=await media_watch(mid, f"e={int(e)}&s={s}", public=public),
            headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
                     "X-Robots-Tag": "noindex, nofollow"},
            content_type='text/html'
        )
    except ValueError:
        return web.Response(status=400, text="Invalid Message ID")
    except Exception as e:
        logger.error(f"Watch Error: {e}")
        return web.Response(status=500, text="Internal Server Error")


MAX_CONNS = max(1, int(os.environ.get("STREAM_MAX_CONNS", "30")))
MAX_CONNS_PER_IP = max(1, int(os.environ.get("STREAM_MAX_CONNS_PER_IP", "8")))
_ACTIVE_STREAMS = 0
_ACTIVE_BY_IP = {}
_ACTIVE_STREAM_MIDS = {}
_RECENT_STREAM_MIDS = {}
STREAM_IDLE_GRACE = 600
_client_ip = get_client_ip


def _touch_stream(message_id: int):
    now = time.monotonic()
    _RECENT_STREAM_MIDS[int(message_id)] = now
    if len(_RECENT_STREAM_MIDS) > 1000:
        cutoff = now - STREAM_IDLE_GRACE
        stale = [k for k, ts in _RECENT_STREAM_MIDS.items() if ts < cutoff]
        for k in stale:
            _RECENT_STREAM_MIDS.pop(k, None)


def is_message_streaming(message_id: int) -> bool:
    mid = int(message_id)
    if _ACTIVE_STREAM_MIDS.get(mid, 0) > 0:
        return True
    ts = _RECENT_STREAM_MIDS.get(mid)
    if ts is not None:
        if (time.monotonic() - ts) < STREAM_IDLE_GRACE:
            return True
        _RECENT_STREAM_MIDS.pop(mid, None)
    return False


_trim_task = None

def _trim_now():
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass

async def _trim_later(delay=8):
    try:
        await asyncio.sleep(delay)
        if _ACTIVE_STREAMS == 0:
            _trim_now()
    except asyncio.CancelledError:
        pass

def _schedule_trim():
    global _trim_task
    if _trim_task and not _trim_task.done():
        _trim_task.cancel()
    _trim_task = asyncio.ensure_future(_trim_later())

@routes.get(PUBLIC_DOWNLOAD)
@routes.get("/download/{message_id}")
async def download_handler(request):
    try:
        mid = int(request.match_info['message_id'])
    except ValueError:
        return web.Response(status=400, text="Invalid Message ID")

    public = request.match_info.route.resource.canonical in PUBLIC_MEDIA_ROUTES
    if not verify(mid, request.query.get("e"), request.query.get("s"), public=public):
        return web.Response(status=403, text="Link expired or invalid", content_type='text/plain')

    return await media_download(request, mid)


@contextmanager
def _reserve(ip, mid):
    global _ACTIVE_STREAMS
    if _ACTIVE_STREAMS >= MAX_CONNS or _ACTIVE_BY_IP.get(ip, 0) >= MAX_CONNS_PER_IP:
        yield False
        return
    counters = ((_ACTIVE_BY_IP, ip), (_ACTIVE_STREAM_MIDS, mid))
    _ACTIVE_STREAMS += 1
    for table, key in counters:
        table[key] = table.get(key, 0) + 1
    try:
        _touch_stream(mid)
        yield True
    finally:
        _ACTIVE_STREAMS -= 1
        for table, key in counters:
            if table[key] == 1:
                del table[key]
            else:
                table[key] -= 1
        _touch_stream(mid)
        if not _ACTIVE_STREAMS:
            _schedule_trim()


async def media_download(request, message_id: int):
    try:
        info = await get_media_info(message_id)
        if not info:
            return web.Response(status=404, text="Media Not Supported or Not Found")
        span = ByteRange.parse(request.headers.get("Range"), info.file_size)
        if not span:
            return web.Response(status=416, headers={"Content-Range": f"bytes */{info.file_size}"})
        headers = span.headers(info, inline=request.query.get("inline") == "1",
                               public=request.match_info.route.resource.canonical in PUBLIC_MEDIA_ROUTES)
        response = web.StreamResponse(status=206 if span.partial else 200, headers=headers)
    except Exception:
        logger.exception("Stream setup failed")
        return web.Response(status=500, text="Server Error")

    if request.method == "HEAD":
        _touch_stream(message_id)
        return response

    with _reserve(_client_ip(request), int(message_id)) as acquired:
        if not acquired:
            return web.Response(status=503, text="Server busy, please retry in a few seconds",
                                headers={"Retry-After": "5"})
        try:
            await response.prepare(request)
            async with aclosing(TGCustomYield().yield_file(info.file_id_obj, *span.chunks())) as chunks:
                await transmit(response, chunks, span.length)
        except ConnectionError:
            if request.transport is not None and not request.transport.is_closing():
                raise
    return response
