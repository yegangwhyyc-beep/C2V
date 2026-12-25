"""P0：图片素材的多模态感知与结构化事实库。"""

import asyncio
import base64
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from . import config, prompts


class PerceptionError(Exception):
    pass


Progress = Callable[[str, str], None]


def image_assets(job: dict) -> list[dict]:
    assets = []
    images = [
        item for item in job.get("screenshots") or []
        if (item.get("kind") or "").lower() not in prompts.VIDEO_KINDS
    ]
    for index, item in enumerate(images, start=1):
        asset_id = f"img_{index:02d}"
        assets.append(
            {
                "asset_id": asset_id,
                "evidence_id": f"fact_{asset_id}",
                "name": item.get("name") or asset_id,
                "kind": (item.get("kind") or "png").lower(),
                "path": item.get("path"),
                "user_note": (item.get("note") or "").strip(),
                "upload_index": index,
            }
        )
    return assets


def _image_data_url(asset: dict) -> str:
    path = Path(asset.get("path") or "")
    if not path.is_file():
        raise PerceptionError(f"素材文件不存在：{asset['name']}")
    kind = "jpeg" if asset["kind"] in {"jpg", "jpeg"} else asset["kind"]
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{kind};base64,{encoded}"


def _json_object(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise PerceptionError("视觉模型响应不是 JSON 对象")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise PerceptionError("视觉模型响应不是 JSON 对象")
    return value


def _strings(value: Any, limit: int = 80) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:500] for item in value[:limit] if str(item).strip()]


def _controls(value: Any) -> list[dict]:
    controls = []
    if not isinstance(value, list):
        return controls
    for item in value[:50]:
        if not isinstance(item, dict) or not str(item.get("label") or "").strip():
            continue
        bbox = item.get("bbox_normalized")
        valid_bbox = None
        if isinstance(bbox, list) and len(bbox) == 4:
            try:
                numbers = [float(v) for v in bbox]
                if all(0 <= v <= 1 for v in numbers) and numbers[0] < numbers[2] and numbers[1] < numbers[3]:
                    valid_bbox = numbers
            except (TypeError, ValueError):
                pass
        controls.append(
            {
                "label": str(item["label"]).strip()[:100],
                "bbox_normalized": valid_bbox,
                "state": str(item.get("state") or "")[:200],
            }
        )
    return controls


def _fallback_fact(asset: dict, error: str = "") -> dict:
    note = asset.get("user_note") or ""
    return {
        **asset,
        "visible_text": [],
        "ui_state": "未完成视觉核验",
        "summary": note or "图片内容尚未确认",
        "controls": [],
        "supported_actions": [],
        "unsupported_or_unknown": ["图片内容未完成视觉核验，不能据此扩写操作"],
        "confidence": 0.0,
        "perception_status": "note_only",
        "perception_error": error[:500],
        "model": config.SELF_LLM_MODEL,
    }


def _validated_fact(asset: dict, raw: dict) -> dict:
    try:
        confidence = max(0.0, min(1.0, float(raw.get("confidence") or 0)))
    except (TypeError, ValueError):
        confidence = 0.0
    return {
        **asset,
        "visible_text": _strings(raw.get("visible_text")),
        "ui_state": str(raw.get("ui_state") or "")[:1000],
        "summary": str(raw.get("summary") or "")[:1500],
        "controls": _controls(raw.get("controls")),
        "supported_actions": _strings(raw.get("supported_actions"), 30),
        "unsupported_or_unknown": _strings(raw.get("unsupported_or_unknown"), 30),
        "confidence": confidence,
        "perception_status": "vision_verified",
        "perception_error": "",
        "model": config.SELF_LLM_MODEL,
    }


async def _perceive_one(client: httpx.AsyncClient, asset: dict, index: int, total: int) -> dict:
    data_url = await asyncio.to_thread(_image_data_url, asset)
    system = (
        "你是产品界面素材审核器，不是视频编剧。只根据当前图片和用户备注提取可证实事实，输出单个 JSON 对象。"
        "字段必须为：visible_text（图片中实际可见文字数组）、ui_state（当前界面状态）、summary（客观摘要）、"
        "controls（数组，每项含 label、bbox_normalized、state）、supported_actions（图片或备注直接支持的操作）、"
        "unsupported_or_unknown（无法确认或容易误猜的内容）、confidence（0到1）。"
        "bbox_normalized 是控件在整张图片中的 [x1,y1,x2,y2]，数值归一化到0到1；不确定位置时传 null。"
        "不要补写图片中不存在的按钮、前后步骤、系统能力或操作结果。用户备注可提供语义，但不能用来虚构画面细节。"
    )
    user_text = (
        f"素材 {asset['asset_id']}（第 {index}/{total} 张），证据 ID：{asset['evidence_id']}。\n"
        f"文件名：{asset['name']}\n用户备注：{asset['user_note'] or '无'}\n"
        "请审核这张图片本身，并输出事实 JSON。"
    )
    response = await client.post(
        f"{config.SELF_LLM_BASE_URL}/chat/completions",
        headers={"Authorization": f"Bearer {config.SELF_LLM_API_KEY}"},
        json={
            "model": config.SELF_LLM_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
            "temperature": 0.1,
        },
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise PerceptionError(f"视觉模型返回非 JSON 响应（HTTP {response.status_code}）") from exc
    if response.status_code >= 300:
        error = payload.get("error") or {}
        raise PerceptionError(
            f"视觉感知失败（{error.get('code') or response.status_code}）：{error.get('message') or '请求失败'}"
        )
    content = payload["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(item.get("text") or "" for item in content if isinstance(item, dict))
    return _validated_fact(asset, _json_object(content))


def _sequential_transitions(facts: list[dict]) -> list[dict]:
    """保留上传顺序提供的保守步骤链；备注齐全时才允许因果表述。"""
    transitions = []
    for before, after in zip(facts, facts[1:]):
        before_note = before.get("user_note") or ""
        after_note = after.get("user_note") or ""
        explicit = bool(before_note and after_note)
        target_label = ""
        if re.search(r"点击|轻点|点按|选择|切换|然后点", before_note):
            for control in before.get("controls") or []:
                label = control.get("label") or ""
                if label and label in before_note:
                    target_label = label
                    break
        changes = []
        if after.get("ui_state") and after.get("ui_state") != before.get("ui_state"):
            changes.append(after["ui_state"])
        transitions.append(
            {
                "transition_id": f"transition_{before['upload_index']:02d}_{after['upload_index']:02d}",
                "before_asset_id": before["asset_id"],
                "after_asset_id": after["asset_id"],
                "target_label": target_label,
                "action": before_note[:300],
                "observed_state_changes": changes,
                "evidence_ids": [before["evidence_id"], after["evidence_id"]],
                "relation_source": "user_note" if explicit else "upload_order",
                "confidence": 0.8 if explicit else 0.35,
                "unknowns": [] if explicit else ["仅有上传顺序，不能单独证明点击因果"],
            }
        )
    return transitions


def _validated_transitions(value: Any, facts: list[dict]) -> list[dict]:
    if not isinstance(value, list):
        return []
    by_asset = {fact["asset_id"]: fact for fact in facts}
    transitions = []
    seen = set()
    for item in value[: max(0, len(facts) - 1)]:
        if not isinstance(item, dict):
            continue
        before = by_asset.get(str(item.get("before_asset_id") or ""))
        after = by_asset.get(str(item.get("after_asset_id") or ""))
        if not before or not after or before["upload_index"] >= after["upload_index"]:
            continue
        pair = (before["asset_id"], after["asset_id"])
        if pair in seen:
            continue
        seen.add(pair)
        source = str(item.get("relation_source") or "visual_comparison").strip()
        if source not in {"user_note", "visual_comparison", "upload_order"}:
            source = "visual_comparison"
        if source == "user_note" and not (before.get("user_note") or after.get("user_note")):
            source = "visual_comparison"
        try:
            confidence = max(0.0, min(1.0, float(item.get("confidence") or 0.0)))
        except (TypeError, ValueError):
            confidence = 0.0
        if source == "upload_order":
            confidence = min(confidence, 0.49)
        target_label = str(item.get("target_label") or "").strip()[:100]
        existing_labels = {control.get("label") for control in before.get("controls") or []}
        if target_label and target_label not in existing_labels:
            supplemental = _controls(
                [{
                    "label": target_label,
                    "bbox_normalized": item.get("target_bbox_normalized"),
                    "state": "跨图联合理解补充定位的操作前控件",
                }]
            )
            if supplemental and supplemental[0]["bbox_normalized"]:
                before.setdefault("controls", []).append(supplemental[0])
            else:
                target_label = ""
        transitions.append(
            {
                "transition_id": f"transition_{before['upload_index']:02d}_{after['upload_index']:02d}",
                "before_asset_id": before["asset_id"],
                "after_asset_id": after["asset_id"],
                "target_label": target_label,
                "action": str(item.get("action") or "").strip()[:300],
                "observed_state_changes": _strings(item.get("observed_state_changes"), 12),
                "evidence_ids": [before["evidence_id"], after["evidence_id"]],
                "relation_source": source,
                "confidence": confidence,
                "unknowns": _strings(item.get("unknowns"), 12),
            }
        )
    return sorted(
        transitions,
        key=lambda item: (
            by_asset[item["before_asset_id"]]["upload_index"],
            by_asset[item["after_asset_id"]]["upload_index"],
        ),
    )


async def _perceive_transitions(facts: list[dict]) -> list[dict]:
    content: list[dict] = [
        {
            "type": "text",
            "text": (
                "请按上传顺序联合理解这些界面截图和用户备注，建立操作前状态、动作、操作后状态的故事链。"
                "只输出 JSON 对象，字段为 transitions 数组。每项包含 before_asset_id、after_asset_id、"
                "target_label、target_bbox_normalized、action、observed_state_changes、relation_source、confidence、unknowns。"
                "target_label 优先逐字来自 before 图片 controls；若单图感知漏掉了备注或前后图明确指向的可见控件，"
                "可补充描述性 label，并必须给出它在 before 图片中的 target_bbox_normalized [x1,y1,x2,y2]，无法定位时两者留空。"
                "relation_source 只能是 user_note（备注明确说明因果）、visual_comparison（前后图可直接证实）、"
                "upload_order（仅顺序支持，不能断言点击因果）。"
                "后续图片已经展示结果时，不得再把该结果标为未知；但静态图不能证明不可见系统行为。"
                "不要编造图片和备注之外的步骤、控件或结果。素材事实："
                + facts_for_prompt(facts)
            ),
        }
    ]
    for fact in facts:
        content.append({"type": "image_url", "image_url": {"url": _image_data_url(fact)}})
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(240, connect=20), follow_redirects=True
    ) as client:
        response = await client.post(
            f"{config.SELF_LLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {config.SELF_LLM_API_KEY}"},
            json={
                "model": config.SELF_LLM_MODEL,
                "messages": [
                    {"role": "system", "content": "你是多图操作流程审核器，只建立有证据的跨图状态转移。"},
                    {"role": "user", "content": content},
                ],
                "temperature": 0.1,
            },
        )
    payload = response.json()
    if response.status_code >= 300:
        error = (payload.get("error") or {}).get("message") or response.status_code
        raise PerceptionError(f"跨图故事理解失败：{error}")
    raw = payload["choices"][0]["message"]["content"]
    if isinstance(raw, list):
        raw = "".join(item.get("text") or "" for item in raw if isinstance(item, dict))
    return _validated_transitions(_json_object(str(raw)).get("transitions"), facts)


async def repair_transition_targets(
    facts: list[dict], transitions: list[dict], progress: Progress
) -> int:
    """对备注明确、但单图感知漏定位的操作目标再做一次联合核验。"""
    action_pattern = re.compile(r"点击|轻点|点按|按住|选择|选取|切换")
    missing = [
        item for item in transitions
        if not item.get("target_label")
        and action_pattern.search(
            f"{item.get('action') or ''} {next((fact.get('user_note') or '' for fact in facts if fact['asset_id'] == item['after_asset_id']), '')}"
        )
    ]
    if not missing or not config.SELF_LLM_MODEL or not config.SELF_LLM_API_KEY:
        return 0
    progress(
        f"正在补充定位 {len(missing)} 个跨图操作目标…",
        "Story Graph：仅补充画面可见且有备注或前后状态支持的控件，不虚构点击位置",
    )
    try:
        perceived = await _perceive_transitions(facts)
    except Exception as exc:
        progress("跨图操作目标补充定位不可用", f"Story Graph：{exc}；保留原事实并禁止虚构动作")
        return 0
    by_pair = {
        (item["before_asset_id"], item["after_asset_id"]): item for item in perceived
    }
    repaired = 0
    for item in missing:
        candidate = by_pair.get((item["before_asset_id"], item["after_asset_id"]))
        if not candidate or not candidate.get("target_label"):
            continue
        item["target_label"] = candidate["target_label"]
        item["action"] = candidate.get("action") or item.get("action") or ""
        item["unknowns"] = [
            value for value in item.get("unknowns") or []
            if not re.search(r"controls.{0,20}未|无法.{0,12}定位|未.{0,12}定位", value)
        ]
        repaired += 1
    progress(
        f"跨图操作目标补充定位完成：{repaired}/{len(missing)}",
        "Story Graph：定位结果已写回事实库，可供确定性动作编译使用",
    )
    return repaired


async def perceive_materials(job: dict, work_dir: Path, progress: Progress) -> dict:
    """逐图核验事实，再以有序多图联合理解建立可审计的故事转移。"""
    assets = image_assets(job)
    if not assets:
        facts = []
    elif not config.SELF_LLM_MODEL or not config.SELF_LLM_API_KEY:
        progress("未配置视觉模型，素材仅保留用户备注事实", "Perception：未执行图片识别，不能扩写未核验画面")
        facts = [_fallback_fact(asset, "未配置视觉模型或 API Key") for asset in assets]
    else:
        semaphore = asyncio.Semaphore(3)

        async def limited(asset: dict, index: int) -> dict:
            async with semaphore:
                progress(
                    f"正在识别图片 {index}/{len(assets)}：{asset['name']}",
                    f"Perception：读取 {asset['asset_id']} 的界面文字、状态和控件",
                )
                try:
                    async with httpx.AsyncClient(
                        timeout=httpx.Timeout(150, connect=20), follow_redirects=True
                    ) as client:
                        fact = await _perceive_one(client, asset, index, len(assets))
                    progress(
                        f"{asset['asset_id']} 视觉核验完成，置信度 {fact['confidence']:.2f}",
                        f"Perception：{asset['evidence_id']} 已写入事实库",
                    )
                    return fact
                except Exception as exc:  # 单张失败不能伪装成视觉事实
                    progress(
                        f"{asset['asset_id']} 视觉核验失败，仅保留用户备注",
                        f"Perception：{asset['evidence_id']} 标记为 note_only；{exc}",
                    )
                    return _fallback_fact(asset, str(exc))

        facts = await asyncio.gather(*(limited(asset, index) for index, asset in enumerate(assets, start=1)))
    fallback = _sequential_transitions(facts) if len(facts) > 1 else []
    transitions = fallback
    story_status = "note_and_order_only"
    story_error = ""
    if len(facts) > 1 and config.SELF_LLM_MODEL and config.SELF_LLM_API_KEY:
        progress("正在联合理解多图步骤与点击结果…", "Story Graph：比对上传顺序、备注和前后界面状态")
        try:
            perceived = await _perceive_transitions(facts)
            by_pair = {(item["before_asset_id"], item["after_asset_id"]): item for item in fallback}
            by_pair.update({(item["before_asset_id"], item["after_asset_id"]): item for item in perceived})
            order = {fact["asset_id"]: fact["upload_index"] for fact in facts}
            transitions = sorted(
                by_pair.values(),
                key=lambda item: (order[item["before_asset_id"]], order[item["after_asset_id"]]),
            )
            story_status = "vision_verified"
        except Exception as exc:
            story_error = str(exc)[:800]
            progress(
                "跨图联合理解不可用，保留备注与顺序步骤链",
                f"Story Graph：{exc}；因果表述仍受 relation_source 约束",
            )
    await repair_transition_targets(facts, transitions, progress)
    document = {
        "schema_version": 2,
        "job_id": job["id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model": config.SELF_LLM_MODEL,
        "asset_count": len(facts),
        "vision_verified_count": sum(fact["perception_status"] == "vision_verified" for fact in facts),
        "story_perception_status": story_status,
        "story_perception_error": story_error,
        "transition_count": len(transitions),
        "transitions": transitions,
        "facts": facts,
    }
    work_dir.mkdir(parents=True, exist_ok=True)
    destination = work_dir / "material_facts.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(destination)
    return document


def facts_for_prompt(facts: list[dict]) -> str:
    """只向 Planner 提供事实字段，避免把本地路径和识别错误注入剧本。"""
    fields = (
        "asset_id", "evidence_id", "name", "user_note", "upload_index", "visible_text", "ui_state",
        "summary", "controls", "supported_actions", "unsupported_or_unknown",
        "confidence", "perception_status",
    )
    compact = [{key: fact.get(key) for key in fields} for fact in facts]
    return json.dumps(compact, ensure_ascii=False)
