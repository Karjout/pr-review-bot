import hashlib
import hmac

import pytest
from fastapi import HTTPException

from app.main import _verify_signature

SECRET = "test-secret"


def _sign(body: bytes) -> str:
    return "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()


def test_valid_signature_passes() -> None:
    body = b'{"action": "opened"}'
    _verify_signature(SECRET, body, _sign(body))  # should not raise


def test_missing_signature_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        _verify_signature(SECRET, b"{}", None)
    assert exc.value.status_code == 401


def test_tampered_body_rejected() -> None:
    body = b'{"action": "opened"}'
    signature = _sign(body)
    tampered = b'{"action": "closed"}'
    with pytest.raises(HTTPException) as exc:
        _verify_signature(SECRET, tampered, signature)
    assert exc.value.status_code == 401


def test_wrong_secret_rejected() -> None:
    body = b'{"action": "opened"}'
    bad_signature = "sha256=" + hmac.new(b"wrong-secret", body, hashlib.sha256).hexdigest()
    with pytest.raises(HTTPException) as exc:
        _verify_signature(SECRET, body, bad_signature)
    assert exc.value.status_code == 401
