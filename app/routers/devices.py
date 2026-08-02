"""REST endpoints for IoT device management."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status
from motor.motor_asyncio import AsyncIOMotorCollection

from app.database import get_device_collection
from app.models.device import (
    DeviceCreate,
    DeviceResponse,
    DeviceStats,
    DeviceStatus,
    DeviceUpdate,
)
from app.routers.websocket import connection_manager
from app.services.device_service import DeviceService

router = APIRouter(prefix="/api/v1/devices", tags=["Devices"])

CollectionDependency = Annotated[
    AsyncIOMotorCollection,
    Depends(get_device_collection),
]


def service_for(collection: AsyncIOMotorCollection) -> DeviceService:
    """Build a request-scoped service with the injected collection."""

    return DeviceService(collection)


async def broadcast_device_event(
    event: str,
    device: DeviceResponse,
) -> None:
    """Broadcast a completed CRUD operation to connected clients."""

    await connection_manager.broadcast(
        {
            "event": event,
            "device_id": device.id,
            "status": device.status,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "name": device.name,
            "type": device.type,
        }
    )


@router.post("", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def create_device(
    payload: DeviceCreate,
    background_tasks: BackgroundTasks,
    collection: CollectionDependency,
) -> DeviceResponse:
    device = await service_for(collection).create_device(payload)
    background_tasks.add_task(broadcast_device_event, "device_created", device)
    return device


@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    collection: CollectionDependency,
    device_status: Annotated[DeviceStatus | None, Query(alias="status")] = None,
    device_type: Annotated[
        str | None,
        Query(alias="type", min_length=1, max_length=80),
    ] = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=101)] = 20,
) -> list[DeviceResponse]:
    return await service_for(collection).list_devices(
        device_status=device_status,
        device_type=device_type,
        skip=skip,
        limit=limit,
    )


# This route must be declared before /{device_id} to avoid a path collision.
@router.get("/stats", response_model=DeviceStats)
async def get_device_stats(collection: CollectionDependency) -> DeviceStats:
    return await service_for(collection).get_stats()


@router.get("/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: str,
    collection: CollectionDependency,
) -> DeviceResponse:
    return await service_for(collection).get_device(device_id)


@router.put("/{device_id}", response_model=DeviceResponse)
async def replace_device(
    device_id: str,
    payload: DeviceCreate,
    background_tasks: BackgroundTasks,
    collection: CollectionDependency,
) -> DeviceResponse:
    device = await service_for(collection).replace_device(
        device_id,
        payload,
    )
    background_tasks.add_task(broadcast_device_event, "device_updated", device)
    return device


@router.patch("/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: str,
    payload: DeviceUpdate,
    background_tasks: BackgroundTasks,
    collection: CollectionDependency,
) -> DeviceResponse:
    has_changes = bool(payload.model_fields_set)
    device = await service_for(collection).patch_device(
        device_id,
        payload,
    )
    if has_changes:
        background_tasks.add_task(broadcast_device_event, "device_updated", device)
    return device


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: str,
    background_tasks: BackgroundTasks,
    collection: CollectionDependency,
) -> Response:
    device = await service_for(collection).delete_device(device_id)
    background_tasks.add_task(broadcast_device_event, "device_deleted", device)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
