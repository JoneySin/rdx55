"""One ordered Mongo document per Telegram bot. Only the lease holder may write."""
import time
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError


class QueueUnavailable(Exception):
    pass


class IndexStore:
    lease_seconds = 30

    def __init__(self, collection, bot_id):
        self.collection = collection
        self.key = {"_id": bot_id, "owner": uuid4().hex}
        self.failed = False

    async def claim(self):
        now = time.time()
        try:
            doc = await self.collection.find_one_and_update(
                {"_id": self.key["_id"], "$or": [
                    {"owner": self.key["owner"]}, {"expires": {"$lte": now}}]},
                {"$set": {"owner": self.key["owner"], "expires": now + self.lease_seconds},
                 "$setOnInsert": {"jobs": []}},
                upsert=True, return_document=ReturnDocument.AFTER)
        except DuplicateKeyError:
            return None  # The previous instance still owns this bot.
        self.failed = False
        return doc["jobs"]

    async def write(self, change):
        if self.failed:
            raise QueueUnavailable("Queue state needs recovery")
        try:
            result = await self.collection.update_one(
                {**self.key, "expires": {"$gt": time.time()}}, change)
            if not result.matched_count:
                raise QueueUnavailable("Expired indexing lease")
        except Exception as exc:
            self.failed = True
            raise QueueUnavailable("Reload indexing queue before continuing") from exc

    async def renew(self):
        await self.write({"$set": {"expires": time.time() + self.lease_seconds}})

    async def release(self):
        await self.collection.update_one(self.key, {"$set": {"expires": 0}})

    async def remove(self, job_id):
        await self.write({"$pull": {"jobs": {"id": job_id}}})
