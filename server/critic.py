"""P2：基于真实渲染关键帧的 VLM 视觉复检。"""

import asyncio
import base64
import json
from pathlib import Path
from typing import Any, Callable

import httpx

from . import config, perception, self_render


class CriticError(Exception):
    pass


Progress = Callable[[str, str], None]
_CATEGORIES = {
    "asset_mismatch",
    "action_misaligned",
    "fact_mismatch",
    "text_unreadable",
    "layout_overflow",
    "other",
}


def _json_object(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise CriticError("VLM Critic 响应不是 JSON 对象")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise CriticError("VLM Critic 响应不是 JSON 对象")
    return value


def _content_text(payload: dict) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise CriticError("VLM Critic 响应缺少文本内容") from exc
    if isinstance(content, list):
        return "".join(
            item.get("text") or "" for item in content if isinstance(item, dict)
        )
    return str(content or "")


def _issues(value: Any) -> list[dict]:
    issues = []
    if not isinstance(value, list):
        return issues
    for item in value[:8]:
        if not isinstance(item, dict):
            continue
        description = str(item.get("description") or "").strip()
        if not description:
            continue
        category = str(item.get("category") or "other").strip().lower()
        severity = str(item.get("severity") or "major").strip().lower()
        issues.append(
            {
                "category": category if category in _CATEGORIES else "other",
                "severity": "minor" if severity == "minor" else "major",
                "keyframe_id": str(item.get("keyframe_id") or "")[:80],
                "asset_id": str(item.get("asset_id") or "")[:40],
                "target_label": str(item.get("target_label") or "")[:100],
                "description": description[:800],
            }
        )
    return issues


def _repair(value: Any) -> dict:
    if not isinstance(value, dict):
        return {}
    repair: dict[str, Any] = {}
    for field, limit in (("title", 60), ("narration", 1200)):
        if field in value:
            repair[field] = str(value.get(field) or "").strip()[:limit]
    if "bullets" in value and isinstance(value.get("bullets"), list):
        repair["bullets"] = [
            str(item).strip()[:300] for item in value["bullets"][:3] if str(item).strip()
        ]
    if "asset_ids" in value and isinstance(value.get("asset_ids"), list):
        repair["asset_ids"] = list(
            dict.fromkeys(str(item).strip() for item in value["asset_ids"][:12] if str(item).strip())
        )
    if "actions" in value and isinstance(value.get("actions"), list):
        actions = []
        for item in value["actions"][:6]:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("type") or "").strip().lower()
            if kind == "click":
                kind = "tap"
            actions.append(
                {
                    "type": kind,
                    "asset_id": str(item.get("asset_id") or "").strip(),
                    "target_label": str(item.get("target_label") or "").strip()[:100],
                    "narration_anchor": str(item.get("narration_anchor") or "").strip()[:80],
                }
            )
        repair["actions"] = actions
    return repair


def _frame_samples(scene: dict) -> list[dict]:
    samples = []
    visuals = scene.get("visuals") or []
    if not visuals:
        duration = float(scene.get("duration") or 4.0)
        return [{"keyframe_id": "scene", "time_seconds": min(0.5, duration / 2), "phase": "scene"}]
    for visual_index, visual in enumerate(visuals, start=1):
        start = float(visual.get("start") or 0.0)
        end = float(visual.get("end") or scene.get("duration") or 4.0)
        samples.append(
            {
                "keyframe_id": f"v{visual_index:02d}-start",
                "time_seconds": start + min(0.30, max(0.0, end - start) * 0.2),
                "phase": "visual_start",
                "asset_id": visual.get("asset_id"),
                "target_label": "",
            }
        )
        for action_index, action in enumerate(visual.get("actions") or [], start=1):
            action_start = float(action.get("start") or start)
            action_end = float(action.get("end") or end)
            samples.append(
                {
                    "keyframe_id": f"v{visual_index:02d}-a{action_index:02d}",
                    "time_seconds": (action_start + action_end) / 2,
                    "phase": "action_midpoint",
                    "asset_id": visual.get("asset_id"),
                    "action_type": action.get("type"),
                    "target_label": action.get("target_label") or "",
                }
            )
    return samples


def _capture_scene(
    scene: dict, job: dict, scene_index: int, total: int, directory: Path
) -> list[dict]:
    directory.mkdir(parents=True, exist_ok=True)
    frames = []
    for sample in _frame_samples(scene):
        keyframe_id = f"s{scene_index:02d}-{sample['keyframe_id']}"
        path = directory / f"{keyframe_id}.jpg"
        image = self_render.render_frame(
            scene, job, scene_index, total, sample["time_seconds"]
        )
        image.save(path, format="JPEG", quality=88, optimize=True)
        frames.append({**sample, "keyframe_id": keyframe_id, "path": str(path)})
    return frames


def _scene_payload(scene: dict, scene_index: int, frames: list[dict]) -> dict:
    visuals = []
    for visual in scene.get("visuals") or []:
        visuals.append(
            {
                key: visual.get(key)
                for key in ("asset_id", "evidence_id", "start", "end", "actions")
            }
        )
    return {
        "scene_index": scene_index,
        "title": scene.get("title"),
        "narration": scene.get("narration"),
        "bullets": scene.get("bullets") or [],
        "template": scene.get("template"),
        "asset_ids": scene.get("asset_ids") or [],
        "evidence_ids": scene.get("evidence_ids") or [],
        "actions": scene.get("actions") or [],
        "visuals": visuals,
        "keyframes": [
            {key: frame.get(key) for key in (
                "keyframe_id", "time_seconds", "phase", "asset_id", "action_type", "target_label"
            )}
            for frame in frames
        ],
    }


def _degraded_review(scene: dict, scene_index: int, frames: list[dict], error: str) -> dict:
    return {
        "scene_index": scene_index,
        "title": scene.get("title"),
        "status": "degraded",
        "summary": "本镜未完成 VLM 视觉复检，不能标记为通过",
        "issues": [],
        "repair": {},
        "keyframes": frames,
        "error": error[:800],
    }


async def _review_one(
    client: httpx.AsyncClient,
    job: dict,
    scene: dict,
    scene_index: int,
    frames: list[dict],
    facts: list[dict],
) -> dict:
    selected_ids = set(scene.get("asset_ids") or [])
    selected_facts = [fact for fact in facts if fact.get("asset_id") in selected_ids]
    catalog = [
        {
            "asset_id": fact.get("asset_id"),
            "evidence_id": fact.get("evidence_id"),
            "name": fact.get("name"),
            "summary": fact.get("summary"),
            "control_labels": [control.get("label") for control in fact.get("controls") or []],
            "perception_status": fact.get("perception_status"),
        }
        for fact in facts
    ]
    system = (
        "你是视频成片的视觉质量审核器。审核的是真实渲染关键帧，不是原始素材。"
        "逐镜检查：画面素材与 asset_id、事实库和旁白是否对应；动作中点的点击指针或高亮是否准确落在 target_label 对应控件；"
        "标题、要点和字幕是否清晰可读，有无裁切、溢出、重叠或明显布局失衡；画面陈述是否有事实库支持。"
        "静态截图不能展示点击后的结果，不要因此报错；不要提出纯主观风格偏好。"
        "只输出 JSON 对象：summary（简短结论）、issues（数组）、repair（对象）。"
        "每个 issue 含 category（asset_mismatch/action_misaligned/fact_mismatch/text_unreadable/layout_overflow/other）、"
        "severity（major/minor）、keyframe_id、asset_id、target_label、description。只有实际可见且影响理解或操作的问题才是 major。"
        "存在可安全修正的 major 问题时，repair 只填写需要替换的字段：title、narration、bullets、asset_ids、actions；无安全修正则输出空对象。"
        "narration 若修改必须是完整、可直接朗读且与任务语言一致的旁白，只使用事实库可证实的信息；asset_ids 必须来自素材目录，且不能造成其他素材失去覆盖；"
        "actions 每项含 type（tap/highlight）、asset_id、target_label、narration_anchor，target_label 必须逐字来自对应 controls，"
        "narration_anchor 必须是新旁白中的连续原文。若修改 asset_ids，同时给出完整的新 actions。"
        "不要修改 template、时长或证据 ID，不要输出 Markdown 和额外解释。"
    )
    user = {
        "job": {"title": job.get("title"), "language": job.get("language") or "zh"},
        "scene": _scene_payload(scene, scene_index, frames),
        "selected_facts": json.loads(perception.facts_for_prompt(selected_facts)),
        "asset_catalog": catalog,
        "instruction": "图片按 scene.keyframes 的顺序提供。请审核并输出结构化 JSON。",
    }
    content: list[dict] = [{"type": "text", "text": json.dumps(user, ensure_ascii=False)}]
    for frame in frames:
        encoded = await asyncio.to_thread(
            lambda path=frame["path"]: base64.b64encode(Path(path).read_bytes()).decode("ascii")
        )
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}
        )
    response = await client.post(
        f"{config.SELF_LLM_BASE_URL}/chat/completions",
        headers={"Authorization": f"Bearer {config.SELF_LLM_API_KEY}"},
        json={
            "model": config.SELF_LLM_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "temperature": 0.1,
        },
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise CriticError(f"VLM Critic 返回非 JSON 响应（HTTP {response.status_code}）") from exc
    if response.status_code >= 300:
        error = payload.get("error") or {}
        raise CriticError(
            f"VLM Critic 调用失败（{error.get('code') or response.status_code}）："
            f"{error.get('message') or '请求失败'}"
        )
    raw = _json_object(_content_text(payload))
    issues = _issues(raw.get("issues"))
    return {
        "scene_index": scene_index,
        "title": scene.get("title"),
        "status": "revise" if any(issue["severity"] == "major" for issue in issues) else "passed",
        "summary": str(raw.get("summary") or "")[:1000],
        "issues": issues,
        "repair": _repair(raw.get("repair")),
        "keyframes": frames,
        "error": "",
    }


async def review_scenes(
    job: dict,
    scenes: list[dict],
    facts: list[dict],
    run_dir: Path,
    pass_number: int,
    progress: Progress,
    scene_indexes: list[int] | None = None,
) -> dict:
    """采集关键帧并并发复检；单镜失败明确标记 degraded。"""
    selected = set(scene_indexes or range(1, len(scenes) + 1))
    directory = run_dir / "critic" / f"pass-{pass_number}"
    captures = await asyncio.to_thread(
        lambda: {
            index: _capture_scene(scenes[index - 1], job, index, len(scenes), directory)
            for index in sorted(selected)
        }
    )
    semaphore = asyncio.Semaphore(3)

    async def limited(index: int) -> dict:
        scene = scenes[index - 1]
        frames = captures[index]
        if not config.SELF_LLM_MODEL or not config.SELF_LLM_API_KEY:
            return _degraded_review(scene, index, frames, "未配置视觉模型或 API Key")
        async with semaphore:
            progress(
                f"正在视觉复检分镜 {index}/{len(scenes)}（第 {pass_number} 轮）…",
                f"Critic：检查第 {index} 镜的 {len(frames)} 个真实渲染关键帧",
            )
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(180, connect=20), follow_redirects=True
                ) as client:
                    return await _review_one(client, job, scene, index, frames, facts)
            except Exception as exc:
                return _degraded_review(scene, index, frames, str(exc))

    reviews = await asyncio.gather(*(limited(index) for index in sorted(selected)))
    return {"pass": pass_number, "reviews": list(reviews)}
