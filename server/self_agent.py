"""自研 C2V Agent：分镜规划、旁白、模板渲染、合成与质量校验。"""

import asyncio
import copy
import json
import re
import shlex
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from . import config, critic, materials, perception, prompts, self_render


class SelfAgentError(Exception):
    pass


class EvidenceValidationError(SelfAgentError):
    pass


Progress = Callable[[str, str], None]
_SENTENCE_RE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")
_HEADING_RE = re.compile(r"^【([^】]+)】\s*$", re.MULTILINE)


def material_text(job: dict, limit: int = 24000) -> str:
    """读取本地材料正文；PDF 由可选依赖 pypdf 解析。"""
    raw_path = job.get("material_path")
    if not raw_path:
        return ""
    path = Path(raw_path)
    if not path.is_file():
        raise SelfAgentError("讲解材料文件不存在，请重新上传")
    kind = job.get("material_kind") or path.suffix.lstrip(".").lower()
    try:
        if kind == "pdf":
            try:
                from pypdf import PdfReader
            except ImportError as exc:
                raise SelfAgentError("自研引擎解析 PDF 需要 pypdf，请安装 requirements.txt 中的依赖") from exc
            reader = PdfReader(str(path))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        else:
            text = materials.extract_text(path, kind)
    except SelfAgentError:
        raise
    except Exception as exc:
        raise SelfAgentError(f"无法解析材料 {job.get('material_name') or path.name}：{exc}") from exc
    text = materials.normalize_text(text)
    if not text:
        raise SelfAgentError("未能从材料中提取文字；扫描版 PDF 请先转换为可复制文本")
    return text[:limit]


def build_prompt(job: dict) -> str:
    """生成确认页 Prompt，并把本地材料正文一并展示给用户。"""
    has_material = bool(job.get("material_path"))
    instruction = prompts.build_instruction(job, has_material, False)
    parts = [instruction]
    text = material_text(job) if has_material else ""
    if text:
        parts.append(f"【本地材料正文】\n{text}")
    notes = [
        f"{item.get('name') or '功能附件'}：{item.get('note') or '无补充说明'}"
        for item in job.get("screenshots") or []
    ]
    if notes:
        parts.append("【功能附件说明】\n" + "\n".join(notes))
    return "\n\n".join(parts)


def _prompt_sections(text: str) -> dict[str, str]:
    matches = list(_HEADING_RE.finditer(text))
    sections: dict[str, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections[match.group(1)] = text[match.end():end].strip()
    return sections


def _planning_source(job: dict) -> str:
    prompt = (job.get("full_prompt") or "").strip()
    sections = _prompt_sections(prompt)
    parts = [
        sections[key]
        for key in ("功能简介", "使用方法", "本地材料正文", "温馨提示", "功能附件说明")
        if sections.get(key)
    ]
    if not parts and sections.get("讲解要求"):
        parts.append(sections["讲解要求"])
    if "==================== 补充说明 ====================" in prompt:
        parts.append(prompt.rsplit("==================== 补充说明 ====================", 1)[1])
    if not parts:
        parts = [prompt or (job.get("prompt") or "")]
    return "\n\n".join(part for part in parts if part.strip())


def _units(text: str) -> list[str]:
    units: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip().strip("-•*")
        if not line or _HEADING_RE.match(line) or set(line) <= {"=", "-", "—"}:
            continue
        line = re.sub(r"^\d+[.、）)]\s*", "", line)
        sentences = [item.strip() for item in _SENTENCE_RE.findall(line) if item.strip()]
        current = ""
        for sentence in sentences:
            if current and len(current) + len(sentence) > 120:
                units.append(current)
                current = sentence
            else:
                current += sentence
        if current:
            units.append(current)
    return units


def _scene_title(text: str, index: int) -> str:
    if "：" in text and 0 < text.index("：") <= 20:
        return text.split("：", 1)[0]
    if ":" in text and 0 < text.index(":") <= 20:
        return text.split(":", 1)[0]
    title = re.split(r"[，。！？；,.!?;]", text, maxsplit=1)[0]
    return (title[:22] + "…" if len(title) > 22 else title) or f"要点 {index}"


def _local_plan(job: dict, facts: list[dict] | None = None) -> list[dict]:
    source = _planning_source(job)
    units = _units(source)
    if not units:
        units = [f"本视频围绕{job.get('title') or '产品功能'}，说明核心概念、使用方法和注意事项。"]
    target = int(job.get("duration") or 0)
    max_scenes = min(10, max(6, target // 10)) if target else 8
    content_limit = max(1, max_scenes - 2)
    if len(units) > content_limit:
        # 保留开头和结尾信息，中间内容均匀采样，避免只讲材料前半部分。
        indexes = sorted(
            {round(i * (len(units) - 1) / max(1, content_limit - 1)) for i in range(content_limit)}
        )
        units = [units[i] for i in indexes]
    scenes: list[dict] = [
        {
            "title": job.get("title") or "产品知识讲解",
            "subtitle": prompts.topic_label(job.get("domain"), job.get("topic")),
            "narration": f"大家好，本视频讲解{job.get('title') or '产品功能'}，帮助你快速理解关键步骤与注意事项。",
            "template": "title",
            "bullets": [],
        }
    ]
    for index, unit in enumerate(units, start=1):
        bullets = [item.strip() for item in _SENTENCE_RE.findall(unit) if item.strip()][:3]
        scenes.append(
            {
                "title": _scene_title(unit, index),
                "narration": unit,
                "bullets": bullets,
                "template": "steps" if re.search(r"步骤|首先|然后|接着|最后|操作", unit) else "bullets",
            }
        )
    scenes.append(
        {
            "title": "回顾与总结",
            "narration": f"以上就是{job.get('title') or '本次内容'}的讲解。实际操作时，请以所用产品版本和官方说明为准。",
            "bullets": ["理解核心概念", "按顺序完成关键步骤", "核对结果并留意注意事项"],
            "template": "summary",
        }
    )
    content_scenes = [scene for scene in scenes if scene.get("template") not in {"title", "summary"}]
    for scene_index, scene in enumerate(content_scenes):
        if not facts:
            break
        start = scene_index * len(facts) // len(content_scenes)
        end = (scene_index + 1) * len(facts) // len(content_scenes)
        selected = facts[start:end] or [facts[min(start, len(facts) - 1)]]
        scene["evidence_ids"] = [fact["evidence_id"] for fact in selected]
        scene["asset_ids"] = [fact["asset_id"] for fact in selected]
    return scenes


def _parse_storyboard(raw: str) -> list[dict]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        raise SelfAgentError("模型分镜响应不是 JSON 数组")
    data = json.loads(text[start:end + 1])
    scenes = []
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            continue
        narration = str(item.get("narration") or "").strip()
        if not narration:
            continue
        scenes.append(
            {
                "title": str(item.get("title") or f"第 {index} 节")[:60],
                "narration": narration[:1200],
                "subtitle": str(item.get("subtitle") or "")[:100],
                "bullets": [str(value)[:300] for value in (item.get("bullets") or [])[:4]],
                "evidence_ids": [str(value) for value in (item.get("evidence_ids") or [])[:12]],
                "asset_ids": [str(value) for value in (item.get("asset_ids") or [])[:12]],
                "actions": _parse_actions(item.get("actions")),
                "template": item.get("template") if item.get("template") in {"title", "steps", "bullets", "summary"} else "bullets",
            }
        )
    if len(scenes) < 2:
        raise SelfAgentError("模型返回的有效分镜不足")
    return scenes[:12]


def _parse_actions(value: Any) -> list[dict]:
    actions = []
    if not isinstance(value, list):
        return actions
    for item in value[:6]:
        if not isinstance(item, dict):
            continue
        action_type = str(item.get("type") or "").strip().lower()
        if action_type == "click":
            action_type = "tap"
        target = str(item.get("target_label") or "").strip()
        asset_id = str(item.get("asset_id") or "").strip()
        if action_type not in {"tap", "highlight"} or not target or not asset_id:
            continue
        actions.append(
            {
                "type": action_type,
                "asset_id": asset_id,
                "target_label": target[:100],
                "narration_anchor": str(item.get("narration_anchor") or "").strip()[:80],
            }
        )
    return actions


def _validate_scene_evidence(scenes: list[dict], facts: list[dict]) -> list[dict]:
    if not facts:
        return scenes
    fact_by_asset = {fact["asset_id"]: fact for fact in facts}
    evidence_ids = {fact["evidence_id"] for fact in facts}
    covered_assets: set[str] = set()
    for scene in scenes:
        unknown_evidence = set(scene.get("evidence_ids") or []) - evidence_ids
        unknown_assets = set(scene.get("asset_ids") or []) - set(fact_by_asset)
        if unknown_evidence or unknown_assets:
            raise EvidenceValidationError(
                f"分镜引用了不存在的证据或素材：{sorted(unknown_evidence | unknown_assets)}"
            )
        if scene.get("template") not in {"title", "summary"}:
            if not scene.get("evidence_ids"):
                raise EvidenceValidationError(f"分镜《{scene.get('title')}》缺少 evidence_ids")
            if not scene.get("asset_ids"):
                raise EvidenceValidationError(f"分镜《{scene.get('title')}》缺少 asset_ids")
        required_evidence = {
            fact_by_asset[asset_id]["evidence_id"] for asset_id in scene.get("asset_ids") or []
        }
        if not required_evidence.issubset(set(scene.get("evidence_ids") or [])):
            raise EvidenceValidationError(f"分镜《{scene.get('title')}》的素材与证据 ID 不对应")
        unknown_action_assets = {
            action["asset_id"] for action in scene.get("actions") or []
        } - set(scene.get("asset_ids") or [])
        if unknown_action_assets:
            raise EvidenceValidationError(
                f"分镜《{scene.get('title')}》的动作引用了未绑定素材：{sorted(unknown_action_assets)}"
            )
        if scene.get("template") != "title":
            covered_assets.update(scene.get("asset_ids") or [])
    missing = set(fact_by_asset) - covered_assets
    if missing:
        raise EvidenceValidationError(f"以下素材未被任何有效画面分镜引用：{sorted(missing)}")
    return scenes


async def _model_plan(job: dict, facts: list[dict]) -> list[dict]:
    if not config.SELF_LLM_MODEL:
        raise SelfAgentError("未配置分镜模型")
    source = _planning_source(job)
    if not source:
        raise SelfAgentError("没有可用于规划分镜的内容")
    system = (
        "你是知识视频导演。把材料整理成中文讲解分镜，只输出 JSON 数组。"
        "每项字段为 title、narration、bullets、template、evidence_ids、asset_ids、actions；"
        "template 只能是 title、steps、bullets、summary。"
        "首尾分别为引入和总结；narration 是可直接朗读的完整旁白，bullets 最多 3 条。"
        "图片内容只能依据素材事实库；每个内容分镜必须列出支持它的 evidence_ids 和对应 asset_ids。"
        "所有图片素材必须至少在一个非片头分镜的 asset_ids 中出现，按实际操作顺序绑定，不能遗漏或错配。"
        "actions 最多 2 项，每项含 type（tap 或 highlight）、asset_id、target_label、narration_anchor；"
        "target_label 必须逐字使用对应素材 controls 中的 label，narration_anchor 必须是 narration 中触发该动作的连续原文。"
        "只有旁白明确讲解某个已定位控件时才添加动作；不确定控件位置时不要编造动作。"
        "note_only 事实只能使用用户备注明确提供的信息，不能当作已完成视觉识别。"
        "不要编造事实库没有的操作、按钮、界面状态或结果，不要输出 Markdown 或解释。"
    )
    user = (
        f"视频标题：{job.get('title')}\n目标受众：{prompts.audience_label(job.get('audience'))}\n"
        f"目标时长：{job.get('duration') or '自适应'} 秒\n语言：{job.get('language') or 'zh'}\n"
        f"请按实际步骤生成 4 到 12 个分镜。\n\n材料与要求：\n{source[:24000]}\n\n"
        f"素材事实库（图片内容的唯一事实来源）：\n{perception.facts_for_prompt(facts)}"
    )
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                f"{config.SELF_LLM_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {config.SELF_LLM_API_KEY}"},
                json={
                    "model": config.SELF_LLM_MODEL,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "temperature": 0.2,
                },
            )
        payload = response.json()
        if response.status_code >= 300:
            error = payload.get("error") or {}
            code = error.get("code") or "HTTPError"
            message = error.get("message") or "模型接口请求失败"
            if code == "ModelNotOpen":
                message = f"模型 {config.SELF_LLM_MODEL} 尚未在当前账号开通，请在方舟控制台开通或更换 SELF_LLM_MODEL"
            raise SelfAgentError(f"分镜模型调用失败（{code}）：{message}")
        content = payload["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(item.get("text") or "" for item in content if isinstance(item, dict))
        return _validate_scene_evidence(_parse_storyboard(content), facts)
    except EvidenceValidationError:
        raise
    except Exception as exc:
        raise SelfAgentError(f"模型分镜失败：{exc}") from exc


def _estimate_duration(scene: dict, language: str) -> float:
    narration = scene.get("narration") or ""
    if language == "en":
        seconds = len(narration.split()) / 2.5 + 1.0
    else:
        seconds = len(re.sub(r"\s", "", narration)) / 4.5 + 1.0
    return max(3.0, min(seconds, 45.0))


def _tts_command(text: str, output: Path, language: str) -> list[str] | None:
    if config.SELF_TTS_COMMAND:
        command = [part.replace("{text}", text).replace("{output}", str(output)) for part in shlex.split(config.SELF_TTS_COMMAND)]
        if not any(text in part for part in command) or not any(str(output) in part for part in command):
            raise SelfAgentError("SELF_TTS_COMMAND 必须同时包含 {text} 和 {output} 占位符")
        return command
    say = shutil.which("say")
    if say:
        voice = "Tingting" if language == "zh" else "Samantha"
        return [say, "-v", voice, "-o", str(output), text]
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        return [espeak, "-v", "cmn" if language == "zh" else "en", "-w", str(output), text]
    return None


def _run_tts(text: str, output: Path, language: str) -> bool:
    command = _tts_command(text, output, language)
    if command is None:
        return False
    result = subprocess.run(command, capture_output=True, timeout=180)
    if result.returncode == 0 and output.is_file() and output.stat().st_size > 0:
        return True
    # macOS 未安装指定音色时退回系统默认音色。
    if not config.SELF_TTS_COMMAND and Path(command[0]).name == "say" and len(command) > 4:
        fallback = [command[0], "-o", str(output), text]
        result = subprocess.run(fallback, capture_output=True, timeout=180)
        if result.returncode == 0 and output.is_file() and output.stat().st_size > 0:
            return True
    detail = result.stderr.decode("utf-8", errors="replace")[-500:]
    raise SelfAgentError(f"旁白合成失败：{detail or 'TTS 命令未生成音频'}")


async def _run_ark_tts(text: str, output: Path, language: str) -> None:
    """调用方舟 Seed Audio 同步接口，生成纯人声音频并立即转存。"""
    if not config.ARK_API_KEY:
        raise SelfAgentError("SELF_TTS_MODEL 需要配置 ARK_API_KEY")
    if language == "en":
        prompt = f'Use one clear, natural English narrator at a steady pace. No music, sound effects, or ambience. Narration: "{text}"'
    else:
        prompt = f'使用清晰自然的普通话单人旁白，语速适中，不要添加背景音乐、音效或环境声。台词："{text}"'
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300, connect=20), follow_redirects=True
        ) as client:
            response = await client.post(
                f"{config.ARK_BASE_URL}/contents/generations",
                headers={"Authorization": f"Bearer {config.ARK_API_KEY}"},
                json={
                    "model": config.SELF_TTS_MODEL,
                    "content": [{"type": "text", "text": prompt}],
                    "output_format": "wav",
                    "audio_config": {"sample_rate": 44100},
                    "watermark": False,
                },
            )
            if response.status_code >= 300:
                try:
                    error = (response.json().get("error") or {}).get("message")
                except ValueError:
                    error = None
                raise SelfAgentError(
                    f"方舟音频生成失败（HTTP {response.status_code}）：{error or '请检查模型开通状态与 API Key'}"
                )
            payload = response.json()
            audios = ((payload.get("content") or {}).get("audios") or [])
            audio_url = audios[0].get("url") if audios and isinstance(audios[0], dict) else None
            if not audio_url:
                raise SelfAgentError("方舟音频生成响应中没有音频地址")
            download = await client.get(audio_url)
            download.raise_for_status()
            if len(download.content) < 1024:
                raise SelfAgentError("方舟音频下载结果无效")
            output.write_bytes(download.content)
    except SelfAgentError:
        raise
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise SelfAgentError(f"方舟音频生成调用失败：{exc}") from exc


async def _set_scene_audio(
    scene: dict,
    job: dict,
    run_dir: Path,
    index: int,
    has_tts: bool,
    revision: int = 0,
) -> None:
    suffix = f"-rev{revision}" if revision else ""
    audio_suffix = ".wav" if config.SELF_TTS_MODEL else ".aiff"
    audio_path = run_dir / f"narration-{index:02d}{suffix}{audio_suffix}"
    spoken = False
    if has_tts:
        if config.SELF_TTS_MODEL:
            await _run_ark_tts(scene["narration"], audio_path, job.get("language") or "zh")
            spoken = True
        else:
            spoken = await asyncio.to_thread(
                _run_tts, scene["narration"], audio_path, job.get("language") or "zh"
            )
    if spoken:
        scene["audio_path"] = str(audio_path)
        measured = await asyncio.to_thread(self_render.probe_duration, audio_path)
        scene["duration"] = max(2.0, measured + 0.6)
    else:
        scene.pop("audio_path", None)
        scene["duration"] = _estimate_duration(scene, job.get("language") or "zh")


async def generate(job: dict, progress: Progress) -> dict[str, Any]:
    """执行一次完整本地制作，返回成片质量校验信息。"""
    run_dir = config.SELF_WORK_DIR / job["id"] / uuid.uuid4().hex[:10]
    run_dir.mkdir(parents=True, exist_ok=True)
    progress("正在逐图理解素材并建立事实库…", "Perception：准备多模态素材感知")
    facts = await perception.perceive_materials(job, run_dir, progress)
    progress("正在基于事实库规划讲解结构与分镜…", "Planner：只能引用事实库中可证实的信息")
    planner = "local"
    try:
        scenes = await _model_plan(job, facts)
        planner = config.SELF_LLM_MODEL
    except EvidenceValidationError:
        raise
    except SelfAgentError as exc:
        if config.SELF_LLM_MODEL:
            progress("模型分镜不可用，改用本地确定性规划", f"Planner：{exc}；已切换本地规划")
        scenes = _local_plan(job, facts)
    _validate_scene_evidence(scenes, facts)

    has_tts = bool(
        config.SELF_TTS_MODEL or config.SELF_TTS_COMMAND or shutil.which("say")
        or shutil.which("espeak-ng") or shutil.which("espeak")
    )
    if not has_tts:
        progress("未检测到 TTS，将生成带字幕的无旁白视频", "TTS：当前环境无 say/espeak 且未配置 SELF_TTS_COMMAND")
    for index, scene in enumerate(scenes, start=1):
        if has_tts:
            engine = config.SELF_TTS_MODEL or "本地 TTS"
            progress(f"正在合成旁白 {index}/{len(scenes)}…", f"TTS：{engine} 正在合成第 {index} 段旁白")
        await _set_scene_audio(scene, job, run_dir, index, has_tts)

    _scale_to_target(scenes, int(job.get("duration") or 0), has_tts)
    timeline_stats = _build_visual_timeline(scenes, facts)
    visual_report, timeline_stats = await _review_and_correct(
        job, scenes, facts, run_dir, progress, has_tts, timeline_stats
    )
    visual_quality_path = run_dir / "visual_quality.json"
    storyboard_path = run_dir / "storyboard.json"
    storyboard_path.write_text(
        json.dumps(
            {
                "title": job.get("title"), "planner": planner,
                "material_facts_path": str(run_dir / "material_facts.json"),
                "visual_quality_path": str(visual_quality_path),
                "visual_quality_status": visual_report["status"],
                "fact_count": len(facts), **timeline_stats, "scenes": scenes,
            },
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )
    destination = config.VIDEO_DIR / f"{job['id']}.mp4"
    progress("正在逐镜渲染并合成 MP4…", f"Renderer：{len(scenes)} 个分镜已进入确定性模板渲染")
    info = await asyncio.to_thread(
        self_render.compose_video, scenes, job, run_dir, destination, progress
    )
    progress("成片通过分辨率、时长与完整解码校验", "QA：ffprobe 与 FFmpeg 完整解码检查通过")
    return {
        **info,
        "scene_count": len(scenes),
        "fact_count": len(facts),
        **timeline_stats,
        "material_facts_path": str(run_dir / "material_facts.json"),
        "visual_quality_path": str(visual_quality_path),
        "visual_quality_status": visual_report["status"],
        "visual_qa": {
            key: visual_report[key] for key in (
                "status", "revision_count", "correction_count", "issue_count",
                "remaining_issue_count", "unresolved_major_count", "warning_count",
                "keyframe_count", "degraded_reason",
            )
        },
        "planner": planner,
        "storyboard_path": str(storyboard_path),
        "narration": has_tts,
    }


def _apply_visual_repairs(
    scenes: list[dict], reviews: list[dict], facts: list[dict]
) -> tuple[list[dict], list[dict]]:
    candidate = copy.deepcopy(scenes)
    fact_by_asset = {fact["asset_id"]: fact for fact in facts}
    corrections = []
    fields = (
        "title", "narration", "bullets", "asset_ids", "evidence_ids", "actions", "actions_locked"
    )
    for review in reviews:
        if review.get("status") != "revise":
            continue
        repair = review.get("repair") or {}
        if not repair:
            continue
        scene_index = int(review["scene_index"])
        scene = candidate[scene_index - 1]
        before = {field: copy.deepcopy(scene.get(field)) for field in fields}
        if "title" in repair:
            if not repair["title"]:
                raise SelfAgentError(f"第 {scene_index} 镜修正标题为空")
            scene["title"] = repair["title"]
        if "narration" in repair:
            if not repair["narration"]:
                raise SelfAgentError(f"第 {scene_index} 镜修正旁白为空")
            scene["narration"] = repair["narration"]
        if "bullets" in repair:
            scene["bullets"] = repair["bullets"]
        if "asset_ids" in repair:
            unknown = set(repair["asset_ids"]) - set(fact_by_asset)
            if unknown:
                raise EvidenceValidationError(
                    f"第 {scene_index} 镜修正引用了不存在的素材：{sorted(unknown)}"
                )
            scene["asset_ids"] = repair["asset_ids"]
            scene["evidence_ids"] = [
                fact_by_asset[asset_id]["evidence_id"] for asset_id in repair["asset_ids"]
            ]
        if "actions" in repair:
            scene["actions"] = _parse_actions(repair["actions"])
            scene["actions_locked"] = True
        after = {field: copy.deepcopy(scene.get(field)) for field in fields}
        changed = [field for field in fields if before[field] != after[field]]
        if changed:
            corrections.append(
                {
                    "scene_index": scene_index,
                    "fields": changed,
                    "before": {field: before[field] for field in changed},
                    "after": {field: after[field] for field in changed},
                }
            )
    return candidate, corrections


async def _review_and_correct(
    job: dict,
    scenes: list[dict],
    facts: list[dict],
    run_dir: Path,
    progress: Progress,
    has_tts: bool,
    timeline_stats: dict,
) -> tuple[dict, dict]:
    """最多修正一轮；修正事务失败时保留原分镜，绝不把未复检画面标为通过。"""
    run_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "job_id": job["id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model": config.SELF_LLM_MODEL,
        "max_revisions": 1,
        "revision_count": 0,
        "correction_count": 0,
        "corrections": [],
        "correction_error": "",
        "passes": [],
    }
    first = await critic.review_scenes(job, scenes, facts, run_dir, 1, progress)
    report["passes"].append(first)
    final_reviews = {review["scene_index"]: review for review in first["reviews"]}
    major_reviews = [review for review in first["reviews"] if review["status"] == "revise"]

    if major_reviews:
        candidate = None
        corrections: list[dict] = []
        candidate_stats = timeline_stats
        try:
            candidate, corrections = _apply_visual_repairs(scenes, first["reviews"], facts)
            if corrections:
                _validate_scene_evidence(candidate, facts)
                for correction in corrections:
                    if "narration" not in correction["fields"]:
                        continue
                    index = correction["scene_index"]
                    progress(
                        f"正在重合成第 {index} 镜的修正旁白…",
                        f"Critic：第 {index} 镜旁白有界修正，其他分镜音频继续复用",
                    )
                    await _set_scene_audio(
                        candidate[index - 1], job, run_dir, index, has_tts, revision=1
                    )
                _scale_to_target(candidate, int(job.get("duration") or 0), has_tts)
                candidate_stats = _build_visual_timeline(candidate, facts)
        except Exception as exc:
            report["correction_error"] = str(exc)[:1000]
            progress("视觉修正未应用，保留原分镜", f"Critic：修正事务未通过校验：{exc}")

        if candidate is not None and corrections and not report["correction_error"]:
            scenes[:] = candidate
            timeline_stats = candidate_stats
            report["revision_count"] = 1
            report["correction_count"] = len(corrections)
            report["corrections"] = corrections
            corrected_indexes = [item["scene_index"] for item in corrections]
            progress(
                f"正在复检已修正的 {len(corrected_indexes)} 个分镜…",
                "Critic：第一轮修正已提交，执行第二轮关键帧复检",
            )
            second = await critic.review_scenes(
                job, scenes, facts, run_dir, 2, progress, corrected_indexes
            )
            report["passes"].append(second)
            final_reviews.update(
                {review["scene_index"]: review for review in second["reviews"]}
            )

    initial_issues = [issue for review in first["reviews"] for issue in review["issues"]]
    final_issues = [issue for review in final_reviews.values() for issue in review["issues"]]
    initial_major = sum(issue["severity"] == "major" for issue in initial_issues)
    unresolved_major = sum(issue["severity"] == "major" for issue in final_issues)
    degraded = [review for review in final_reviews.values() if review["status"] == "degraded"]
    if degraded:
        status = "degraded"
    elif unresolved_major:
        status = "needs_review"
    elif report["revision_count"]:
        status = "corrected"
    else:
        status = "passed"
    report.update(
        {
            "status": status,
            "scene_count": len(scenes),
            "issue_count": len(initial_issues),
            "resolved_issue_count": max(0, initial_major - unresolved_major),
            "remaining_issue_count": len(final_issues),
            "unresolved_major_count": unresolved_major,
            "warning_count": sum(issue["severity"] == "minor" for issue in final_issues),
            "keyframe_count": sum(
                len(review["keyframes"])
                for review_pass in report["passes"]
                for review in review_pass["reviews"]
            ),
            "degraded_reason": "；".join(
                f"第 {review['scene_index']} 镜：{review['error']}" for review in degraded
            )[:2000],
        }
    )
    destination = run_dir / "visual_quality.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(destination)
    labels = {
        "passed": "通过",
        "corrected": "修正后通过",
        "needs_review": "仍有重大问题，需人工复核",
        "degraded": "服务不可用，已明确降级",
    }
    progress(f"视觉复检：{labels[status]}", f"Critic：质量报告已写入 {destination}")
    return report, timeline_stats


def _normalized(value: str) -> str:
    return re.sub(r"[\s\-—_·•，。！？；：、,.!?;:'\"‘’“”【】\[\]（）()]", "", value).lower()


def _control_terms(label: str) -> list[str]:
    terms = [label, re.split(r"[（(]", label, maxsplit=1)[0]]
    terms.extend(re.findall(r"[【“「『]([^】”」』]+)[】”」』]", label))
    for part in re.findall(r"[（(]([^）)]+)[）)]", label):
        terms.extend(re.split(r"[，,；;]", part))
    if "称其为" in label:
        terms.append(label.split("称其为", 1)[1])
    if "备注称为" in label:
        terms.append(label.split("备注称为", 1)[1])
    cleaned = []
    for term in terms:
        value = re.sub(r"^(?:用户)?备注(?:称其|称)?为", "", term).strip(" ：:，,。；;（）()")
        normalized = _normalized(value)
        if 2 <= len(normalized) <= 60:
            cleaned.append(value)
    return list(dict.fromkeys(cleaned))


def _find_control(fact: dict, target_label: str) -> dict | None:
    controls = fact.get("controls") or []
    target = _normalized(target_label)
    for control in controls:
        if _normalized(control.get("label") or "") == target:
            return control
    candidates = []
    for control in controls:
        for term in _control_terms(control.get("label") or ""):
            normalized = _normalized(term)
            if min(len(normalized), len(target)) < 2:
                continue
            if normalized in target or target in normalized:
                candidates.append((min(len(normalized), len(target)), control))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def _infer_action(scene: dict, fact: dict) -> dict | None:
    narration = _normalized(scene.get("narration") or "")
    candidates = []
    for control in fact.get("controls") or []:
        if not control.get("bbox_normalized"):
            continue
        for term in _control_terms(control.get("label") or ""):
            normalized = _normalized(term)
            if len(normalized) >= 2 and normalized in narration:
                candidates.append((len(normalized), control, term))
    if not candidates:
        return None
    _, control, term = max(candidates, key=lambda item: item[0])
    action_type = "tap" if re.search(r"轻点|点击|点按|按住|轻触|选择|选取", scene.get("narration") or "") else "highlight"
    return {
        "type": action_type,
        "asset_id": fact["asset_id"],
        "target_label": control["label"],
        "narration_anchor": term,
    }


def _action_time(scene: dict, visual: dict, action: dict, order: int) -> tuple[float, float]:
    duration = float(scene["duration"])
    segment_duration = visual["end"] - visual["start"]
    anchor = action.get("narration_anchor") or ""
    narration = scene.get("narration") or ""
    position = narration.find(anchor) if anchor else -1
    if position >= 0:
        spoken_duration = max(0.1, duration - (0.6 if scene.get("audio_path") else 0.0))
        desired = position / max(1, len(narration)) * spoken_duration
    else:
        desired = visual["start"] + min(0.8 + order * 1.6, max(0.0, segment_duration - 1.0))
    earliest = visual["start"] + min(0.25, segment_duration * 0.1)
    latest = max(earliest, visual["end"] - min(1.2, segment_duration * 0.6))
    start = min(max(desired, earliest), latest)
    end = min(visual["end"], start + min(2.8, max(1.2, segment_duration * 0.55)))
    return round(start, 3), round(max(start, end), 3)


def _build_visual_timeline(scenes: list[dict], facts: list[dict]) -> dict[str, Any]:
    """把 Planner 素材与动作引用编译成以真实旁白时长为基准的渲染时间轴。"""
    fact_by_asset = {fact["asset_id"]: fact for fact in facts}
    warnings: list[str] = []
    action_count = 0
    segment_count = 0
    for scene in scenes:
        asset_ids = list(dict.fromkeys(scene.get("asset_ids") or [])) if scene.get("template") != "title" else []
        duration = float(scene.get("duration") or 4.0)
        visuals = []
        for index, asset_id in enumerate(asset_ids):
            fact = fact_by_asset[asset_id]
            start = duration * index / len(asset_ids)
            end = duration * (index + 1) / len(asset_ids)
            visual = {
                "asset_id": asset_id,
                "evidence_id": fact["evidence_id"],
                "name": fact.get("name") or asset_id,
                "image": fact.get("path"),
                "start": round(start, 3),
                "end": round(end, 3),
                "actions": [],
            }
            requested = [
                action for action in scene.get("actions") or []
                if action.get("asset_id") == asset_id
            ]
            for order, action in enumerate(requested):
                control = _find_control(fact, action["target_label"])
                if not control or not control.get("bbox_normalized"):
                    warnings.append(
                        f"{scene.get('title')}：{asset_id} 的动作目标无法匹配已定位控件：{action['target_label']}"
                    )
                    continue
                action_start, action_end = _action_time(scene, visual, action, order)
                if action_end <= action_start:
                    continue
                visual["actions"].append(
                    {
                        "type": action["type"],
                        "target_label": control["label"],
                        "bbox_normalized": control["bbox_normalized"],
                        "start": action_start,
                        "end": action_end,
                    }
                )
            if (
                not visual["actions"]
                and not scene.get("actions_locked")
                and end - start >= 0.8
            ):
                inferred = _infer_action(scene, fact)
                if inferred:
                    action_start, action_end = _action_time(scene, visual, inferred, 0)
                    visual["actions"].append(
                        {
                            "type": inferred["type"],
                            "target_label": inferred["target_label"],
                            "bbox_normalized": next(
                                control["bbox_normalized"] for control in fact.get("controls") or []
                                if control["label"] == inferred["target_label"]
                            ),
                            "start": action_start,
                            "end": action_end,
                        }
                    )
            action_count += len(visual["actions"])
            visuals.append(visual)
        scene["visuals"] = visuals
        segment_count += len(visuals)
    return {
        "asset_coverage": len({visual["asset_id"] for scene in scenes for visual in scene["visuals"]}),
        "visual_segment_count": segment_count,
        "action_count": action_count,
        "action_warnings": warnings,
    }


def _scale_to_target(scenes: list[dict], target: int, has_tts: bool) -> None:
    """无真实旁白时按时长目标缩放；有旁白时以音频时长为准。"""
    if not target or has_tts:
        return
    current = sum(float(scene["duration"]) for scene in scenes)
    if current <= 0:
        return
    ratio = target / current
    for scene in scenes:
        scene["duration"] = max(2.0, round(float(scene["duration"]) * ratio, 3))
