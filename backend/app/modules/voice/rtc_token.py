"""RTC room tokens, a port of the AccessToken generator in Volcengine's rtc-aigc-demo (server/token.js).

Layout: "001" + app id + base64(packed message, HMAC-SHA256 signature), with little-endian integers and
length-prefixed byte strings.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time

VERSION = "001"
PRIV_PUBLISH_STREAM = 0
PRIV_PUBLISH_AUDIO_STREAM = 1
PRIV_PUBLISH_VIDEO_STREAM = 2
PRIV_PUBLISH_DATA_STREAM = 3
PRIV_SUBSCRIBE_STREAM = 4


def _pack_bytes(value: bytes) -> bytes:
    return struct.pack("<H", len(value)) + value


def build_rtc_token(
    app_id: str,
    app_key: str,
    room_id: str,
    user_id: str,
    expire_seconds: int = 24 * 3600,
    now: int | None = None,
    nonce: int | None = None,
) -> str:
    """A token that lets user_id join room_id, publish and subscribe until it expires."""
    issued_at = int(now if now is not None else time.time())
    expire_at = issued_at + expire_seconds
    # Publishing any stream implies publishing audio, video and data; 0 means the privilege never expires.
    privileges = {
        PRIV_PUBLISH_STREAM: 0,
        PRIV_PUBLISH_AUDIO_STREAM: 0,
        PRIV_PUBLISH_VIDEO_STREAM: 0,
        PRIV_PUBLISH_DATA_STREAM: 0,
        PRIV_SUBSCRIBE_STREAM: 0,
    }
    message = (
        struct.pack("<III", nonce if nonce is not None else secrets.randbits(32), issued_at, expire_at)
        + _pack_bytes(room_id.encode())
        + _pack_bytes(user_id.encode())
        + struct.pack("<H", len(privileges))
        + b"".join(struct.pack("<HI", key, value) for key, value in sorted(privileges.items()))
    )
    signature = hmac.new(app_key.encode(), message, hashlib.sha256).digest()
    content = _pack_bytes(message) + _pack_bytes(signature)
    return VERSION + app_id + base64.b64encode(content).decode()
