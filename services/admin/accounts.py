"""Accounts operations. Context supplies runtime dependencies."""

import re
import secrets
import time
from aiohttp import web


async def api_login_user(ctx, req):
    d = await req.post()
    ip = ctx._client_ip(req)
    email = str(d.get("email") or "").strip().lower()
    if ctx._is_throttled(f"login_ip:{ip}", 30, 300) or (
        email and ctx._is_throttled(f"login:{ip}:{email}", 10, 300)
    ):
        return web.HTTPFound("/login?err=Too many login attempts. Please try again later.")
    user = await ctx.web_db.verify_login(d.get("email"), d.get("password"))
    if user:
        if not ctx.is_bot_admin(int(user["tg_id"]), ctx.ADMINS):
            return web.HTTPFound("/login?err=Only bot admins can sign in.")
        if int(user["tg_id"]) in ctx.temp.BANNED_USERS:
            return web.HTTPFound("/login?err=This account is suspended.")
        key = f"login:{ip}:{email}"
        ctx._AUTH_BUCKETS.pop(key, None)
        ctx._AUTH_BUCKET_WINDOWS.pop(key, None)
        await ctx.web_db.col.update_one(
            {"tg_id": user["tg_id"]}, {"$set": {"last_login": ctx.get_local_now()}}
        )

        s = secrets.token_urlsafe(32)
        expiry = time.time() + 86400 * 7
        ctx.temp.USER_SESSIONS[s] = {"tg_id": user["tg_id"], "expiry": expiry}
        if len(ctx.temp.USER_SESSIONS) > 5000:
            now = time.time()
            for k in [k for k, v in ctx.temp.USER_SESSIONS.items() if v.get("expiry", 0) <= now]:
                ctx.temp.USER_SESSIONS.pop(k, None)
        await ctx.web_db.create_session(s, user["tg_id"], expiry)
        destination = req.cookies.get("admin_return", "")
        if not re.fullmatch(r"/(?:watch|open-watch|download)/[0-9]+(?:[?][a-zA-Z0-9_=&.-]+)?", destination):
            destination = "/dashboard"
        res = web.HTTPFound(destination)
        res.set_cookie(
            "user_session",
            s,
            max_age=86400 * 7,
            path="/",
            httponly=True,
            secure=ctx._is_https(req),
            samesite="Lax",
        )
        res.del_cookie("admin_return", path="/api/login")
        return res
    ctx._record_hit(f"login_ip:{ip}", 300)
    if email:
        ctx._record_hit(f"login:{ip}:{email}", 300)
    return web.HTTPFound("/login?err=Invalid Email or Password")


async def api_register_step1(ctx, req):
    d = await req.post()
    try:
        tg_id = int(d.get("tg_id"))
        if tg_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return web.HTTPFound("/register?err=Invalid Telegram ID")
    if not ctx.is_bot_admin(tg_id, ctx.ADMINS):
        return web.HTTPFound("/register?err=Only bot admins can create an account.")
    ip = ctx._client_ip(req)
    if ctx._is_throttled(f"reg_ip:{ip}", 10, 600) or ctx._is_throttled(f"reg_tg:{tg_id}", 5, 600):
        return web.HTTPFound("/register?err=Too many registration attempts. Please try again later.")
    ctx._record_hit(f"reg_ip:{ip}", 600)
    ctx._record_hit(f"reg_tg:{tg_id}", 600)
    email, password = d.get("email"), d.get("password")
    if not password or len(password) < ctx.MIN_PASSWORD_LEN:
        return web.HTTPFound(f"/register?err=Password must be at least {ctx.MIN_PASSWORD_LEN} characters")

    if await ctx.web_db.col.find_one({"$or": [{"tg_id": tg_id}, {"email": email}]}, {"_id": 1}):
        return web.HTTPFound(
            "/register?err=Unable to register with these details. If you already have an account, please sign in or reset your password."
        )

    otp = str(secrets.randbelow(900000) + 100000)
    now = time.time()
    for key, pending in list(ctx.temp.REG_PENDING.items()):
        if pending.get("expiry", 0) <= now:
            ctx.temp.REG_PENDING.pop(key, None)
    if len(ctx.temp.REG_PENDING) >= 2000 and tg_id not in ctx.temp.REG_PENDING:
        return web.HTTPFound("/register?err=Too many pending registrations. Please try again later.")
    ctx.temp.REG_PENDING[tg_id] = {"email": email, "password": password, "otp": otp, "expiry": now + 300}
    try:
        await ctx.temp.BOT.send_message(
            tg_id,
            f"🔐 **Web Registration Verification**\n\nSomeone is trying to link your Telegram ID to this email: `{email}`\n\n**Your OTP is:** `{otp}`\n\n_Valid for 5 mins._",
        )
    except Exception:
        if ctx.temp.REG_PENDING.get(tg_id, {}).get("otp") == otp:
            ctx.temp.REG_PENDING.pop(tg_id, None)
        return web.HTTPFound("/register?err=Failed to send OTP. Please start the Bot first in Telegram PM.")
    return web.HTTPFound(f"/verify_registration?tg_id={tg_id}")


async def api_register_step2(ctx, req):
    d = await req.post()
    try:
        tg_id = int(d.get("tg_id"))
        if tg_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return web.HTTPFound("/register?err=Invalid Request")
    if not ctx.is_bot_admin(tg_id, ctx.ADMINS):
        return web.HTTPFound("/register?err=Only bot admins can create an account.")
    otp = str(d.get("otp") or "").strip()
    if tg_id not in getattr(ctx.temp, "REG_PENDING", {}):
        return web.HTTPFound("/register?err=Session expired. Try again.")
    pending = ctx.temp.REG_PENDING[tg_id]
    if time.time() > pending["expiry"]:
        del ctx.temp.REG_PENDING[tg_id]
        return web.HTTPFound("/register?err=OTP Expired. Please restart registration.")
    pending["tries"] = pending.get("tries", 0) + 1
    if pending["tries"] > 5:
        ctx.temp.REG_PENDING.pop(tg_id, None)
        return web.HTTPFound("/register?err=Too many wrong attempts. Please start again.")
    if not secrets.compare_digest(str(pending["otp"]).encode(), otp.encode()):
        return web.HTTPFound(f"/verify_registration?tg_id={tg_id}&err=Invalid OTP")
    ctx.temp.REG_PENDING.pop(tg_id, None)
    try:
        success, msg = await ctx.web_db.create_user(tg_id, pending["email"], pending["password"])
    except Exception:
        return web.HTTPFound("/register?err=Could not complete registration. Please try again.")
    if success:
        return web.HTTPFound("/login?msg=Account created successfully! Please login.")
    return web.HTTPFound(f"/register?err={msg}")


async def api_forgot_password(ctx, req):
    try:
        tg_id = int((await req.post()).get("tg_id"))
        if tg_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return web.HTTPFound("/forgot_password?err=Invalid Telegram ID")
    if not ctx.is_bot_admin(tg_id, ctx.ADMINS):
        return web.HTTPFound("/forgot_password?err=Only bot admins can reset a password.")
    ip = ctx._client_ip(req)
    if ctx._is_throttled(f"fp_ip:{ip}", 10, 600) or ctx._is_throttled(f"fp_tg:{tg_id}", 3, 600):
        return web.HTTPFound("/forgot_password?err=Too many OTP requests. Please try again later.")
    ctx._record_hit(f"fp_ip:{ip}", 600)
    ctx._record_hit(f"fp_tg:{tg_id}", 600)
    otp = None
    try:
        otp = await ctx.web_db.generate_otp(tg_id)
    except ctx.OTPRateLimited:
        pass
    if otp:
        try:
            await ctx.temp.BOT.send_message(
                tg_id,
                f"🔐 **RdxTv Password Reset**\n\nYour Password Reset OTP is: `{otp}`\n\nValid for 10 minutes. Do not share!",
            )
        except Exception as e:
            ctx.logger.warning(f"Forgot-password OTP DM failed for {tg_id}: {e}")
    return web.HTTPFound(
        "/forgot_password?msg=If that Telegram ID is registered and can receive bot messages, an OTP has been sent to your Telegram."
    )


async def api_reset_password(ctx, req):
    d = await req.post()
    try:
        tg_id = int(d.get("tg_id"))
        if tg_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return web.HTTPFound("/forgot_password?err=Invalid Input")
    if not ctx.is_bot_admin(tg_id, ctx.ADMINS):
        return web.HTTPFound("/forgot_password?err=Only bot admins can reset a password.")
    new_password = d.get("new_password") or ""
    if len(new_password) < ctx.MIN_PASSWORD_LEN:
        return web.HTTPFound(
            f"/forgot_password?err=Password must be at least {ctx.MIN_PASSWORD_LEN} characters"
        )
    if await ctx.web_db.verify_otp_and_reset(tg_id, d.get("otp"), new_password):
        for k in [k for k, v in ctx.temp.USER_SESSIONS.items() if v.get("tg_id") == tg_id]:
            ctx.temp.USER_SESSIONS.pop(k, None)
        try:
            await ctx.web_db.delete_user_sessions(tg_id)
        except Exception:
            pass
        return web.HTTPFound("/login?msg=Password updated successfully! Please login.")
    return web.HTTPFound("/forgot_password?err=Invalid or Expired OTP.")
