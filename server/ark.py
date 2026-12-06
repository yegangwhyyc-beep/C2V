"""火山方舟 Managed Agents（知识视频场景）API 客户端。"""

import asyncio
import json
from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from . import config


class ArkError(Exception):
    def __init__(
        self,
        message: str,
        status: int | None = None,
        code: str | None = None,
        request_id: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.request_id = request_id
        self.retryable = retryable

    def display(self) -> str:
        parts = [self.message]
        if self.code:
            parts.append(f"[{self.code}]")
        if self.status:
            parts.append(f"HTTP {self.status}")
        if self.request_id:
            parts.append(f"请求 ID：{self.request_id}")
        return " ".join(parts)


def _truncate_utf8(text: str, limit: int = 255) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text
    return raw[:limit].decode("utf-8", errors="ignore")


def _parse_error_body(raw: bytes, status: int, request_id: str | None) -> ArkError:
    message = f"方舟接口返回 HTTP {status}"
    code = None
    retryable = status in (429, 503)
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
        err = data.get("error") or {}
        if isinstance(err, dict):
            message = err.get("message") or message
            code = err.get("code")
            retryable = bool(err.get("retryable", retryable))
    except Exception:
        text = raw.decode("utf-8", errors="replace").strip()
        if text:
            message = text[:500]
    return ArkError(message, status=status, code=code, request_id=request_id, retryable=retryable)


class ArkClient:
    def __init__(self) -> None:
        if not config.ARK_API_KEY:
            raise ArkError("服务端未配置 ARK_API_KEY，请复制 .env.example 为 .env 并填入 API Key")
        self.base = config.ARK_BASE_URL
        self.headers = {"Authorization": f"Bearer {config.ARK_API_KEY}"}

    # ------------------------------------------------------------------ 基础请求

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: list[tuple[str, str]] | None = None,
        timeout: float = 60,
    ) -> dict[str, Any]:
        url = f"{self.base}{path}"
        headers = dict(self.headers)
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            for attempt in range(3):
                try:
                    resp = await client.request(
                        method,
                        url,
                        headers=headers,
                        json=json_body,
                        params=params,
                    )
                except httpx.HTTPError as exc:
                    raise ArkError(f"无法连接方舟服务：{exc}") from exc
                if resp.status_code < 300:
                    if not resp.content:
                        return {}
                    try:
                        return resp.json()
                    except ValueError:
                        return {"raw": resp.text}
                request_id = resp.headers.get("x-request-id")
                err = _parse_error_body(resp.content, resp.status_code, request_id)
                if err.status == 429 and attempt < 2:
                    retry_after = resp.headers.get("retry-after")
                    wait = float(retry_after) if retry_after and retry_after.isdigit() else 2.0
                    await asyncio.sleep(min(wait, 10))
                    continue
                raise err
        raise ArkError("请求方舟服务失败")

    # ------------------------------------------------------------------ 会话

    async def create_session(self, title: str, tags: list[dict[str, str]]) -> dict[str, Any]:
        body = {
            "scene": config.SCENE,
            "title": _truncate_utf8(title or "知识讲解视频"),
            "tags": tags,
        }
        return await self._request("POST", "/sessions", json_body=body)

    async def get_session(self, session_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/sessions/{session_id}")

    async def delete_session(self, session_id: str) -> dict[str, Any]:
        return await self._request("DELETE", f"/sessions/{session_id}")

    # ------------------------------------------------------------------ 消息

    async def submit_message(
        self, session_id: str, event_id: str, content: list[dict[str, Any]]
    ) -> dict[str, Any]:
        body = {
            "events": [
                {
                    "id": event_id,
                    "type": "user.message",
                    "content": content,
                }
            ]
        }
        return await self._request("POST", f"/sessions/{session_id}/events", json_body=body)

    async def list_events(
        self,
        session_id: str,
        types: tuple[str, ...] = ("agent.message", "session.status_idle"),
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        params: list[tuple[str, str]] = [("types", t) for t in types]
        params.extend([("order", "desc"), ("limit", str(limit))])
        data = await self._request("GET", f"/sessions/{session_id}/events", params=params)
        return data.get("data") or []

    async def stream_events(self, session_id: str) -> AsyncIterator[dict[str, Any]]:
        url = f"{self.base}/sessions/{session_id}/events/stream"
        headers = {**self.headers, "Accept": "text/event-stream", "Cache-Control": "no-cache"}
        timeout = httpx.Timeout(connect=20, read=90, write=30, pool=30)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                async with client.stream("GET", url, headers=headers) as resp:
                    if resp.status_code >= 300:
                        raw = await resp.aread()
                        raise _parse_error_body(raw, resp.status_code, resp.headers.get("x-request-id"))
                    async for payload in _iter_sse(resp):
                        yield payload
            except httpx.HTTPError as exc:
                raise ArkError(f"SSE 连接中断：{exc}") from exc

    # ------------------------------------------------------------------ 文件

    async def upload_file(self, path: Path) -> dict[str, Any]:
        url = f"{self.base}/files"
        mime = "application/pdf" if path.suffix.lower() == ".pdf" else "application/octet-stream"
        timeout = httpx.Timeout(connect=30, read=600, write=600, pool=60)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                with path.open("rb") as fh:
                    resp = await client.post(
                        url,
                        headers=self.headers,
                        data={"purpose": "agent"},
                        files={"file": (path.name, fh, mime)},
                    )
            except httpx.HTTPError as exc:
                raise ArkError(f"上传材料失败：{exc}") from exc
        if resp.status_code >= 300:
            raise _parse_error_body(resp.content, resp.status_code, resp.headers.get("x-request-id"))
        try:
            return resp.json()
        except ValueError:
            raise ArkError("上传材料响应不是合法 JSON")

    async def get_file(self, file_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/files/{file_id}", timeout=60)

    async def wait_for_file(self, file_id: str, timeout: float = 600) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            data = await self.get_file(file_id)
            status = data.get("status")
            if status == "active" and data.get("download_url"):
                return data
            if status in ("failed", "error"):
                raise ArkError(f"材料文件处理失败：{data.get('status')}")
            if loop.time() > deadline:
                raise ArkError("材料文件处理超时，请稍后重试")
            await asyncio.sleep(2)

    # ------------------------------------------------------------------ 成片下载

    async def download(self, url: str, dest: Path) -> dict[str, Any]:
        dest.parent.mkdir(parents=True, exist_ok=True)
        timeout = httpx.Timeout(connect=20, read=300, write=60, pool=60)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            try:
                async with client.stream("GET", url) as resp:
                    if resp.status_code >= 300:
                        raise ArkError(f"下载成片失败：HTTP {resp.status_code}")
                    content_type = resp.headers.get("content-type", "")
                    size = 0
                    tmp = dest.with_suffix(dest.suffix + ".part")
                    with tmp.open("wb") as fh:
                        async for chunk in resp.aiter_bytes(1024 * 512):
                            fh.write(chunk)
                            size += len(chunk)
                    tmp.replace(dest)
            except httpx.HTTPError as exc:
                raise ArkError(f"下载成片失败：{exc}") from exc
        return {"content_type": content_type, "size": size, "path": str(dest)}


# ---------------------------------------------------------------------- SSE 解析


async def _iter_sse(resp: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    data_lines: list[str] = []
    event_id: str | None = None
    event_name: str | None = None

    async def flush() -> AsyncIterator[dict[str, Any]]:
        nonlocal data_lines, event_id, event_name
        if data_lines:
            raw = "\n".join(data_lines)
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = {"type": "raw", "raw": raw}
            if isinstance(payload, dict):
                if event_id and not payload.get("id"):
                    payload["_sse_id"] = event_id
                if event_name:
                    payload["_sse_event"] = event_name
                yield payload
        data_lines = []
        event_id = None
        event_name = None

    async for line in resp.aiter_lines():
        if line == "":
            async for payload in flush():
                yield payload
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "data":
            data_lines.append(value)
        elif field == "id":
            event_id = value
        elif field == "event":
            event_name = value
    async for payload in flush():
        yield payload
