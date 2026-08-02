"""Async integration tests for the device API."""

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.database import get_device_collection
from app.main import app
from app.routers.websocket import connection_manager


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    mongo_client = AsyncMongoMockClient()
    collection = mongo_client.iot_manager.devices
    await collection.create_index("name", unique=True)

    def override_collection():  # type: ignore[no-untyped-def]
        return collection

    app.dependency_overrides[get_device_collection] = override_collection
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as api_client:
        yield api_client
    app.dependency_overrides.clear()
    mongo_client.close()


def device_payload(
    name: str,
    *,
    device_type: str = "sensor",
    status: str = "active",
) -> dict[str, object]:
    return {
        "name": name,
        "type": device_type,
        "location": "Warehouse A",
        "status": status,
        "metadata": {"firmware": "1.2.0"},
    }


@pytest.mark.asyncio
async def test_dashboard_and_static_assets_are_served(client: AsyncClient) -> None:
    dashboard = await client.get("/", headers={"Accept": "text/html"})
    rejected_html = await client.get(
        "/",
        headers={"Accept": "text/html;q=0, application/json"},
    )
    default_response = await client.get("/")
    json_response = await client.get("/", headers={"Accept": "application/json"})
    stylesheet = await client.get("/static/styles.css")
    script = await client.get("/static/app.js")

    assert dashboard.status_code == 200
    assert dashboard.headers["content-type"].startswith("text/html")
    assert dashboard.headers["vary"] == "Accept"
    assert "IoT Device Manager" in dashboard.text
    expected_info = {
        "service": "IoT Device Manager",
        "version": "1.0.0",
        "docs": "/docs",
    }
    assert default_response.json() == expected_info
    assert json_response.json() == expected_info
    assert rejected_html.json() == expected_info
    assert json_response.headers["vary"] == "Accept"
    assert stylesheet.status_code == 200
    assert stylesheet.headers["content-type"].startswith("text/css")
    assert script.status_code == 200
    assert "device_updated" in script.text


@pytest.mark.asyncio
async def test_openapi_and_api_info_preserve_api_contract(client: AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()
    api_info = await client.get("/api-info")

    assert api_info.status_code == 200
    assert api_info.json()["docs"] == "/docs"
    root_content = schema["paths"]["/"]["get"]["responses"]["200"]["content"]
    assert set(root_content) == {"application/json", "text/html"}
    assert "/api/v1/devices" in schema["paths"]
    assert set(schema["paths"]["/api/v1/devices"]) == {"get", "post"}
    assert set(schema["paths"]["/api/v1/devices/stats"]) == {"get"}
    assert set(schema["paths"]["/api/v1/devices/{device_id}"]) == {
        "get",
        "put",
        "patch",
        "delete",
    }
    assert "/docs" not in schema["paths"]


@pytest.mark.asyncio
async def test_create_device(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/devices",
        json=device_payload("temperature-01"),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "temperature-01"
    assert body["status"] == "active"
    assert len(body["id"]) == 24
    assert body["created_at"] == body["updated_at"]


@pytest.mark.asyncio
async def test_list_devices_with_filters(client: AsyncClient) -> None:
    payloads = [
        device_payload("sensor-active", status="active"),
        device_payload("sensor-maintenance", status="maintenance"),
        device_payload("gateway-active", device_type="gateway", status="active"),
    ]
    for payload in payloads:
        assert (await client.post("/api/v1/devices", json=payload)).status_code == 201

    response = await client.get(
        "/api/v1/devices",
        params={"status": "active", "type": "sensor", "skip": 0, "limit": 20},
    )

    assert response.status_code == 200
    assert [device["name"] for device in response.json()] == ["sensor-active"]


@pytest.mark.asyncio
async def test_get_device_stats(client: AsyncClient) -> None:
    for name, device_status in (
        ("active-1", "active"),
        ("active-2", "active"),
        ("inactive-1", "inactive"),
        ("maintenance-1", "maintenance"),
    ):
        response = await client.post(
            "/api/v1/devices",
            json=device_payload(name, status=device_status),
        )
        assert response.status_code == 201

    response = await client.get("/api/v1/devices/stats")

    assert response.status_code == 200
    assert response.json() == {
        "active": 2,
        "inactive": 1,
        "maintenance": 1,
        "total": 4,
    }


@pytest.mark.asyncio
async def test_duplicate_name_returns_conflict(client: AsyncClient) -> None:
    payload = device_payload("duplicate-device")
    assert (await client.post("/api/v1/devices", json=payload)).status_code == 201

    response = await client.post("/api/v1/devices", json=payload)

    assert response.status_code == 409
    assert response.json()["detail"] == "A device with this name already exists"


@pytest.mark.asyncio
async def test_duplicate_name_is_safe_under_concurrency(client: AsyncClient) -> None:
    payload = device_payload("concurrent-device")

    first, second = await asyncio.gather(
        client.post("/api/v1/devices", json=payload),
        client.post("/api/v1/devices", json=payload),
    )

    assert sorted((first.status_code, second.status_code)) == [201, 409]


@pytest.mark.asyncio
async def test_complete_crud_and_error_codes(client: AsyncClient) -> None:
    created = await client.post(
        "/api/v1/devices",
        json=device_payload("crud-device"),
    )
    device_id = created.json()["id"]

    fetched = await client.get(f"/api/v1/devices/{device_id}")
    replaced = await client.put(
        f"/api/v1/devices/{device_id}",
        json=device_payload(
            "crud-device-renamed",
            device_type="gateway",
            status="maintenance",
        ),
    )
    patched = await client.patch(
        f"/api/v1/devices/{device_id}",
        json={"location": "Warehouse B"},
    )
    deleted = await client.delete(f"/api/v1/devices/{device_id}")
    missing = await client.get(f"/api/v1/devices/{device_id}")
    invalid = await client.get("/api/v1/devices/not-an-object-id")

    assert fetched.status_code == 200
    assert replaced.status_code == 200
    assert replaced.json()["type"] == "gateway"
    assert patched.status_code == 200
    assert patched.json()["location"] == "Warehouse B"
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert missing.status_code == 404
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_strict_validation_and_pagination_limits(client: AsyncClient) -> None:
    invalid_status = await client.post(
        "/api/v1/devices",
        json=device_payload("invalid-device", status="unknown"),
    )
    extra_field_payload = device_payload("extra-device")
    extra_field_payload["unexpected"] = True
    extra_field = await client.post("/api/v1/devices", json=extra_field_payload)
    null_required = await client.patch(
        "/api/v1/devices/507f1f77bcf86cd799439011",
        json={"name": None},
    )
    lookahead_limit = await client.get("/api/v1/devices", params={"limit": 101})
    excessive_limit = await client.get("/api/v1/devices", params={"limit": 102})

    assert invalid_status.status_code == 422
    assert extra_field.status_code == 422
    assert null_required.status_code == 422
    assert lookahead_limit.status_code == 200
    assert excessive_limit.status_code == 422


@pytest.mark.asyncio
async def test_oversized_metadata_is_rejected_for_create_and_update(
    client: AsyncClient,
) -> None:
    oversized_metadata = {"payload": "x" * (33 * 1024)}
    create_payload = device_payload("oversized-device")
    create_payload["metadata"] = oversized_metadata

    created = await client.post("/api/v1/devices", json=create_payload)
    patched = await client.patch(
        "/api/v1/devices/507f1f77bcf86cd799439011",
        json={"metadata": oversized_metadata},
    )

    assert created.status_code == 422
    assert patched.status_code == 422
    assert "32 KiB" in str(created.json()["detail"])
    assert "32 KiB" in str(patched.json()["detail"])


@pytest.mark.asyncio
async def test_create_update_without_status_change_and_delete_broadcast_events(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broadcast = AsyncMock()
    monkeypatch.setattr(connection_manager, "broadcast", broadcast)
    created = await client.post(
        "/api/v1/devices",
        json=device_payload("realtime-device", status="inactive"),
    )
    device_id = created.json()["id"]
    updated = await client.patch(
        f"/api/v1/devices/{device_id}",
        json={"location": "Warehouse B"},
    )
    deleted = await client.delete(f"/api/v1/devices/{device_id}")

    assert created.status_code == 201
    assert updated.status_code == 200
    assert updated.json()["status"] == "inactive"
    assert deleted.status_code == 204
    assert broadcast.await_count == 3
    events = [call.args[0] for call in broadcast.await_args_list]
    assert [event["event"] for event in events] == [
        "device_created",
        "device_updated",
        "device_deleted",
    ]
    for event in events:
        assert event["device_id"] == device_id
        assert event["status"] == "inactive"
        assert event["timestamp"]


@pytest.mark.asyncio
async def test_same_status_patch_broadcasts_update(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = await client.post(
        "/api/v1/devices",
        json=device_payload("quiet-device", status="active"),
    )
    broadcast = AsyncMock()
    monkeypatch.setattr(connection_manager, "broadcast", broadcast)

    response = await client.patch(
        f"/api/v1/devices/{created.json()['id']}",
        json={"status": "active"},
    )

    assert response.status_code == 200
    broadcast.assert_awaited_once()
    assert broadcast.await_args.args[0]["event"] == "device_updated"


@pytest.mark.asyncio
async def test_empty_patch_does_not_broadcast(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = await client.post(
        "/api/v1/devices",
        json=device_payload("empty-patch-device", status="active"),
    )
    broadcast = AsyncMock()
    monkeypatch.setattr(connection_manager, "broadcast", broadcast)

    response = await client.patch(
        f"/api/v1/devices/{created.json()['id']}",
        json={},
    )

    assert response.status_code == 200
    broadcast.assert_not_awaited()
