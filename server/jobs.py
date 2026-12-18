"""任务编排：创建会话 → 准备材料 → 提交制作 → 实时监听 → 下载成片。"""

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any

from . import config, materials, prompts, store
from .ark import ArkClient, ArkError
from .materials import MaterialError

logger = logging.getLogger("product_video.jobs")

TASKS: dict[str, asyncio.Task] = {}

TOOL_USE_TYPES = {"agent.tool_use", "agent.mcp_tool_use", "agent.custom_tool_use"}
TOOL_RESULT_TYPES = {
    "agent.tool_result",
    "agent.mcp_tool_result",
    "user.custom_tool_result",
}
RESULT_KEYWORDS = (
    "成片",
    "下载视频",
    "视频已生成",
    "讲解视频",
    "制作完成",
    "video is ready",
    "final video",
)
NON_VIDEO_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".bmp",
    ".tiff",
    ".mp3",
    ".wav",
    ".m4a",
    ".pdf",
    ".html",
    ".json",
)

MD_LINK_RE = re.compile(r"\[[^\]]*\]\((https://[^)\s]+)\)")
BARE_URL_RE = re.compile(r"https://[^\s<>\"'`\)\]]+")


class _WatchState:
    def __init__(self) -> None:
        self.stop = asyncio.Event()
        self.finalized = False
        self.waiting_notified = False
        self.final_task: asyncio.Task | None = None


def start_job(job_id: str) -> None:
    task = TASKS.get(job_id)
    if task and not task.done():
        return
    TASKS[job_id] = asyncio.create_task(_run_job(job_id))


def backfill_prompts() -> None:
    """为旧版本创建、未保存 full_prompt 的历史任务补全展示用 Prompt。"""
    for job in store.list_jobs_without_prompt():
        if job["status"] in ("queued", "running"):
            continue
        try:
            blocks = _reconstruct_blocks(job)
            prompt_text = materials.blocks_to_prompt(blocks)
        except Exception:  # noqa: BLE001
            logger.exception("补全任务 %s 的 Prompt 失败", job["id"])
            continue
        if prompt_text:
            store.update_job(job["id"], full_prompt=prompt_text)


def _reconstruct_blocks(job: dict) -> list[dict]:
    material_path = job.get("material_path")
    material_kind = job.get("material_kind") or ""
    has_material = bool(material_path)
    instruction = prompts.build_instruction(
        job, has_material, material_kind == "pdf"
    )
    blocks: list[dict] = [{"type": "text", "text": instruction}]
    if has_material:
        path = Path(material_path)
        name = job.get("material_name") or path.name
        if material_kind == "pdf":
            blocks.append(
                {
                    "type": "document",
                    "title": name,
                    "context": "产品知识讲解视频的原始材料，作为讲解内容依据",
                }
            )
        elif path.is_file():
            text = materials.normalize_text(materials.extract_text(path, material_kind))
            chunks, _ = materials.chunk_text(
                text, config.TEXT_BLOCK_LIMIT, config.MAX_MATERIAL_BLOCKS
            )
            total = len(chunks)
            for index, chunk in enumerate(chunks, start=1):
                blocks.append(
                    {
                        "type": "text",
                        "text": f"【材料 {index}/{total}：{name}】\n{chunk}",
                    }
                )
    screenshots = job.get("screenshots") or []
    for index, item in enumerate(screenshots, start=1):
        blocks.append(
            {
                "type": "image",
                "title": f"图{index}：{item.get('name') or f'功能截图 {index}'}",
                "context": "手机功能操作界面截图，作为界面布局、菜单与按钮原文及位置的依据",
            }
        )
    return blocks


def resume_jobs() -> None:
    """服务重启后，仅恢复仍在生成/下载阶段且有会话 ID 的任务。"""
    for job in store.list_jobs(limit=200):
        if job["status"] not in ("queued", "running"):
            continue
        if job["stage"] == "awaiting_confirm":
            continue
        if job.get("session_id") and job["stage"] in ("generating", "downloading"):
            TASKS[job["id"]] = asyncio.create_task(_watch(job["id"], job["session_id"]))
        else:
            _fail(job["id"], "服务重启导致任务中断，请重新创建任务")


def ensure_watching(job_id: str) -> None:
    task = TASKS.get(job_id)
    if task and not task.done():
        return
    job = store.get_job(job_id)
    if job and job.get("session_id") and job["status"] == "running":
        TASKS[job_id] = asyncio.create_task(_watch(job_id, job["session_id"]))


async def cancel_job(job_id: str) -> dict[str, Any] | None:
    """取消进行中的任务：停止本地监听，并尽力通知方舟删除会话。"""
    job = store.get_job(job_id)
    if not job or job["status"] not in ("queued", "running"):
        return job
    store.update_job(
        job_id,
        status="cancelled",
        stage_detail="任务已取消",
        waiting=0,
        error=None,
    )
    store.upsert_event(
        job_id,
        f"local-cancel-{job_id}",
        "system",
        "任务已取消，已停止生成",
        None,
    )
    task = TASKS.pop(job_id, None)
    if task and not task.done():
        task.cancel()
    session_id = job.get("session_id")
    if session_id:
        try:
            await ArkClient().delete_session(session_id)
        except ArkError as exc:
            logger.warning("删除会话 %s 失败：%s", session_id, exc)
    return store.get_job(job_id)


async def submit_reply(
    job: dict, text: str, files: list[dict[str, str]] | None = None
) -> None:
    event_id = f"{job['client_job_id']}-reply-{uuid.uuid4().hex[:8]}"
    ark = ArkClient()
    blocks: list[dict] = []
    if text:
        blocks.append({"type": "text", "text": text})
    note = ""
    if files:
        file_blocks, note = await materials.prepare_reply_attachments(files, ark)
        blocks.extend(file_blocks)
    await ark.submit_message(job["session_id"], event_id, blocks)
    if blocks:
        reply_prompt = materials.blocks_to_prompt(blocks)
        current = store.get_job(job["id"]) or job
        existing = current.get("full_prompt") or ""
        combined = (
            f"{existing}\n\n==================== 补充说明 ====================\n\n{reply_prompt}"
            if existing
            else reply_prompt
        )
        store.update_job(job["id"], full_prompt=combined)
    summary = text or "已提交补充材料"
    if note:
        summary = f"{summary}（{note}）"
    store.upsert_event(job["id"], f"local-user-{event_id}", "user", summary, None)
    store.update_job(
        job["id"],
        status="running",
        stage="generating",
        stage_detail="已提交补充说明，继续制作…",
        waiting=0,
        error=None,
    )
    ensure_watching(job["id"])


# ---------------------------------------------------------------------- 主流程


async def _run_job(job_id: str) -> None:
    job = store.get_job(job_id)
    if not job:
        return
    try:
        _stage(job_id, "creating_session", "正在创建知识视频会话…")
        ark = ArkClient()
        domain, topic = prompts.resolve(job.get("domain"), job.get("topic"))
        tags = [
            {"key": "client_job_id", "value": job["client_job_id"]},
            {"key": "source", "value": "product-video-studio"},
            {"key": "domain", "value": domain},
            {"key": "topic", "value": topic},
        ]
        session = await ark.create_session(job["title"], tags)
        session_id = session.get("id")
        if not session_id:
            raise ArkError("创建会话失败：响应中缺少会话 ID")
        store.update_job(job_id, session_id=session_id)
        store.upsert_event(
            job_id,
            f"local-session-{session_id}",
            "system",
            f"会话已创建：{session_id}",
            {"session_id": session_id},
        )

        _stage(job_id, "preparing_material", "正在准备并上传材料…")
        has_material = bool(job.get("material_path"))
        instruction = prompts.build_instruction(
            job, has_material, job.get("material_kind") == "pdf"
        )
        blocks, _summary = await materials.prepare_material(job, ark, instruction)
        store.update_job(
            job_id,
            full_prompt=materials.blocks_to_prompt(blocks),
            prompt_blocks=json.dumps(blocks, ensure_ascii=False),
        )
        _stage(job_id, "awaiting_confirm", "Prompt 已生成，请确认或编辑后发起请求")
    except asyncio.CancelledError:
        raise
    except (ArkError, MaterialError) as exc:
        message = exc.display() if isinstance(exc, ArkError) else str(exc)
        _fail(job_id, message)
    except Exception as exc:  # noqa: BLE001
        logger.exception("任务 %s 执行异常", job_id)
        _fail(job_id, f"任务执行异常：{exc}")


def confirm_job(job_id: str, prompt: str | None = None) -> None:
    """用户确认（可带编辑后的 Prompt）后正式提交方舟请求。"""
    job = store.get_job(job_id)
    if not job:
        return
    if prompt and prompt.strip():
        store.update_job(job_id, full_prompt=prompt.strip())
    _stage(job_id, "submitting", "正在提交制作要求…")
    task = TASKS.get(job_id)
    if task and not task.done():
        task.cancel()
    TASKS[job_id] = asyncio.create_task(_submit_job(job_id))


def _blocks_for_submit(job: dict) -> list[dict]:
    stored: list[dict] = []
    raw_blocks = job.get("prompt_blocks")
    if raw_blocks:
        try:
            parsed = json.loads(raw_blocks)
            if isinstance(parsed, list):
                stored = parsed
        except ValueError:
            stored = []
    attachments = [
        block
        for block in stored
        if isinstance(block, dict) and block.get("type") != "text"
    ]
    prompt_text = (job.get("full_prompt") or "").strip()
    blocks: list[dict] = []
    if prompt_text:
        blocks.append({"type": "text", "text": prompt_text})
    blocks.extend(attachments)
    return blocks


async def _submit_job(job_id: str) -> None:
    job = store.get_job(job_id)
    if not job or not job.get("session_id"):
        _fail(job_id, "会话已丢失，请重试任务")
        return
    session_id = job["session_id"]
    try:
        blocks = _blocks_for_submit(job)
        if not blocks:
            raise ArkError("Prompt 内容为空，无法提交制作")
        ark = ArkClient()
        receipt = await ark.submit_message(
            session_id, f"{job['client_job_id']}-submit", blocks
        )
        receipt_id = None
        if isinstance(receipt, dict):
            data = receipt.get("data")
            if isinstance(data, list) and data:
                receipt_id = data[0].get("id")
        store.upsert_event(
            job_id,
            f"local-submitted-{session_id}",
            "system",
            "制作要求已提交。",
            {"receipt_id": receipt_id},
        )
        _stage(job_id, "generating", "视频制作中，正在实时接收进度…")
        await _watch(job_id, session_id)
    except asyncio.CancelledError:
        raise
    except (ArkError, MaterialError) as exc:
        message = exc.display() if isinstance(exc, ArkError) else str(exc)
        _fail(job_id, message)
    except Exception as exc:  # noqa: BLE001
        logger.exception("任务 %s 提交异常", job_id)
        _fail(job_id, f"任务执行异常：{exc}")


async def _watch(job_id: str, session_id: str) -> None:
    ark = ArkClient()
    state = _WatchState()

    def trigger_finalize(url: str) -> None:
        if state.finalized:
            return
        state.finalized = True
        state.final_task = asyncio.create_task(_finalize(job_id, url))
        state.stop.set()

    def trigger_fail(message: str) -> None:
        _fail(job_id, message)
        state.stop.set()

    def on_event(event: dict[str, Any]) -> None:
        try:
            _handle_event(job_id, event, trigger_finalize, trigger_fail)
        except Exception:  # noqa: BLE001
            logger.exception("处理事件失败：%s", event.get("type"))

    async def stream_loop() -> None:
        while not state.stop.is_set():
            try:
                async for event in ark.stream_events(session_id):
                    if state.stop.is_set():
                        break
                    on_event(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("SSE 连接异常，将自动重连：%s", exc)
            if state.stop.is_set():
                break
            await asyncio.sleep(config.STREAM_RETRY_DELAY)

    async def poll_loop() -> None:
        started = time.monotonic()
        while not state.stop.is_set():
            try:
                events = await ark.list_events(session_id)
                for event in reversed(events):
                    on_event(event)
                if not state.stop.is_set():
                    session = await ark.get_session(session_id)
                    status = session.get("status")
                    if status in ("failed", "terminated"):
                        trigger_fail(
                            f"会话状态为 {status}，请保留会话 ID 后重新创建任务"
                        )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("轮询消息历史失败：%s", exc)
            if state.stop.is_set():
                break
            if (
                not state.waiting_notified
                and time.monotonic() - started > config.WATCH_TIMEOUT
            ):
                # 超过预期时长不代表失败：Agent 可能仍在渲染或审稿，继续等待成片。
                state.waiting_notified = True
                logger.warning(
                    "任务 %s 已等待超过 %s 秒，继续保持等待",
                    job_id,
                    config.WATCH_TIMEOUT,
                )
                store.update_job(
                    job_id,
                    stage="generating",
                    stage_detail="任务已等待较久，Agent 仍在制作中，请保持页面打开等待成片…",
                    waiting=1,
                    error=None,
                )
            try:
                await asyncio.wait_for(state.stop.wait(), timeout=config.POLL_INTERVAL)
            except asyncio.TimeoutError:
                pass

    tasks = [asyncio.create_task(stream_loop()), asyncio.create_task(poll_loop())]
    try:
        await state.stop.wait()
    except asyncio.CancelledError:
        if state.final_task and not state.final_task.done():
            state.final_task.cancel()
        raise
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    if state.final_task:
        try:
            await state.final_task
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("成片转存异常")


# ---------------------------------------------------------------------- 事件处理


def _handle_event(job_id: str, event: dict[str, Any], trigger_finalize, trigger_fail) -> None:
    event_type = event.get("type") or ""
    event_id = _event_id(event)

    if event_type == "agent.message":
        text = _join_text(event)
        if not text:
            return
        store.upsert_event(job_id, event_id, "message", text, event)
        url = extract_url(text)
        if url and _looks_like_result(text, url):
            trigger_finalize(url)
        return

    if event_type in TOOL_USE_TYPES:
        name = (
            event.get("name")
            or (event.get("tool") or {}).get("name")
            or (event.get("tool_use") or {}).get("name")
            or "工具调用"
        )
        store.upsert_event(job_id, event_id, "tool", str(name), event)
        return

    if event_type in TOOL_RESULT_TYPES:
        label = "工具返回（错误）" if event.get("is_error") else "工具返回"
        store.upsert_event(job_id, event_id, "tool_result", label, event)
        return

    if event_type == "session.status_idle":
        reason = (event.get("stop_reason") or {}).get("type")
        if reason == "retries_exhausted":
            trigger_fail("本轮制作失败：Agent 重试次数已耗尽，请保留会话 ID 与请求 ID 后排查")


def _event_id(event: dict[str, Any]) -> str:
    for key in ("id", "_sse_id"):
        if event.get(key):
            return str(event[key])
    digest = hashlib.sha1(
        json.dumps(event, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    return f"gen-{digest}"


def _join_text(event: dict[str, Any]) -> str:
    parts: list[str] = []
    for block in event.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            value = block.get("text") or ""
            if value.strip():
                parts.append(value.strip())
    return "\n".join(parts)


def extract_url(text: str) -> str | None:
    candidates: list[str] = []
    for url in MD_LINK_RE.findall(text) + BARE_URL_RE.findall(text):
        cleaned = url.rstrip("。，、；：！？,.;:!?）)]}>'\"`")
        if cleaned.startswith("https://") and cleaned not in candidates:
            candidates.append(cleaned)
    if not candidates:
        return None
    for url in candidates:
        if ".mp4" in url.lower():
            return url
    return candidates[-1]


def _looks_like_result(text: str, url: str) -> bool:
    lowered_url = url.lower()
    path = lowered_url.split("?", 1)[0]
    if path.endswith(NON_VIDEO_SUFFIXES):
        return False
    if path.endswith((".mp4", ".mov", ".webm", ".m4v")):
        return True
    lowered = text.lower()
    if any(keyword in lowered for keyword in RESULT_KEYWORDS):
        return True
    return False


# ---------------------------------------------------------------------- 成片下载


async def _finalize(job_id: str, url: str) -> None:
    job = store.get_job(job_id)
    if not job or job["status"] == "cancelled":
        return
    store.update_job(
        job_id, status="running", stage="downloading", stage_detail="成片已生成，正在下载转存…", waiting=0
    )
    store.upsert_event(
        job_id,
        f"local-download-{job_id}",
        "system",
        "检测到成片下载地址，开始本地转存…",
        {"url": url},
    )

    filename = f"{job_id}.mp4"
    dest = config.VIDEO_DIR / filename
    ark = ArkClient()
    info = None
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            info = await ark.download(url, dest)
            content_type = (info.get("content_type") or "").lower()
            looks_video = (
                content_type.startswith("video/")
                or content_type in ("", "application/octet-stream")
                or ".mp4" in url.lower()
            )
            if info.get("size", 0) < 1024 or not looks_video:
                raise ArkError(
                    f"下载内容不是有效视频（类型 {content_type or '未知'}），链接可能尚未就绪"
                )
            break
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            dest.unlink(missing_ok=True)
            info = None
            if attempt < 3:
                await asyncio.sleep(5)

    if info is None:
        logger.warning("成片本地转存失败：%s", last_error)
        current = store.get_job(job_id)
        if not current or current["status"] == "cancelled":
            return
        store.update_job(
            job_id,
            status="completed",
            stage="completed",
            stage_detail="成片已生成，本地转存失败，可直接打开原始链接",
            video_url=url,
            video_name=None,
            video_path=None,
            error=None,
        )
        store.upsert_event(
            job_id,
            f"local-result-{job_id}",
            "result",
            f"成片已生成，但本地转存失败（{last_error}）。请使用原始链接下载。",
            {"url": url},
        )
        return

    current = store.get_job(job_id)
    if not current or current["status"] == "cancelled":
        dest.unlink(missing_ok=True)
        return

    store.update_job(
        job_id,
        status="completed",
        stage="completed",
        stage_detail="成片已生成并完成本地转存",
        waiting=0,
        video_url=url,
        video_name=filename,
        video_path=str(dest.relative_to(config.DATA_DIR)),
        error=None,
    )
    store.upsert_event(
        job_id,
        f"local-result-{job_id}",
        "result",
        "成片已生成，可在右侧预览或下载。",
        {"url": url, "video_name": filename},
    )


# ---------------------------------------------------------------------- 状态


def _stage(job_id: str, stage: str, detail: str) -> None:
    job = store.get_job(job_id)
    if not job or job["status"] in ("completed", "failed", "cancelled"):
        return
    store.update_job(
        job_id, status="running", stage=stage, stage_detail=detail, waiting=0, error=None
    )


def _fail(job_id: str, message: str) -> None:
    job = store.get_job(job_id)
    if not job or job["status"] in ("failed", "cancelled"):
        return
    logger.warning("任务 %s 失败：%s", job_id, message)
    store.update_job(
        job_id,
        status="failed",
        stage_detail=message,
        waiting=0,
        error=message,
    )
    store.upsert_event(job_id, f"local-error-{job_id}", "error", message, None)
