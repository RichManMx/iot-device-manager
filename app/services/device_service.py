"""Async business logic for device persistence and aggregation."""

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorCollection
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.models.device import (
    DeviceCreate,
    DeviceResponse,
    DeviceStats,
    DeviceStatus,
    DeviceUpdate,
)


class DeviceService:
    """Encapsulate all MongoDB operations for IoT devices."""

    def __init__(
        self,
        collection: AsyncIOMotorCollection[dict[str, Any]],
    ) -> None:
        self.collection = collection

    async def create_device(self, payload: DeviceCreate) -> DeviceResponse:
        """Create a device while enforcing a unique name."""

        timestamp = datetime.now(timezone.utc)
        document = payload.model_dump()
        document.update(created_at=timestamp, updated_at=timestamp)
        try:
            result = await self.collection.insert_one(document)
        except DuplicateKeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A device with this name already exists",
            ) from exc
        document["_id"] = result.inserted_id
        return self._to_response(document)

    async def list_devices(
        self,
        *,
        device_status: DeviceStatus | None,
        device_type: str | None,
        skip: int,
        limit: int,
    ) -> list[DeviceResponse]:
        """List devices using indexed filters and pagination."""

        query: dict[str, Any] = {}
        if device_status is not None:
            query["status"] = device_status
        if device_type is not None:
            query["type"] = device_type
        cursor = (
            self.collection.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .skip(skip)
            .limit(limit)
        )
        return [self._to_response(document) async for document in cursor]

    async def get_device(self, device_id: str) -> DeviceResponse:
        """Return one device by MongoDB ObjectId."""

        document = await self.collection.find_one({"_id": self._object_id(device_id)})
        if document is None:
            self._raise_not_found()
        return self._to_response(document)

    async def replace_device(
        self,
        device_id: str,
        payload: DeviceCreate,
    ) -> DeviceResponse:
        """Fully replace mutable fields."""

        return await self._update_device(device_id, payload.model_dump())

    async def patch_device(
        self,
        device_id: str,
        payload: DeviceUpdate,
    ) -> DeviceResponse:
        """Update only explicitly supplied fields."""

        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            return await self.get_device(device_id)
        return await self._update_device(device_id, changes)

    async def delete_device(self, device_id: str) -> DeviceResponse:
        """Atomically delete and return a device or report it missing."""

        document = await self.collection.find_one_and_delete(
            {"_id": self._object_id(device_id)}
        )
        if document is None:
            self._raise_not_found()
        return self._to_response(document)

    async def get_stats(self) -> DeviceStats:
        """Aggregate device counts by status inside MongoDB."""

        pipeline: list[dict[str, Any]] = [
            {"$group": {"_id": "$status", "count": {"$sum": 1}}}
        ]
        counts = {"active": 0, "inactive": 0, "maintenance": 0}
        async for row in self.collection.aggregate(pipeline):
            if row["_id"] in counts:
                counts[row["_id"]] = row["count"]
        return DeviceStats(**counts, total=sum(counts.values()))

    async def _update_device(
        self,
        device_id: str,
        changes: dict[str, Any],
    ) -> DeviceResponse:
        changes["updated_at"] = datetime.now(timezone.utc)
        try:
            updated = await self.collection.find_one_and_update(
                {"_id": self._object_id(device_id)},
                {"$set": changes},
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A device with this name already exists",
            ) from exc
        if updated is None:
            self._raise_not_found()
        return self._to_response(updated)

    @staticmethod
    def _object_id(device_id: str) -> ObjectId:
        if not ObjectId.is_valid(device_id):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid device id",
            )
        return ObjectId(device_id)

    @staticmethod
    def _raise_not_found() -> None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found",
        )

    @staticmethod
    def _to_response(document: dict[str, Any]) -> DeviceResponse:
        data = {**document, "id": str(document["_id"])}
        data.pop("_id", None)
        return DeviceResponse.model_validate(data)
