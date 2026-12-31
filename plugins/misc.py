import sys
from services.bot import identity


from pyrogram import Client, filters

from info import ADMINS
from utils import is_rate_limited

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]


@Client.on_message(filters.command("restart") & filters.user(ADMINS))
async def restart_bot(c, m):
    return await identity.restart_bot(c, m)


get_media_file_id = identity.get_media_file_id


@Client.on_message(filters.command("id"))
async def get_id(c, m):
    return await identity.get_id(_context, c, m)
