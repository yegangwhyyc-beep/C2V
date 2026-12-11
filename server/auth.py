"""登录会话：HMAC 签名的无状态 Cookie，不依赖数据库，重启不丢登录态。"""

import base64
import hashlib
import hmac
import json
import time

from . import config


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str) -> str:
    digest = hmac.new(
        config.AUTH_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).digest()
    return _b64e(digest)


def create_session(username: str) -> str:
    payload = json.dumps(
        {"u": username, "exp": int(time.time()) + config.AUTH_TTL_SECONDS},
        separators=(",", ":"),
    ).encode("utf-8")
    body = _b64e(payload)
    return f"{body}.{_sign(body)}"


def verify_session(token: str | None) -> str | None:
    """校验 Cookie 并返回用户名；无效或过期返回 None。"""
    if not token or "." not in token:
        return None
    body, signature = token.rsplit(".", 1)
    try:
        expected = _sign(body)
    except UnicodeEncodeError:
        return None
    if not hmac.compare_digest(expected, signature):
        return None
    try:
        data = json.loads(_b64d(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or int(data.get("exp", 0)) < int(time.time()):
        return None
    username = data.get("u")
    return username if isinstance(username, str) and username else None


def check_credentials(username: str, password: str) -> bool:
    username_ok = hmac.compare_digest(username, config.AUTH_USERNAME)
    password_ok = hmac.compare_digest(password, config.AUTH_PASSWORD)
    return username_ok and password_ok
