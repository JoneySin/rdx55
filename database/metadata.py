"""Metadata operations. Context supplies runtime dependencies."""

import re
import base64
import asyncio
from struct import pack
from pyrogram.file_id import FileId


def build_media_meta(ctx, media, probed=None):
    w = int(getattr(media, "width", 0) or 0)
    h = int(getattr(media, "height", 0) or 0)
    if probed:
        try:
            pw, ph = int(probed.get("w") or 0), int(probed.get("h") or 0)
        except (TypeError, ValueError):
            pw = ph = 0
        if pw > 0 and ph > 0:
            w, h = pw, ph
    return {
        "v": ctx.META_SCHEMA_VERSION,
        "w": w,
        "h": h,
        "mime": str(getattr(media, "mime_type", None) or ""),
    }


def msg_media(msg):
    return getattr(msg, msg.media.value, None) if getattr(msg, "media", None) else None


def media_true_type(ctx, media):
    obj_type = type(media).__name__.lower()
    if obj_type != "document":
        return obj_type
    mime = (getattr(media, "mime_type", None) or "").lower()
    for prefix, real in ctx._DOC_MIME_TYPE_MAP:
        if mime.startswith(prefix):
            return real
    return obj_type


def has_legacy_poster(ctx, doc):
    thumb = doc.get("thumb_url")
    return (
        ctx.RESOLUTION_POLICY_FIELD not in doc
        and isinstance(thumb, str)
        and bool(ctx.SAVED_THUMBNAIL.match(thumb))
    )


def resolution_status(ctx, doc):
    quality = doc.get("quality_override")
    if isinstance(quality, str) and quality.strip():
        return "admin"
    meta = doc.get("meta")
    if isinstance(meta, dict) and meta.get("resolution_probe_v") == ctx.RESOLUTION_PROBE_VERSION:
        return "repair"
    if ctx.has_repair_failure(doc):
        return "failed"
    return "legacy" if ctx.has_legacy_poster(doc) else "pending"


async def editor_verification_status(ctx, doc, source):
    """A stored poster on one mirror must not conceal a failed source."""
    if ctx.has_repair_failure(doc):
        return "failed"
    status = ctx.resolution_status(doc)
    if status == "legacy":
        projection = {"thumb_url": 1, ctx.RETRY_FIELD: 1, ctx.RESOLUTION_FAILURE_FIELD: 1, ctx.ERROR_FIELD: 1}
        mirrors = await asyncio.gather(
            *(
                col.find_one({"_id": doc["_id"]}, projection)
                for name, col in ctx.FILE_COLLECTIONS.items()
                if name != source
            )
        )
        if any(ctx.has_repair_failure(copy) for copy in mirrors if copy):
            return "failed"
        if any(not ctx.SAVED_THUMBNAIL.match(str(copy.get("thumb_url") or "")) for copy in mirrors if copy):
            return "pending"
    return status


async def reconcile_manual_resolution(ctx, file_id, *, clear_quality=False):
    """A saved admin quality is independent of the file's thumbnail."""
    for col in ctx.FILE_COLLECTIONS.values():
        if clear_quality:
            # Removing an override exposes the last repair result, if any.
            # An unverified file returns to pending without inventing a failure.
            await col.update_one(
                {"_id": file_id, **ctx.NO_ADMIN_QUALITY}, {"$unset": {ctx.RESOLUTION_MANUAL_FIELD: ""}}
            )
            continue
        manual = {"_id": file_id, "quality_override": ctx.ADMIN_QUALITY}
        # Preserve unrelated failures and live claims. Older repairs sometimes
        # left a retry token solely for a resolution failure.
        await col.update_one(
            {
                **manual,
                ctx.RESOLUTION_FAILURE_FIELD: True,
                ctx.ERROR_FIELD: {"$exists": False},
                ctx.RETRY_FIELD: {"$exists": True, "$not": re.compile("^running:")},
            },
            {"$unset": {ctx.RETRY_FIELD: ""}},
        )
        await col.update_one(
            manual,
            {
                "$unset": {
                    ctx.RESOLUTION_FAILURE_FIELD: "",
                    ctx.PROBE_ERROR_FIELD: "",
                    ctx.RESOLUTION_MANUAL_FIELD: "",
                }
            },
        )


def build_meta_migration_query(ctx):
    return {
        "$and": [
            {"meta.err": {"$exists": False}},
            {
                "$or": [
                    {"meta.v": {"$ne": ctx.META_SCHEMA_VERSION}},
                    {
                        "$and": [
                            {"file_type": "document"},
                            {"meta.mime": {"$regex": r"^(video|audio)/"}},
                        ]
                    },
                ]
            },
        ],
    }


async def apply_media_meta_update(
    ctx,
    col,
    file_id,
    media,
    current_type=None,
    probed=None,
    *,
    extra_meta=None,
    clear_resolution_failure=False,
    repair=False,
):
    meta = ctx.build_media_meta(media, probed)
    set_payload = {f"meta.{k}": v for k, v in meta.items()}
    if extra_meta:
        set_payload.update({f"meta.{k}": v for k, v in extra_meta.items()})

    probed_dur = 0
    if probed:
        try:
            probed_dur = int(probed.get("duration") or 0)
        except (TypeError, ValueError):
            probed_dur = 0
    if probed_dur > 0:
        set_payload["duration"] = probed_dur
    else:
        duration = getattr(media, "duration", None)
        if duration:
            set_payload["duration"] = int(duration)

    if current_type is not None:
        true_type = ctx.media_true_type(media)
        if true_type != current_type:
            set_payload["file_type"] = true_type

    unset_fields = ["meta.err"]
    if clear_resolution_failure:
        unset_fields.extend(
            [ctx.RESOLUTION_FAILURE_FIELD, ctx.PROBE_ERROR_FIELD, ctx.RESOLUTION_MANUAL_FIELD]
        )
    if repair and not clear_resolution_failure:
        # A metadata-only refresh must not replace already checked dimensions
        # with Telegram attributes on this record or its mirrors.
        set_payload.pop("meta.w", None)
        set_payload.pop("meta.h", None)
    guard = ctx.NO_ADMIN_QUALITY if repair and clear_resolution_failure else {}
    result = await col.update_one(
        {"_id": file_id, **guard},
        {"$set": set_payload, "$unset": {key: "" for key in unset_fields}},
    )
    if repair and not result.matched_count:
        return None
    await ctx.propagate_file_fields(
        file_id,
        set_fields=set_payload,
        guard=guard,
        unset_fields=unset_fields,
        skip_collections=[col],
        strict=repair,
    )
    return meta


def _prepare_file_fields(ctx, media, probed=None, *, file_id=None):
    file_id = file_id or ctx.unpack_new_file_id(media.file_id)
    if not file_id:
        return None, None, None

    f_name = re.sub(r"@\w+|(_|\-|\.|\+)", " ", str(getattr(media, "file_name", None) or "")).strip()
    caption = re.sub(r"@\w+|(_|\-|\.|\+)", " ", str(getattr(media, "caption", None) or "")).strip()
    file_type = ctx.media_true_type(media)

    probed_dur = 0
    if probed:
        try:
            probed_dur = int(probed.get("duration") or 0)
        except (TypeError, ValueError):
            probed_dur = 0
    duration = probed_dur if probed_dur > 0 else int(getattr(media, "duration", 0) or 0)
    meta = ctx.build_media_meta(media, probed)

    # Indexing provides display hints only. Verification belongs to repair.
    if not (probed and probed.get("w") and probed.get("h")) and ctx.should_probe_media(
        media, getattr(media, "file_name", "") or ""
    ):
        meta["v"] = 1

    fields = {
        ctx.RESOLUTION_POLICY_FIELD: 1,
        "file_ref": media.file_id,
        "file_name": f_name,
        "file_size": getattr(media, "file_size", None) or 0,
        "file_type": file_type,
        "duration": duration,
        "meta": meta,
    }
    # Only new inserts use these fields. Existing custom posters stay intact.
    thumb = ctx.best_thumbnail_id(media)
    if thumb:
        fields["thumb_url"] = "TG_ID:" + thumb
    return file_id, fields, (caption if (ctx.USE_CAPTION_FILTER and caption) else "")


def get_resolution_text(ctx, width, height, file_name=""):
    try:
        w = int(width or 0)
        h = int(height or 0)
    except (TypeError, ValueError, OverflowError):
        w = h = 0

    if w > 0 and h > 0:
        return f"{w}×{h}"

    if file_name:
        m = ctx._FILENAME_RES_RE.search(str(file_name))
        if m:
            fw, fh = int(m.group(1)), int(m.group(2))
            if ctx._RES_MIN_W <= fw <= ctx._RES_MAX_W and ctx._RES_MIN_H <= fh <= ctx._RES_MAX_H:
                return f"{fw}×{fh}"
        m = ctx._FILENAME_QUALITY_RE.search(str(file_name))
        if m:
            value = re.sub(r"\s+", "", m.group(1)).lower()
            return value.upper() if value.endswith("k") or value == "uhd" else value
    return ""


def doc_resolution_text(ctx, doc):
    meta = doc.get("meta") or {}
    return ctx.get_resolution_text(meta.get("w", 0), meta.get("h", 0), doc.get("file_name", ""))


def encode_file_id(s: bytes) -> str:
    r, n = b"", 0
    for i in s + bytes([22]) + bytes([4]):
        if i == 0:
            n += 1
        else:
            if n:
                r += b"\x00" + bytes([n])
                n = 0
            r += bytes([i])
    return base64.urlsafe_b64encode(r).decode().rstrip("=")


def unpack_new_file_id(ctx, new_file_id: str):
    try:
        decoded = FileId.decode(new_file_id)
        return ctx.encode_file_id(
            pack("<iiqq", int(decoded.file_type), decoded.dc_id, decoded.media_id, decoded.access_hash)
        )
    except Exception as e:
        ctx.logger.error(f"unpack_new_file_id error: {e}")
        return None
