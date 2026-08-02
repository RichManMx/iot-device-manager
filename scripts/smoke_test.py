"""End-to-end smoke test against the running Docker stack."""

import asyncio
import json
from time import monotonic_ns

import httpx
import websockets


async def receive_device_event(
    websocket: websockets.ClientConnection,
    device_id: str,
    expected_event: str,
) -> dict[str, object]:
    """Ignore unrelated concurrent events and return the expected device event."""

    async with asyncio.timeout(5):
        while True:
            event: dict[str, object] = json.loads(await websocket.recv())
            if event.get("device_id") == device_id and event.get("event") == expected_event:
                return event


async def main() -> None:
    """Exercise health, CRUD, stats and ordered real WebSocket events."""

    name = f"docker-smoke-{monotonic_ns()}"
    payload = {
        "name": name,
        "type": "sensor",
        "location": "Lab",
        "status": "inactive",
        "metadata": {"source": "smoke"},
    }
    async with (
        websockets.connect("ws://localhost:8000/api/v1/ws/devices") as first_window,
        websockets.connect("ws://localhost:8000/api/v1/ws/devices") as second_window,
    ):
        async with httpx.AsyncClient(
            base_url="http://localhost:8000",
            timeout=10,
        ) as client:
            health = await client.get("/health")
            health.raise_for_status()
            created = await client.post("/api/v1/devices", json=payload)
            created.raise_for_status()
            device = created.json()
            device_id = device["id"]
            created_events = list(
                await asyncio.gather(
                    receive_device_event(first_window, device_id, "device_created"),
                    receive_device_event(second_window, device_id, "device_created"),
                )
            )

            updated = await client.patch(
                f"/api/v1/devices/{device_id}",
                json={"status": "active"},
            )
            updated.raise_for_status()
            updated_events = list(
                await asyncio.gather(
                    receive_device_event(first_window, device_id, "device_updated"),
                    receive_device_event(second_window, device_id, "device_updated"),
                )
            )
            stats = await client.get("/api/v1/devices/stats")
            deleted = await client.delete(f"/api/v1/devices/{device_id}")
            deleted_events = list(
                await asyncio.gather(
                    receive_device_event(first_window, device_id, "device_deleted"),
                    receive_device_event(second_window, device_id, "device_deleted"),
                )
            )

            assert health.json()["mongodb"] == "connected"
            for window_events in zip(
                created_events,
                updated_events,
                deleted_events,
                strict=True,
            ):
                created_event, updated_event, deleted_event = window_events
                assert [
                    created_event["event"],
                    updated_event["event"],
                    deleted_event["event"],
                ] == ["device_created", "device_updated", "device_deleted"]
                assert created_event["device_id"] == device_id
                assert created_event["status"] == "inactive"
                assert updated_event["device_id"] == device_id
                assert updated_event["status"] == "active"
                assert deleted_event["device_id"] == device_id
                assert deleted_event["status"] == "active"
            assert stats.status_code == 200
            assert stats.json()["active"] >= 1
            assert stats.json()["total"] >= 1
            assert deleted.status_code == 204
            print("HEALTH=OK")
            print("CRUD=OK")
            print("WEBSOCKET_TWO_WINDOWS=OK")
            print("STATS=OK")


if __name__ == "__main__":
    asyncio.run(main())
