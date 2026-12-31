"""Application-owned MongoDB pool. Migration clients have independent lifetimes."""

from pymongo import AsyncMongoClient
from info import DATABASE_NAME, DATABASE_URL

client = AsyncMongoClient(
    DATABASE_URL,
    minPoolSize=2,
    maxPoolSize=30,
    maxIdleTimeMS=300000,
    waitQueueTimeoutMS=10000,
    serverSelectionTimeoutMS=5000,
    connectTimeoutMS=10000,
    socketTimeoutMS=20000,
    retryWrites=True,
    retryReads=True,
)
database = client[DATABASE_NAME]
