"""Signed calls to the Volcengine RTC OpenAPI (StartVoiceChat / StopVoiceChat).

Requests are signed with Volcengine's HMAC-SHA256 scheme: a canonical request is hashed into a string to
sign, which is signed with a key derived from the secret key, date, region and service.
"""

import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

RTC_HOST = "rtc.volcengineapi.com"
RTC_REGION = "cn-north-1"
RTC_SERVICE = "rtc"
RTC_API_VERSION = "2025-06-01"
REQUEST_TIMEOUT_SECONDS = 15


class VolcApiError(RuntimeError):
    pass


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode(), hashlib.sha256).digest()


def sign_request(
    access_key_id: str,
    secret_access_key: str,
    query: dict[str, str],
    body: bytes,
    now: datetime | None = None,
) -> dict[str, str]:
    """Headers for a signed POST to the RTC OpenAPI."""
    now = now or datetime.now(timezone.utc)
    x_date = now.strftime("%Y%m%dT%H%M%SZ")
    short_date = x_date[:8]
    payload_hash = _sha256_hex(body)
    headers = {
        "content-type": "application/json",
        "host": RTC_HOST,
        "x-content-sha256": payload_hash,
        "x-date": x_date,
    }
    signed_headers = ";".join(sorted(headers))
    canonical_query = "&".join(f"{quote(key, safe='-_.~')}={quote(value, safe='-_.~')}" for key, value in sorted(query.items()))
    canonical_headers = "".join(f"{key}:{headers[key]}\n" for key in sorted(headers))
    canonical_request = "\n".join(["POST", "/", canonical_query, canonical_headers, signed_headers, payload_hash])

    scope = f"{short_date}/{RTC_REGION}/{RTC_SERVICE}/request"
    string_to_sign = "\n".join(["HMAC-SHA256", x_date, scope, _sha256_hex(canonical_request.encode())])
    signing_key = _hmac(_hmac(_hmac(_hmac(secret_access_key.encode(), short_date), RTC_REGION), RTC_SERVICE), "request")
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()

    return {
        "Content-Type": headers["content-type"],
        "Host": RTC_HOST,
        "X-Content-Sha256": payload_hash,
        "X-Date": x_date,
        "Authorization": f"HMAC-SHA256 Credential={access_key_id}/{scope}, SignedHeaders={signed_headers}, Signature={signature}",
    }


def call_rtc_api(access_key_id: str, secret_access_key: str, action: str, payload: dict) -> dict:
    """Call an RTC OpenAPI action; raises VolcApiError with the platform's message on failure."""
    query = {"Action": action, "Version": RTC_API_VERSION}
    body = json.dumps(payload, ensure_ascii=False).encode()
    headers = sign_request(access_key_id, secret_access_key, query, body)
    try:
        response = httpx.post(
            f"https://{RTC_HOST}/", params=query, content=body, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS
        )
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise VolcApiError(f"{action} 请求失败：{exc}") from exc

    error = (data.get("ResponseMetadata") or {}).get("Error")
    if error:
        raise VolcApiError(f"{action} 失败：{error.get('Code')} {error.get('Message')}")
    return data
