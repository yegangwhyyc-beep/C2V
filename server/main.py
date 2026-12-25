"""FastAPI 入口：任务管理、SSE 实时转发、成片托管。"""

import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles

from . import auth, config, jobs, prompts, self_agent, store
from .ark import ArkClient, ArkError
from .materials import MaterialError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("product_video")


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init()
    jobs.backfill_prompts()
    jobs.resume_jobs()
    logger.info("产品知识视频工坊已启动，数据目录：%s", config.DATA_DIR)
    yield
    for task in list(jobs.TASKS.values()):
        task.cancel()
    await asyncio.gather(*jobs.TASKS.values(), return_exceptions=True)


class _NoCacheStaticFiles(StaticFiles):
    """静态资源每次回源校验，避免修复后浏览器继续使用缓存的旧脚本。"""

    async def get_response(self, path: str, scope: dict) -> Any:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


app = FastAPI(title="产品知识视频工坊", lifespan=lifespan)
app.mount("/static", _NoCacheStaticFiles(directory=str(config.WEB_DIR)), name="static")

# 无需登录即可访问的路径：登录页/登录接口/健康检查（供 K8s 探针）/静态资源。
PUBLIC_PATHS = {"/login", "/api/login", "/api/logout", "/api/health"}

if config.AUTH_ENABLED and not config._AUTH_SECRET_CONFIGURED:
    logger.warning(
        "未配置 AUTH_SECRET，已随机生成；进程重启后所有登录态会失效，生产环境请显式设置"
    )
if not config.AUTH_ENABLED:
    logger.warning("未配置 AUTH_PASSWORD，登录认证已关闭；部署到公网前请务必设置")


@app.middleware("http")
async def auth_guard(request: Request, call_next: Any) -> Any:
    path = request.url.path
    if not config.AUTH_ENABLED or path in PUBLIC_PATHS or path.startswith("/static/"):
        return await call_next(request)
    if auth.verify_session(request.cookies.get(config.AUTH_COOKIE_NAME)):
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse(
            {"detail": "未登录或登录已过期，请重新登录"}, status_code=401
        )
    return RedirectResponse(url="/login", status_code=303)


MAX_REPLY_FILES = 5


async def _save_material(material: UploadFile) -> tuple[str, str, str]:
    """校验并落盘单个上传文件，返回 (文件名, 类型, 路径)。"""
    suffix = Path(material.filename or "").suffix.lower()
    kind = config.SUPPORTED_MATERIALS.get(suffix)
    if not kind:
        raise HTTPException(
            status_code=400,
            detail="材料仅支持 PDF、Word（.doc/.docx）或 TXT 文件",
        )
    config.ensure_dirs()
    dest = config.MATERIAL_DIR / f"{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with dest.open("wb") as fh:
            while True:
                chunk = await material.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > config.MAX_MATERIAL_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"材料文件超过 {config.MAX_MATERIAL_BYTES // (1024 * 1024)} MB 限制",
                    )
                fh.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="材料文件为空")
    return material.filename or dest.name, kind, str(dest)


async def _save_screenshot(material: UploadFile) -> tuple[str, str, str]:
    """校验并落盘单张手机功能截图，返回 (文件名, 类型, 路径)。"""
    suffix = Path(material.filename or "").suffix.lower()
    is_video = suffix in config.SUPPORTED_VIDEOS
    kind = config.SUPPORTED_SCREENSHOTS.get(suffix) or config.SUPPORTED_VIDEOS.get(suffix)
    if not kind:
        raise HTTPException(
            status_code=400,
            detail="功能截图仅支持 PNG、JPG、JPEG、WEBP、GIF、BMP、TIFF、HEIC 图片，功能视频仅支持 MP4、AVI、MOV 格式",
        )
    limit = config.MAX_VIDEO_BYTES if is_video else config.MAX_SCREENSHOT_BYTES
    config.ensure_dirs()
    dest = config.MATERIAL_DIR / f"{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with dest.open("wb") as fh:
            while True:
                chunk = await material.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    label = "单个功能视频" if is_video else "单张功能截图"
                    raise HTTPException(
                        status_code=413,
                        detail=f"{label}超过 {limit // (1024 * 1024)} MB 限制",
                    )
                fh.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="功能视频为空" if is_video else "功能截图为空")
    return material.filename or dest.name, kind, str(dest)


@app.get("/login")
async def login_page() -> FileResponse:
    return FileResponse(
        config.WEB_DIR / "login.html",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


@app.post("/api/login")
async def login(username: str = Form(...), password: str = Form(...)) -> JSONResponse:
    if not config.AUTH_ENABLED:
        return JSONResponse({"ok": True})
    if not auth.check_credentials(username.strip(), password):
        raise HTTPException(status_code=400, detail="用户名或密码不正确")
    response = JSONResponse({"ok": True})
    response.set_cookie(
        config.AUTH_COOKIE_NAME,
        auth.create_session(config.AUTH_USERNAME),
        max_age=config.AUTH_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=config.AUTH_COOKIE_SECURE,
        path="/",
    )
    return response


@app.post("/api/logout")
async def logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    response.delete_cookie(config.AUTH_COOKIE_NAME, path="/")
    return response


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(
        config.WEB_DIR / "index.html",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "api_configured": bool(config.ARK_API_KEY),
        "base_url": config.ARK_BASE_URL,
        "scene": config.SCENE,
        "engine": jobs.resolve_engine(None),
        "self_agent_available": True,
    }


@app.get("/api/meta")
async def meta() -> dict[str, Any]:
    return {
        "domains": prompts.domain_options(),
        "audiences": [
            {"value": key, "label": value} for key, value in prompts.AUDIENCES.items()
        ],
        "languages": [
            {"value": key, "label": value} for key, value in prompts.LANGUAGES.items()
        ],
        "styles": [
            {"value": key, "label": item["label"]}
            for key, item in prompts.STYLES.items()
        ],
        "durations": [60, 90, 120, 180],
        "default_engine": jobs.resolve_engine(None),
        "engines": [
            {"value": value, "label": label} for value, label in jobs.ENGINE_LABELS.items()
        ],
    }


@app.post("/api/jobs")
async def create_job(
    title: str = Form(...),
    prompt: str = Form(""),
    domain: str = Form("sap"),
    topic: str = Form("GENERAL"),
    audience: str = Form(prompts.DEFAULT_AUDIENCE),
    duration: str = Form("90"),
    language: str = Form("zh"),
    aspect: str = Form(""),
    resolution: str = Form(""),
    fps: str = Form(""),
    intro: str = Form(""),
    usage_guide: str = Form(""),
    tips: str = Form(""),
    style: str = Form(""),
    engine: str = Form(""),
    material: UploadFile | None = File(None),
    screenshots: list[UploadFile] = File(default=[]),
    screenshot_notes: list[str] = Form(default=[]),
) -> dict[str, Any]:
    engine = jobs.resolve_engine(engine)
    if engine == "ark" and not config.ARK_API_KEY:
        raise HTTPException(
            status_code=400,
            detail="方舟引擎需要 ARK_API_KEY；也可以将生成引擎切换为自研 C2V Agent",
        )
    title = title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="请填写视频标题")
    if len(title.encode("utf-8")) > 255:
        raise HTTPException(status_code=400, detail="标题过长，请控制在 255 字节以内")
    domain, topic = prompts.resolve(domain, topic)
    if audience not in prompts.AUDIENCES:
        audience = prompts.DEFAULT_AUDIENCE
    if language not in prompts.LANGUAGES:
        language = "zh"
    duration_raw = str(duration).strip().lower()
    if duration_raw in ("auto", "", "0"):
        duration = 0
    else:
        try:
            duration = int(duration_raw)
        except ValueError:
            duration = 90
        duration = max(30, min(duration, 600))
    aspect = prompts.resolve_aspect(domain, aspect)
    resolution = prompts.resolve_resolution(resolution)
    fps = prompts.resolve_fps(fps)
    intro = intro.strip()[:1000]
    usage_guide = usage_guide.strip()[:2000]
    tips = tips.strip()[:1000]
    style = prompts.resolve_style(style)

    material_name = None
    material_kind = None
    material_path = None
    if material is not None and material.filename:
        material_name, material_kind, material_path = await _save_material(material)

    screenshot_files = [item for item in screenshots if item.filename]
    if len(screenshot_files) > config.MAX_SCREENSHOTS:
        raise HTTPException(
            status_code=400,
            detail=f"功能截图最多上传 {config.MAX_SCREENSHOTS} 张",
        )
    saved_screenshots: list[dict[str, str]] = []
    for index, item in enumerate(screenshot_files):
        name, kind, path = await _save_screenshot(item)
        note = (screenshot_notes[index] if index < len(screenshot_notes) else "") or ""
        saved_screenshots.append(
            {"name": name, "kind": kind, "path": path, "note": note.strip()[:200]}
        )

    job = store.create_job(
        client_job_id=uuid.uuid4().hex,
        engine=engine,
        title=title,
        domain=domain,
        topic=topic,
        audience=audience,
        duration=duration,
        language=language,
        aspect=aspect,
        resolution=resolution,
        fps=fps,
        intro=intro,
        usage_guide=usage_guide,
        tips=tips,
        style=style,
        prompt=prompt.strip(),
        material_name=material_name,
        material_kind=material_kind,
        material_path=material_path,
        screenshots=saved_screenshots or None,
    )
    jobs.start_job(job["id"])
    return job


@app.get("/api/jobs")
async def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    return store.list_jobs(limit=max(1, min(limit, 100)))


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str, after: int = 0) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    merged = dict(job)
    merged["events"] = store.get_events(job_id, after_rev=max(0, after))
    return merged


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str) -> dict[str, bool]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["status"] in ("queued", "running"):
        await jobs.cancel_job(job_id)
    store.delete_job(job_id)
    return {"deleted": True}


@app.get("/api/jobs/{job_id}/facts")
async def get_job_facts(job_id: str) -> JSONResponse:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    candidates = sorted(
        (config.SELF_WORK_DIR / job_id).glob("*/material_facts.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise HTTPException(status_code=404, detail="任务尚未生成素材事实库")
    return JSONResponse(json.loads(candidates[0].read_text(encoding="utf-8")))


@app.get("/api/jobs/{job_id}/quality")
async def get_job_quality(job_id: str) -> JSONResponse:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    candidates = sorted(
        (config.SELF_WORK_DIR / job_id).glob("*/visual_quality.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise HTTPException(status_code=404, detail="任务尚未生成视觉质量报告")
    return JSONResponse(json.loads(candidates[0].read_text(encoding="utf-8")))


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["status"] in ("completed", "failed", "cancelled"):
        raise HTTPException(status_code=400, detail="任务已结束，无需取消")
    updated = await jobs.cancel_job(job_id)
    return updated or job


@app.post("/api/jobs/{job_id}/like")
async def like_job(job_id: str, liked: bool = Form(False)) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    updated = store.update_job(job_id, liked=1 if liked else 0)
    return updated or job


@app.post("/api/jobs/{job_id}/retry")
async def retry_job(job_id: str, prompt: str = Form("")) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["status"] not in ("failed", "cancelled"):
        raise HTTPException(status_code=400, detail="仅失败或已取消的任务支持重试")
    if job.get("engine") != "self" and not config.ARK_API_KEY:
        raise HTTPException(status_code=400, detail="方舟引擎需要服务端配置 ARK_API_KEY")
    material_path = job.get("material_path")
    if material_path and not Path(material_path).is_file():
        raise HTTPException(status_code=400, detail="原任务材料文件已丢失，无法重试")
    for item in job.get("screenshots") or []:
        if not Path(item.get("path") or "").is_file():
            raise HTTPException(status_code=400, detail="原任务功能截图已丢失，无法重试")
    prompt_text = prompt.strip()
    reset_job = store.reset_job_for_retry(job_id, prompt_text or None)
    jobs.start_job(job_id, reuse_prompt=bool(prompt_text))
    return reset_job or job


@app.post("/api/jobs/{job_id}/prompt")
async def save_job_prompt(job_id: str, prompt: str = Form("")) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    awaiting = job["status"] == "running" and job["stage"] == "awaiting_confirm"
    if job["status"] not in ("failed", "cancelled") and not awaiting:
        raise HTTPException(status_code=400, detail="当前任务状态不支持保存 Prompt")
    prompt_text = prompt.strip()
    if not prompt_text:
        raise HTTPException(status_code=400, detail="Prompt 内容不能为空")
    updated = store.update_job(job_id, full_prompt=prompt_text)
    return updated or job


@app.post("/api/jobs/{job_id}/confirm")
async def confirm_job(job_id: str, prompt: str = Form("")) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["status"] != "running" or job["stage"] != "awaiting_confirm":
        raise HTTPException(status_code=400, detail="当前任务无需确认 Prompt")
    if job.get("engine") != "self" and not config.ARK_API_KEY:
        raise HTTPException(status_code=400, detail="方舟引擎需要服务端配置 ARK_API_KEY")
    jobs.confirm_job(job_id, prompt or None)
    return store.get_job(job_id) or job


@app.post("/api/jobs/{job_id}/reply")
async def reply(
    job_id: str,
    text: str = Form(""),
    materials: list[UploadFile] = File(default=[]),
) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    text = text.strip()
    if len(materials) > MAX_REPLY_FILES:
        raise HTTPException(
            status_code=400, detail=f"一次最多补充 {MAX_REPLY_FILES} 份材料"
        )
    has_file = any(item.filename for item in materials)
    if not text and not has_file:
        raise HTTPException(status_code=400, detail="请输入补充内容或上传材料")
    if not job.get("session_id"):
        raise HTTPException(status_code=400, detail="任务尚未创建会话，暂时无法补充说明")
    if job["status"] == "completed":
        raise HTTPException(status_code=400, detail="任务已完成，无需补充说明")
    if job["status"] == "failed":
        raise HTTPException(status_code=400, detail="任务已失败，请重新创建任务")
    if job["status"] == "cancelled":
        raise HTTPException(status_code=400, detail="任务已取消，请重新创建任务")
    saved: list[dict[str, str]] = []
    for item in materials:
        if not item.filename:
            continue
        name, kind, path = await _save_material(item)
        saved.append({"name": name, "kind": kind, "path": path})
    try:
        await jobs.submit_reply(job, text, saved)
    except (ArkError, self_agent.SelfAgentError, MaterialError) as exc:
        detail = exc.display() if isinstance(exc, ArkError) else str(exc)
        raise HTTPException(status_code=502, detail=detail) from exc
    updated = store.get_job(job_id)
    return updated or job


@app.get("/api/jobs/{job_id}/stream")
async def stream_job(job_id: str, request: Request, after: int = 0) -> StreamingResponse:
    if not store.get_job(job_id):
        raise HTTPException(status_code=404, detail="任务不存在")

    last_event_id = request.headers.get("last-event-id")
    cursor = max(after, int(last_event_id) if last_event_id and last_event_id.isdigit() else 0)

    async def event_generator():
        nonlocal cursor
        last_signature = None
        last_ping = asyncio.get_running_loop().time()
        while True:
            if await request.is_disconnected():
                break
            job = store.get_job(job_id)
            if not job:
                break
            signature = (
                job["status"],
                job["stage"],
                job["stage_detail"],
                job["updated_at"],
                job["video_name"],
                job["error"],
            )
            if signature != last_signature:
                last_signature = signature
                yield f"event: job\ndata: {json.dumps(job, ensure_ascii=False)}\n\n"

            events = store.get_events(job_id, after_rev=cursor)
            for event in events:
                cursor = max(cursor, int(event["rev"]))
                yield (
                    f"id: {event['rev']}\n"
                    f"event: event\n"
                    f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                )

            if job["status"] in ("completed", "failed", "cancelled"):
                yield f"event: done\ndata: {json.dumps(job, ensure_ascii=False)}\n\n"
                break

            now = asyncio.get_running_loop().time()
            if now - last_ping > 12:
                last_ping = now
                yield ": ping\n\n"
            await asyncio.sleep(0.6)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/jobs/{job_id}/material")
async def job_material(job_id: str) -> FileResponse:
    job = store.get_job(job_id)
    raw = job.get("material_path") if job else None
    if not raw:
        raise HTTPException(status_code=404, detail="讲解材料不存在")
    path = Path(raw)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="讲解材料文件已丢失")
    return FileResponse(path, filename=job.get("material_name") or path.name)


@app.get("/api/jobs/{job_id}/screenshot/{index}")
async def job_screenshot(job_id: str, index: int) -> FileResponse:
    job = store.get_job(job_id)
    items = job.get("screenshots") if job else None
    if not items or index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="功能附件不存在")
    raw = items[index].get("path")
    path = Path(raw) if raw else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="功能附件文件已丢失")
    return FileResponse(path)


@app.get("/media/{job_id}/poster.jpg")
async def video_poster(job_id: str) -> FileResponse:
    job = store.get_job(job_id)
    if not job or not job.get("video_name"):
        raise HTTPException(status_code=404, detail="成片不存在")
    source = config.VIDEO_DIR / job["video_name"]
    if not source.exists():
        raise HTTPException(status_code=404, detail="成片文件已丢失")
    poster = await asyncio.to_thread(jobs.generate_video_poster, source)
    if not poster:
        raise HTTPException(status_code=404, detail="预览图不可用")
    return FileResponse(poster, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/media/{job_id}/{filename}")
async def media(job_id: str, filename: str, download: int = 0) -> FileResponse:
    job = store.get_job(job_id)
    if not job or job.get("video_name") != filename or Path(filename).name != filename:
        raise HTTPException(status_code=404, detail="成片不存在")
    path = config.VIDEO_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="成片文件已丢失")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=filename if download else None,
    )
