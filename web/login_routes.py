import sys
from services.admin import accounts

import logging
import re
import secrets
import time
from collections import deque
from aiohttp import web
from web.web_assets import build_page, form_wrapper, get_auth, get_client_ip
from utils import temp
from info import ADMINS, is_bot_admin
from database.users_chats_db import web_db, get_local_now, OTPRateLimited

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)
login_routes = web.RouteTableDef()

MIN_PASSWORD_LEN = 6
_AUTH_BUCKETS = {}
_AUTH_BUCKET_WINDOWS = {}
_AUTH_BUCKET_LIMIT = 4000
_client_ip = get_client_ip


def _prune_bucket(key, window):
    now = time.time()
    q = _AUTH_BUCKETS.get(key)
    if q is None:
        _AUTH_BUCKET_WINDOWS.pop(key, None)
        return None
    while q and now - q[0] >= window:
        q.popleft()
    if not q:
        _AUTH_BUCKETS.pop(key, None)
        _AUTH_BUCKET_WINDOWS.pop(key, None)
        return None
    return q


def _prune_all_buckets():
    # Login uses five-minute windows, registration/reset ten-minute windows.
    # Never prune one bucket using the duration of an unrelated request.
    for key in list(_AUTH_BUCKETS):
        _prune_bucket(key, _AUTH_BUCKET_WINDOWS.get(key, 600))


def _is_throttled(key, limit, window):
    q = _prune_bucket(key, window)
    if q is not None:
        return len(q) >= limit
    if len(_AUTH_BUCKETS) >= _AUTH_BUCKET_LIMIT:
        _prune_all_buckets()
    # At capacity, fail closed for new identities rather than erasing every
    # active limit and allowing an attacker to reset everyone else's counter.
    return len(_AUTH_BUCKETS) >= _AUTH_BUCKET_LIMIT


def _record_hit(key, window):
    q = _AUTH_BUCKETS.get(key)
    if q is None:
        if len(_AUTH_BUCKETS) >= _AUTH_BUCKET_LIMIT:
            _prune_all_buckets()
        if len(_AUTH_BUCKETS) >= _AUTH_BUCKET_LIMIT:
            return
        q = _AUTH_BUCKETS[key] = deque()
        _AUTH_BUCKET_WINDOWS[key] = window
    q.append(time.time())


def _is_https(req):
    return req.secure or req.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"


@login_routes.get('/login')
async def login_user(req):
    role, _ = await get_auth(req)
    if role:
        return web.HTTPFound('/dashboard')
    content = '<form action="/api/login" method="post"><input type="email" name="email" placeholder="Email Address" required><input type="password" name="password" placeholder="Password" required><button class="submit-btn" type="submit">Admin sign in</button></form><div style="margin-top:20px; display:flex; justify-content:space-between; font-size:14px;"><a href="/forgot_password" style="color:var(--muted); text-decoration:none;">Forgot Password?</a><a href="/register" style="color:var(--text); text-decoration:none; font-weight:700;">Admin setup</a></div>'
    return build_page("Sign In", form_wrapper("Sign In", content, req.query.get('err',''), req.query.get('msg','')), "login-bg")

@login_routes.post('/api/login')
async def api_login_user(req):
    return await accounts.api_login_user(_context, req)

@login_routes.get('/register')
async def register_user(req):
    content = '<form action="/api/register_step1" method="post"><input type="number" name="tg_id" placeholder="Telegram ID (e.g. 123456)" required><input type="email" name="email" placeholder="Email Address" required><input type="password" name="password" placeholder="Create Password" required><button class="submit-btn" type="submit">Send OTP via Telegram</button></form><p style="margin-top:15px; font-size:14px; color:var(--muted)">Already have an account? <a href="/login" style="color:var(--text); text-decoration:none; font-weight:700;">Sign In</a></p>'
    return build_page("Admin setup", form_wrapper("Admin setup", content, req.query.get('err','')), "login-bg")

@login_routes.post('/api/register_step1')
async def api_register_step1(req):
    return await accounts.api_register_step1(_context, req)

@login_routes.get('/verify_registration')
async def verify_registration_page(req):
    try:
        tg_id = int(req.query.get('tg_id', ''))
        if tg_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return web.HTTPFound('/register')
    content = f'<p style="color:var(--muted); margin-bottom:15px; font-size:14px;">We sent a 6-digit OTP to your Telegram bot PM.</p><form action="/api/register_step2" method="post"><input type="hidden" name="tg_id" value="{tg_id}"><input type="text" name="otp" placeholder="Enter 6-digit OTP" required><button class="submit-btn" type="submit">Verify & Admin setup</button></form>'
    return build_page("Verify Registration", form_wrapper("Verify OTP", content, req.query.get('err','')), "login-bg")

@login_routes.post('/api/register_step2')
async def api_register_step2(req):
    return await accounts.api_register_step2(_context, req)

@login_routes.get('/forgot_password')
async def forgot_password(req):
    content = '<p style="color:var(--muted); margin-bottom:15px; font-size:14px;">Enter your Telegram ID to receive an OTP.</p><form action="/api/forgot_password" method="post"><input type="number" name="tg_id" placeholder="Telegram ID" required><button class="submit-btn" type="submit">Send OTP to Telegram</button></form><hr style="border:0; border-top:1px solid var(--border); margin:25px 0;"><form action="/api/reset_password" method="post"><input type="number" name="tg_id" placeholder="Confirm TG ID" required><input type="text" name="otp" placeholder="Enter OTP" required><input type="password" name="new_password" placeholder="New Password" required><button class="submit-btn" style="background:var(--text);color:var(--card);" type="submit">Update Password</button></form>'
    return build_page("Reset Password", form_wrapper("Reset Password", content, req.query.get('err',''), req.query.get('msg','')), "login-bg")

@login_routes.post('/api/forgot_password')
async def api_forgot_password(req):
    return await accounts.api_forgot_password(_context, req)

@login_routes.post('/api/reset_password')
async def api_reset_password(req):
    return await accounts.api_reset_password(_context, req)
