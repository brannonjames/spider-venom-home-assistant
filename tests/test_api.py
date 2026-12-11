"""Tests for Spider Grills Venom API client."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.spider_venom.api import (
    SpiderGrillsAccountClient,
    SpiderVenomApiError,
    SpiderVenomClient,
    _Credentials,
    _redacted_body,
)


class MockResponse:
    """Minimal async HTTP response mock."""

    def __init__(self, status: int, body: str) -> None:
        self.status = status
        self._body = body

    async def text(self) -> str:
        return self._body

    async def __aenter__(self) -> MockResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


def _make_client(session: MagicMock | None = None, thing_name: str = "venom-123") -> SpiderVenomClient:
    return SpiderVenomClient(
        session=session or MagicMock(),
        endpoint="https://example-ats.iot.us-east-2.amazonaws.com/",
        identity_pool_id="us-east-2:11111111-2222-3333-4444-555555555555",
        region="us-east-2",
        thing_name=thing_name,
    )


def test_presigned_ws_path_and_signing_key() -> None:
    """Verify the MQTT WebSocket path and signing key contain required SigV4 data."""
    client = _make_client()
    creds = _Credentials(
        access_key_id="AKIAEXAMPLE",
        secret_key="secret-key-value",
        session_token="session-token-value",
        expiration=datetime.now(UTC) + timedelta(hours=1),
        identity_id="us-east-2:id-1",
    )

    path = client._presigned_ws_path(creds)

    assert path.startswith("/mqtt?X-Amz-Algorithm=AWS4-HMAC-SHA256")
    assert "X-Amz-Credential=AKIAEXAMPLE%2F" in path
    assert "X-Amz-SignedHeaders=host" in path
    assert "X-Amz-Signature=" in path
    assert "X-Amz-Security-Token=session-token-value" in path

    key1 = client._signing_key("secret-key-value", "20260725", "iotdata")
    key2 = client._signing_key("secret-key-value", "20260725", "iotdata")
    assert key1 == key2
    assert len(key1) == 32


async def test_get_shadow_fetches_and_caches_cognito_credentials() -> None:
    """Verify Cognito credentials are fetched once and cached for subsequent requests."""
    session = MagicMock()
    future_exp = (datetime.now(UTC) + timedelta(hours=1)).timestamp()
    session.post.side_effect = [
        MockResponse(200, json.dumps({"IdentityId": "us-east-2:abc"})),
        MockResponse(
            200,
            json.dumps(
                {
                    "Credentials": {
                        "AccessKeyId": "AKIA1",
                        "SecretKey": "SEC1",
                        "SessionToken": "TOK1",
                        "Expiration": future_exp,
                    }
                }
            ),
        ),
    ]
    shadow_payload = {"state": {"reported": {"mainTemp": 225}}}
    session.request.side_effect = [
        MockResponse(200, json.dumps(shadow_payload)),
        MockResponse(200, json.dumps(shadow_payload)),
    ]

    client = _make_client(session)
    with patch.object(client, "_mqtt_shadow_call", return_value=shadow_payload) as mqtt_call:
        first = await client.async_get_shadow()
        second = await client.async_get_shadow()

    assert first == shadow_payload
    assert second == shadow_payload
    assert session.post.call_count == 2
    assert mqtt_call.call_count == 2
    assert all(call.args[1] == "get" for call in mqtt_call.call_args_list)


async def test_set_target_temperature_posts_desired_payload() -> None:
    """Verify set_target_temperature sends the expected desired shadow JSON."""
    expected_payload = {"state": {"desired": {"heat": {"t2": {"trgt": 300}}}}}
    client = _make_client()
    client._credentials = _Credentials(
        access_key_id="AKIA1",
        secret_key="SEC1",
        session_token="TOK1",
        expiration=datetime.now(UTC) + timedelta(hours=1),
        identity_id="us-east-2:abc",
    )

    with patch.object(client, "_mqtt_shadow_call", return_value=expected_payload) as mqtt_call:
        result = await client.async_set_target_temperature(300)

    assert result == expected_payload
    _, action, message, token = mqtt_call.call_args.args
    assert action == "update"
    assert json.loads(message) == {**expected_payload, "clientToken": token}


async def test_iot_shadow_auth_error_retries_once() -> None:
    """Verify MQTT authorization errors refresh credentials once, then propagate."""
    client = _make_client()
    credentials = _Credentials(
        access_key_id="AKIA1",
        secret_key="SEC1",
        session_token="TOK1",
        expiration=datetime.now(UTC) + timedelta(hours=1),
        identity_id="us-east-2:abc",
    )
    get_credentials = AsyncMock(return_value=credentials)
    mqtt_call = MagicMock(
        side_effect=[
            SpiderVenomApiError("not authorized", status=403),
            SpiderVenomApiError("still not authorized", status=403),
        ]
    )

    with (
        patch.object(client, "_async_get_credentials", get_credentials),
        patch.object(client, "_mqtt_shadow_call", mqtt_call),
        pytest.raises(SpiderVenomApiError, match="still not authorized"),
    ):
        await client.async_get_shadow()

    assert get_credentials.await_count == 2
    assert mqtt_call.call_count == 2


async def test_account_client_login_and_get_devices() -> None:
    """Verify SpiderGrillsAccountClient login and device list shape handling."""
    session = MagicMock()
    account = SpiderGrillsAccountClient(session=session)

    session.request.return_value = MockResponse(200, json.dumps({"accessToken": "tok-123"}))
    assert await account.async_login(email="user@example.com", password="pw") == "tok-123"

    session.request.return_value = MockResponse(200, json.dumps({}))
    with pytest.raises(SpiderVenomApiError, match="access token"):
        await account.async_login(email="user@example.com", password="pw")

    session.request.return_value = MockResponse(401, json.dumps({"message": "Unauthorized"}))
    with pytest.raises(SpiderVenomApiError, match="HTTP 401"):
        await account.async_login(email="user@example.com", password="pw")

    for payload in (
        [{"thingName": "v1"}],
        {"data": [{"thingName": "v1"}]},
        {"devices": [{"thingName": "v1"}]},
    ):
        session.request.return_value = MockResponse(200, json.dumps(payload))
        devices = await account.async_get_devices("tok-123")
        assert devices == [{"thingName": "v1"}]

    session.request.return_value = MockResponse(200, json.dumps({"unexpected": True}))
    with pytest.raises(SpiderVenomApiError, match="unexpected shape"):
        await account.async_get_devices("tok-123")


def test_redacted_body_masks_sensitive_fields() -> None:
    """Verify sensitive JSON keys are masked by _redacted_body."""
    raw = json.dumps(
        {
            "accessToken": "secret-access",
            "refreshToken": "secret-refresh",
            "password": "secret-password",
            "Credentials": {
                "AccessKeyId": "AKIASECRET",
                "SecretKey": "SECRETKEY",
                "SessionToken": "SESSIONTOK",
            },
            "device": {"thingName": "venom-1"},
        }
    )
    redacted = json.loads(_redacted_body(raw))

    assert redacted["accessToken"] == "***REDACTED***"
    assert redacted["refreshToken"] == "***REDACTED***"
    assert redacted["password"] == "***REDACTED***"
    assert redacted["Credentials"]["AccessKeyId"] == "***REDACTED***"
    assert redacted["Credentials"]["SecretKey"] == "***REDACTED***"
    assert redacted["Credentials"]["SessionToken"] == "***REDACTED***"
    assert redacted["device"]["thingName"] == "venom-1"
