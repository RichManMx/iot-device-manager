"""MongoDB lifecycle and collection dependencies."""

from typing import Any

from motor.motor_asyncio import (
    AsyncIOMotorClient,
    AsyncIOMotorCollection,
    AsyncIOMotorDatabase,
)
from pymongo import ASCENDING

from app.config import settings


class MongoDatabase:
    """Own the Motor client and expose the application's collections."""

    def __init__(self) -> None:
        self.client: AsyncIOMotorClient[dict[str, Any]] | None = None
        self.database: AsyncIOMotorDatabase[dict[str, Any]] | None = None

    async def connect(self) -> None:
        """Connect to MongoDB, validate connectivity and create indexes."""

        self.client = AsyncIOMotorClient(
            settings.mongodb_url,
            serverSelectionTimeoutMS=5_000,
            tz_aware=True,
        )
        self.database = self.client[settings.database_name]
        await self.client.admin.command("ping")
        await self.devices.create_index(
            [("name", ASCENDING)],
            unique=True,
            name="unique_device_name",
        )
        await self.devices.create_index(
            [("status", ASCENDING), ("type", ASCENDING)],
            name="device_filters",
        )

    async def disconnect(self) -> None:
        """Close the MongoDB client."""

        if self.client is not None:
            self.client.close()
        self.client = None
        self.database = None

    async def ping(self) -> bool:
        """Check that MongoDB is reachable."""

        if self.client is None:
            return False
        response: dict[str, Any] = await self.client.admin.command("ping")
        return response.get("ok") == 1.0

    @property
    def devices(self) -> AsyncIOMotorCollection[dict[str, Any]]:
        """Return the devices collection or fail if startup did not run."""

        if self.database is None:
            raise RuntimeError("MongoDB is not connected")
        return self.database.get_collection("devices")


mongodb = MongoDatabase()


def get_device_collection() -> AsyncIOMotorCollection[dict[str, Any]]:
    """FastAPI dependency returning the devices collection."""

    return mongodb.devices
