"""Profile operations. Context supplies runtime dependencies."""

from aiohttp import web


async def api_update_profile(ctx, req):
    role, tg_id = await ctx.get_auth(req)
    if not role:
        return web.HTTPFound("/login")

    d = await req.post()
    new_email = d.get("new_email", "").strip()
    new_pass = d.get("new_pass") or ""

    if not new_email:
        return web.HTTPFound("/profile?err=Email cannot be empty!")
    if new_pass and len(new_pass) < 6:
        return web.HTTPFound("/profile?err=Password must be at least 6 characters!")
    if await ctx.web_db.col.find_one({"email": new_email, "tg_id": {"$ne": tg_id}}, {"_id": 1}):
        return web.HTTPFound("/profile?err=This email is already in use by another account!")

    update_data = {"email": new_email}
    if new_pass:
        update_data["password"] = await ctx._password_work(ctx.hash_password, new_pass)

    try:
        await ctx.web_db.col.update_one({"tg_id": tg_id}, {"$set": update_data})
        return web.HTTPFound("/profile?msg=Profile updated successfully!")
    except Exception as e:
        return web.HTTPFound(f"/profile?err=Update failed: {str(e)}")
