"""Security tests for protected POST /api/shutdown endpoint."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

import api_server


def _fake_request(headers: dict[str, str]) -> MagicMock:
    req = MagicMock()
    req.headers = {k.lower(): v for k, v in headers.items()}
    return req


def test_shutdown_rejects_missing_token() -> None:
    with patch.dict(os.environ, {"WOLFKATHARSIS_SHUTDOWN_TOKEN": "secret-tok-123"}):
        with pytest.raises(HTTPException) as exc:
            api_server.shutdown(_fake_request({"host": "127.0.0.1:8000"}))
    assert exc.value.status_code == 403


def test_shutdown_rejects_external_origin() -> None:
    with patch.dict(os.environ, {"WOLFKATHARSIS_SHUTDOWN_TOKEN": "secret-tok-123"}):
        with pytest.raises(HTTPException) as exc:
            api_server.shutdown(
                _fake_request(
                    {
                        "x-shutdown-token": "secret-tok-123",
                        "origin": "https://evil.example.com",
                        "host": "127.0.0.1:8000",
                    }
                )
            )
    assert exc.value.status_code == 403


def test_shutdown_accepts_valid_local_token() -> None:
    with (
        patch.dict(os.environ, {"WOLFKATHARSIS_SHUTDOWN_TOKEN": "secret-tok-123"}),
        patch("threading.Timer") as mock_timer,
    ):
        result = api_server.shutdown(
            _fake_request(
                {
                    "x-shutdown-token": "secret-tok-123",
                    "origin": "http://127.0.0.1:8000",
                    "host": "127.0.0.1:8000",
                }
            )
        )
    assert result == {"status": "shutting_down"}
    mock_timer.return_value.start.assert_called_once()
