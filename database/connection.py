"""One process-wide client for all collections in the configured database."""
from pymongo import AsyncMongoClient
from info import DATABASE_NAME, DATABASE_URL

client = AsyncMongoClient(
    DATABASE_URL, appname="RdxTv",
    minPoolSize=2, maxPoolSize=15, maxIdleTimeMS=300_000,
    serverSelectionTimeoutMS=5_000, connectTimeoutMS=10_000,
    waitQueueTimeoutMS=10_000, socketTimeoutMS=20_000,
    retryReads=True, retryWrites=True,
)
database = client[DATABASE_NAME]
