"""Run discovery and release the process-wide client created during imports."""
import asyncio
import sys
import unittest
from pathlib import Path


async def close_pools():
    from database.connection import client
    await client.close()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    suite = unittest.defaultTestLoader.discover(str(root / "tests"))
    try:
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        asyncio.run(close_pools())
    sys.exit(not result.wasSuccessful())
