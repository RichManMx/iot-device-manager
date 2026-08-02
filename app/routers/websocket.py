"""WebSocket connection manager and real-time endpoint."""

import asyncio
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["WebSockets"])


class ConnectionManager:
    """Track active clients and broadcast JSON events safely."""

    def __init__(self) -> None:
        self._connections: list[WebSocket] = []
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.append(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            if websocket in self._connections:
                self._connections.remove(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            connections = list(self._connections)
        results = await asyncio.gather(
            *(self._send_with_timeout(websocket, message) for websocket in connections)
        )
        for websocket, delivered in zip(connections, results, strict=True):
            if delivered:
                continue
            await self.disconnect(websocket)

    @staticmethod
    async def _send_with_timeout(
        websocket: WebSocket,
        message: dict[str, Any],
    ) -> bool:
        try:
            await asyncio.wait_for(websocket.send_json(message), timeout=2.0)
            return True
        except (RuntimeError, WebSocketDisconnect, TimeoutError):
            return False


connection_manager = ConnectionManager()


@router.websocket("/api/v1/ws/devices")
async def device_events(websocket: WebSocket) -> None:
    """Keep a client connected to receive device status events."""

    await connection_manager.connect(websocket)
    try:
        while True:
            message = await websocket.receive_text()
            if message.lower() == "ping":
                await websocket.send_json({"event": "pong"})
    except (RuntimeError, WebSocketDisconnect):
        pass
    finally:
        await connection_manager.disconnect(websocket)
