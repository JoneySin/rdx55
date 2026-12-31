"""Run discovery and release the process-wide clients created during imports."""
import asyncio
import sys
import unittest
from pathlib import Path


async def close_pools():
    from database.ia_filterdb import client
    from database.users_chats_db import db
    await client.close()
    if db.client is not client:
        await db.client.close()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    suite = unittest.defaultTestLoader.discover(str(root / "tests"))
    try:
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        asyncio.run(close_pools())
    sys.exit(not result.wasSuccessful())
