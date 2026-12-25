"""自研 C2V 的确定性画面渲染与 FFmpeg 合成。"""

import json
import math
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import prompts


class RenderError(Exception):
    pass


def _run(command: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, timeout=timeout)
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[-2000:]
        raise RenderError(f"命令执行失败：{command[0]}：{detail}")
    return result


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RenderError("自研引擎需要 FFmpeg，请先安装并确保 ffmpeg 在 PATH 中")
    return path


def _ffprobe() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise RenderError("自研引擎需要 ffprobe，请先安装并确保 ffprobe 在 PATH 中")
    return path


def video_size(job: dict) -> tuple[int, int]:
    aspect = prompts.resolve_aspect(job.get("domain"), job.get("aspect"))
    resolution = prompts.resolve_resolution(job.get("resolution"))
    raw = prompts.RESOLUTION_SIZES[(aspect, resolution)]
    width, height = raw.replace("×", "x").split("x")
    return int(width), int(height)


def probe_duration(path: Path) -> float:
    result = _run(
        [
            _ffprobe(), "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        timeout=30,
    )
    try:
        return float(result.stdout.decode().strip())
    except ValueError:
        return 0.0


@lru_cache(maxsize=4)
def _font_path(bold: bool = False) -> str | None:
    candidates = (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
        if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    )
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    fc_match = shutil.which("fc-match")
    if fc_match:
        family = "PingFang SC" if os.uname().sysname == "Darwin" else "Noto Sans CJK SC"
        try:
            result = subprocess.run(
                [fc_match, "-f", "%{file}", family], capture_output=True, timeout=10
            )
            path = result.stdout.decode().strip()
            if path and Path(path).is_file():
                return path
        except Exception:
            pass
    fallback = "/System/Library/Fonts/Supplemental/Arial.ttf"
    return fallback if Path(fallback).is_file() else None


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = _font_path(bold)
    if path:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


_NO_LINE_START = "，。！？；：、）》】」』”’％‰…·,.!?;:%)]}>"
_NO_LINE_END = "（《【「『“‘([{<"


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """按实际字宽换行，并处理中文行首、行尾标点禁则。"""
    lines: list[str] = []
    for paragraph in (text or "").splitlines() or [""]:
        current = ""
        tokens = re.findall(r"[A-Za-z0-9]+(?:['’\-_./+:][A-Za-z0-9]+)*|\s+|.", paragraph)
        for token in tokens:
            if not current and token.isspace():
                continue
            if not token.isspace() and draw.textlength(token, font=font) > width:
                if current:
                    lines.append(current.rstrip())
                    current = ""
                fragment = ""
                for char in token:
                    candidate = fragment + char
                    if fragment and draw.textlength(candidate, font=font) > width:
                        lines.append(fragment)
                        fragment = char
                    else:
                        fragment = candidate
                current = fragment
                continue
            candidate = current + token
            if current and draw.textlength(candidate, font=font) > width:
                lines.append(current.rstrip())
                current = token.lstrip()
            else:
                current = candidate
        lines.append(current.rstrip())

    for index in range(1, len(lines)):
        previous = lines[index - 1]
        current = lines[index].lstrip()
        # 闭合标点允许悬挂在上一行末尾，避免出现在新行开头。
        while current and current[0] in _NO_LINE_START and previous:
            previous += current[0]
            current = current[1:].lstrip()
        # 开头括号不能孤立在上一行末尾。
        while len(previous) > 1 and previous[-1] in _NO_LINE_END:
            current = previous[-1] + current
            previous = previous[:-1].rstrip()
        lines[index - 1] = previous
        lines[index] = current

    for index in range(1, len(lines)):
        orphan = lines[index].strip()
        previous = lines[index - 1]
        if (
            len(orphan) == 1 and "\u4e00" <= orphan <= "\u9fff"
            and previous and "\u4e00" <= previous[-1] <= "\u9fff" and len(previous) > 1
        ):
            lines[index] = previous[-1] + lines[index]
            lines[index - 1] = previous[:-1]
    return lines or [""]


def _theme(job: dict) -> dict[str, str]:
    style = prompts.resolve_style(job.get("style"))
    if style == "professional":
        return {
            "bg": "#F3F6FA", "bg_top": "#F9FBFE", "bg_bottom": "#E9F0F8",
            "ink": "#14243A", "muted": "#5C6B80", "accent": "#175CD3",
            "accent_2": "#728FF4", "soft": "#E4EDFB", "panel": "#FFFFFF",
            "line": "#D6E1EF", "grid": "#AEBFD6",
        }
    if style == "lively":
        return {
            "bg": "#FFF8F2", "bg_top": "#FFFCF8", "bg_bottom": "#F9EEE6",
            "ink": "#34221A", "muted": "#806E64", "accent": "#E65D2F",
            "accent_2": "#F2A65A", "soft": "#FFE7D8", "panel": "#FFFFFF",
            "line": "#EFDCCF", "grid": "#D8BCAA",
        }
    return {
        "bg": "#F4F7FB", "bg_top": "#FAFCFF", "bg_bottom": "#EAF0F9",
        "ink": "#15263B", "muted": "#607086", "accent": "#2764E7",
        "accent_2": "#76A5F5", "soft": "#E5EDFF", "panel": "#FFFFFF",
        "line": "#D9E3F1", "grid": "#B7C7DD",
    }


def _seconds(value: Any, default: float, label: str) -> float:
    try:
        seconds = float(default if value is None else value)
    except (TypeError, ValueError) as exc:
        raise RenderError(f"{label} 不是有效秒数：{value}") from exc
    if not math.isfinite(seconds):
        raise RenderError(f"{label} 不是有效秒数：{value}")
    return seconds


def _scene_visuals(scene: dict) -> list[dict]:
    visuals = scene.get("visuals")
    if visuals is None:
        return []
    if not isinstance(visuals, list):
        raise RenderError("分镜 visuals 必须是数组")
    for index, visual in enumerate(visuals, start=1):
        if not isinstance(visual, dict):
            raise RenderError(f"分镜 visual {index} 必须是对象")
        image_value = visual.get("image")
        image_path = Path(str(image_value)) if image_value else None
        if image_path is None or not image_path.is_file():
            label = visual.get("name") or visual.get("asset_id") or f"visual {index}"
            raise RenderError(f"视觉素材缺失：{label}（{image_value or '未提供 image'}）")
    return visuals


def _active_visual(
    visuals: list[dict], scene: dict, time_seconds: float
) -> tuple[int | None, dict | None]:
    scene_duration = _seconds(scene.get("duration"), 4.0, "scene.duration")
    for index, visual in enumerate(visuals):
        start = _seconds(visual.get("start"), 0.0, f"visual {index + 1}.start")
        end = _seconds(visual.get("end"), scene_duration, f"visual {index + 1}.end")
        if end <= start:
            raise RenderError(f"visual {index + 1} 的 end 必须大于 start")
        if start <= time_seconds < end:
            return index, visual
    return None, None


def _unit(width: int, height: int) -> float:
    reference = min(width / 720, height / 1280) if height > width else min(width / 1280, height / 720)
    return max(0.65, reference)


def _rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    return ImageColor.getrgb(color) + (max(0, min(255, int(alpha))),)


def _smooth(value: float) -> float:
    value = max(0.0, min(1.0, value))
    return value * value * (3 - 2 * value)


def _entrance(time_seconds: float, start: float, duration: float = 0.46) -> float:
    return _smooth((time_seconds - start) / max(0.01, duration))


def _layout(scene: dict, job: dict) -> dict[str, Any]:
    width, height = video_size(job)
    portrait = height > width
    unit = _unit(width, height)
    margin = int(width * (0.066 if portrait else 0.06))
    template = scene.get("template") or "bullets"
    visuals = scene.get("visuals") or []
    bullets = [str(item).strip() for item in scene.get("bullets") or [] if str(item).strip()]
    has_subtitle = bool(str(scene.get("subtitle") or "").strip())
    visual_box = None
    body_box = None

    if template == "title" and not visuals:
        title_box = (margin, int(height * 0.22), width - margin, int(height * 0.47))
        if has_subtitle or bullets:
            body_box = (margin, int(height * 0.53), width - margin, int(height * 0.71))
    elif visuals:
        title_box = (margin, int(height * 0.09), width - margin, int(height * 0.205))
        if portrait:
            visual_bottom = 0.68 if bullets else 0.80
            visual_box = (margin, int(height * 0.22), width - margin, int(height * visual_bottom))
            if bullets:
                body_box = (margin, int(height * 0.70), width - margin, int(height * 0.805))
        else:
            visual_box = (int(width * 0.40), int(height * 0.26), width - margin, int(height * 0.77))
            if bullets:
                body_box = (margin, int(height * 0.29), int(width * 0.355), int(height * 0.755))
    else:
        title_top, title_bottom = (0.12, 0.25) if template != "summary" else (0.115, 0.255)
        title_box = (margin, int(height * title_top), width - margin, int(height * title_bottom))
        if bullets or has_subtitle:
            body_box = (margin, int(height * 0.30), width - margin, int(height * 0.765))

    return {
        "width": width, "height": height, "portrait": portrait, "unit": unit,
        "margin": margin, "template": template, "title_box": title_box,
        "visual_box": visual_box, "body_box": body_box, "bullets": bullets,
    }


def _background(job: dict, index: int) -> Image.Image:
    width, height = video_size(job)
    theme = _theme(job)
    unit = _unit(width, height)
    top = ImageColor.getrgb(theme["bg_top"])
    bottom = ImageColor.getrgb(theme["bg_bottom"])
    image = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(round(a + (b - a) * ratio) for a, b in zip(top, bottom))
        draw.line((0, y, width, y), fill=color)

    # 柔光、网格和矢量装饰均由分辨率及分镜序号确定，不使用随机数。
    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    shift = (index * 37) % max(1, int(90 * unit))
    glow_draw.ellipse(
        (width - int(330 * unit) + shift, -int(170 * unit),
         width + int(170 * unit) + shift, int(330 * unit)),
        fill=_rgba(theme["accent_2"], 45),
    )
    glow_draw.ellipse(
        (-int(180 * unit), int(height * 0.68), int(240 * unit), int(height * 0.68 + 420 * unit)),
        fill=_rgba(theme["accent"], 22),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=max(12, int(58 * unit))))
    image = Image.alpha_composite(image.convert("RGBA"), glow)

    decoration = Image.new("RGBA", image.size, (0, 0, 0, 0))
    deco = ImageDraw.Draw(decoration)
    grid_top = int(height * (0.20 if height > width else 0.17))
    grid_bottom = int(height * 0.82)
    spacing = max(30, int(48 * unit))
    for x in range(0, width + 1, spacing):
        deco.line((x, grid_top, x, grid_bottom), fill=_rgba(theme["grid"], 15), width=1)
    for y in range(grid_top, grid_bottom + 1, spacing):
        deco.line((0, y, width, y), fill=_rgba(theme["grid"], 15), width=1)
    ring_width = max(1, int(2 * unit))
    deco.arc(
        (width - int(190 * unit), int(42 * unit), width + int(70 * unit), int(302 * unit)),
        start=82, end=272, fill=_rgba(theme["accent"], 70), width=ring_width,
    )
    for dot in range(3):
        cx = width - int((58 + dot * 22) * unit)
        cy = int(height * 0.885)
        radius = max(2, int(3 * unit))
        deco.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=_rgba(theme["accent"], 85))
    return Image.alpha_composite(image, decoration).convert("RGB")


def _build_static_base(
    scene: dict, job: dict, index: int, total: int, visual_index: int
) -> tuple[Image.Image, tuple[int, int, int, int] | None]:
    """缓存不随时间变化的背景、容器和单个素材；文字动效与字幕另行绘制。"""
    layout = _layout(scene, job)
    width, height = layout["width"], layout["height"]
    unit, margin = layout["unit"], layout["margin"]
    theme = _theme(job)
    image = _background(job, index)
    draw = ImageDraw.Draw(image)
    small_size = max(14, int(15 * unit))

    draw.rounded_rectangle(
        (margin, int(28 * unit), margin + int(218 * unit), int(68 * unit)),
        radius=max(8, int(20 * unit)), fill=theme["soft"],
    )
    draw.ellipse(
        (margin + int(13 * unit), int(44 * unit), margin + int(21 * unit), int(52 * unit)),
        fill=theme["accent"],
    )
    draw.text(
        (margin + int(31 * unit), int(39 * unit)), "C2V · LOCAL AGENT",
        font=_font(small_size, True), fill=theme["accent"],
    )
    footer = f"{index:02d} / {total:02d}"
    draw.text(
        (width - margin - int(82 * unit), int(height * 0.962)), footer,
        font=_font(small_size, True), fill=theme["muted"],
    )

    template = layout["template"]
    if template == "title" and not scene.get("visuals"):
        draw.text(
            (width - margin - int(190 * unit), int(height * 0.16)), f"{index:02d}",
            font=_font(max(90, int(180 * unit)), True), fill=theme["soft"],
        )
        draw.line(
            (margin, int(height * 0.195), margin + int(94 * unit), int(height * 0.195)),
            fill=theme["accent"], width=max(2, int(5 * unit)),
        )

    visual_box = layout["visual_box"]
    placement = None
    if visual_box is not None:
        radius = max(12, int(22 * unit))
        draw.rounded_rectangle(
            visual_box, radius=radius, fill=theme["panel"],
            outline=theme["line"], width=max(1, int(unit)),
        )
        # 左上角短色条替代厚重的浏览器式卡片头，扩大有效截图面积。
        draw.rounded_rectangle(
            (visual_box[0] + int(18 * unit), visual_box[1] + int(13 * unit),
             visual_box[0] + int(64 * unit), visual_box[1] + int(17 * unit)),
            radius=max(1, int(2 * unit)), fill=theme["accent"],
        )
        visual = (scene.get("visuals") or [])[visual_index] if visual_index >= 0 else None
        if visual is not None:
            padding = max(12, int(22 * unit))
            inner = (
                visual_box[0] + padding, visual_box[1] + padding,
                visual_box[2] - padding, visual_box[3] - padding,
            )
            image_path = Path(str(visual["image"]))
            try:
                with Image.open(image_path) as opened:
                    source = ImageOps.exif_transpose(opened).convert("RGB")
                    source = ImageOps.contain(
                        source, (max(1, inner[2] - inner[0]), max(1, inner[3] - inner[1])),
                        method=Image.Resampling.LANCZOS,
                    )
                    px = inner[0] + (inner[2] - inner[0] - source.width) // 2
                    py = inner[1] + (inner[3] - inner[1] - source.height) // 2
                    image.paste(source, (px, py))
                    placement = (px, py, px + source.width, py + source.height)
            except Exception as exc:
                label = visual.get("name") or visual.get("asset_id") or image_path.name
                raise RenderError(f"视觉素材无法读取：{label}（{image_path}）：{exc}") from exc

    body_box = layout["body_box"]
    if body_box is not None and template != "title":
        draw.rounded_rectangle(
            body_box, radius=max(12, int(20 * unit)), fill=theme["panel"],
            outline=theme["line"], width=max(1, int(unit)),
        )
        draw.rounded_rectangle(
            (body_box[0], body_box[1] + int(22 * unit),
             body_box[0] + max(3, int(5 * unit)), body_box[3] - int(22 * unit)),
            radius=max(1, int(2 * unit)), fill=theme["accent"],
        )
    return image, placement


@lru_cache(maxsize=24)
def _cached_static_base(
    scene_json: str,
    job_json: str,
    index: int,
    total: int,
    visual_index: int,
    _image_signature: str,
) -> tuple[Image.Image, tuple[int, int, int, int] | None]:
    return _build_static_base(
        json.loads(scene_json), json.loads(job_json), index, total, visual_index
    )


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    box: tuple[int, int, int, int],
    start_size: int,
    bold: bool,
    unit: float,
    min_size: int = 16,
) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    width = max(1, box[2] - box[0])
    available = max(1, box[3] - box[1])
    font = _font(max(min_size, start_size), bold)
    lines = [text]
    line_height = font.size
    for size in range(max(min_size, start_size), min_size - 1, -1):
        font = _font(size, bold)
        lines = _wrap(draw, text, font, width)
        line_height = font.size + max(4, int(size * 0.27))
        if len(lines) * line_height <= available:
            break
    return font, lines, line_height


def _draw_bullet_group(
    draw: ImageDraw.ImageDraw,
    layout: dict[str, Any],
    theme: dict[str, str],
    time_seconds: float,
    box: tuple[int, int, int, int] | None = None,
) -> None:
    bullets = layout["bullets"]
    box = box or layout["body_box"]
    if not bullets or box is None:
        return
    unit = layout["unit"]
    template = layout["template"]
    compact = layout["visual_box"] is not None and layout["portrait"]
    base_size = max(18, int((22 if compact else 26) * unit))
    minimum = max(10, int(11 * unit))
    padding = max(14, int((17 if compact else 25) * unit))
    badge_width = max(30, int((36 if compact else 43) * unit))
    text_width = max(1, box[2] - box[0] - 2 * padding - badge_width)
    available = max(1, box[3] - box[1] - 2 * padding)

    entries = []
    total_height = 0
    line_height = 0
    gap = 0
    font = _font(base_size)
    for size in range(base_size, minimum - 1, -1):
        font = _font(size)
        line_height = font.size + max(4, int(size * 0.28))
        gap = max(7, int(size * (0.42 if compact else 0.58)))
        entries = [(bullet, _wrap(draw, bullet, font, text_width)) for bullet in bullets]
        total_height = sum(len(lines) * line_height for _, lines in entries) + gap * (len(entries) - 1)
        if total_height <= available:
            break

    y = box[1] + padding + max(0, (available - total_height) // 2)
    text_x = box[0] + padding + badge_width
    badge_font = _font(max(12, int(font.size * 0.72)), True)
    for bullet_index, (_, lines) in enumerate(entries):
        progress = _entrance(time_seconds, 0.20 + bullet_index * 0.10, 0.42)
        alpha = int(255 * progress)
        offset = int((1 - progress) * 12 * unit)
        item_y = y + offset
        badge_size = max(25, int((29 if compact else 34) * unit))
        badge_box = (
            box[0] + padding, item_y + max(0, (line_height - badge_size) // 2),
            box[0] + padding + badge_size, item_y + max(0, (line_height - badge_size) // 2) + badge_size,
        )
        if template in {"steps", "summary"}:
            draw.rounded_rectangle(
                badge_box, radius=max(7, badge_size // 3),
                fill=_rgba(theme["soft"], alpha), outline=_rgba(theme["accent"], alpha),
                width=max(1, int(unit)),
            )
            label = f"{bullet_index + 1:02d}"
            label_box = draw.textbbox((0, 0), label, font=badge_font)
            label_width = label_box[2] - label_box[0]
            draw.text(
                ((badge_box[0] + badge_box[2] - label_width) / 2,
                 item_y + max(0, (line_height - badge_size) // 2) + badge_size * 0.18),
                label, font=badge_font, fill=_rgba(theme["accent"], alpha),
            )
        else:
            radius = max(3, int(5 * unit))
            cx = box[0] + padding + int(12 * unit)
            cy = item_y + line_height // 2
            draw.ellipse(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                fill=_rgba(theme["accent"], alpha),
            )
        line_y = item_y
        for line in lines:
            draw.text((text_x, line_y), line, font=font, fill=_rgba(theme["ink"], alpha))
            line_y += line_height
        y += len(lines) * line_height + gap


def _draw_content(
    image: Image.Image,
    scene: dict,
    job: dict,
    index: int,
    time_seconds: float,
) -> Image.Image:
    layout = _layout(scene, job)
    theme = _theme(job)
    unit = layout["unit"]
    template = layout["template"]
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    title = str(scene.get("title") or f"第 {index} 节")
    title_box = layout["title_box"]
    start_size = 60 if template == "title" and not scene.get("visuals") else (48 if template == "summary" else 40)
    title_font, title_lines, title_line_height = _fit_text(
        draw, title, title_box, max(26, int(start_size * unit)), True, unit,
        min_size=max(20, int(25 * unit)),
    )
    title_progress = _entrance(time_seconds, 0.0, 0.48)
    title_alpha = int(255 * title_progress)
    title_offset = int((1 - title_progress) * 15 * unit)
    kickers = {"title": "INTRODUCTION", "steps": "STEP BY STEP", "summary": "KEY TAKEAWAYS"}
    kicker = kickers.get(template, "CORE CONCEPT")
    draw.text(
        (title_box[0], title_box[1] - max(18, int(23 * unit)) + title_offset), kicker,
        font=_font(max(11, int(12 * unit)), True), fill=_rgba(theme["accent"], title_alpha),
    )
    title_y = title_box[1] + title_offset
    for line in title_lines:
        draw.text((title_box[0], title_y), line, font=title_font, fill=_rgba(theme["ink"], title_alpha))
        title_y += title_line_height
    draw.rounded_rectangle(
        (title_box[0], min(title_box[3] - 5, title_y + 3),
         title_box[0] + max(38, int(64 * unit)), min(title_box[3] - 1, title_y + 7)),
        radius=max(1, int(2 * unit)), fill=_rgba(theme["accent"], title_alpha),
    )

    body_box = layout["body_box"]
    subtitle = str(scene.get("subtitle") or "").strip()
    bullet_box = body_box
    if body_box is not None and subtitle:
        body_progress = _entrance(time_seconds, 0.12, 0.46)
        body_alpha = int(255 * body_progress)
        body_offset = int((1 - body_progress) * 12 * unit)
        subtitle_box = body_box
        if layout["bullets"]:
            split = body_box[1] + max(50, (body_box[3] - body_box[1]) // 3)
            subtitle_box = (body_box[0], body_box[1], body_box[2], split)
            bullet_box = (body_box[0], split, body_box[2], body_box[3])
        body_font, body_lines, body_line_height = _fit_text(
            draw, subtitle, subtitle_box, max(20, int(26 * unit)), False, unit,
            min_size=max(15, int(17 * unit)),
        )
        body_y = subtitle_box[1] + body_offset
        if template == "title":
            body_y += max(0, (subtitle_box[3] - subtitle_box[1] - len(body_lines) * body_line_height) // 3)
        for line in body_lines:
            draw.text(
                (body_box[0], body_y), line, font=body_font,
                fill=_rgba(theme["muted"] if template != "title" else theme["accent"], body_alpha),
            )
            body_y += body_line_height
    _draw_bullet_group(draw, layout, theme, time_seconds, bullet_box)
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _subtitle_content(scene: dict, time_seconds: float) -> tuple[str, list[str]]:
    narration = str(scene.get("narration") or "")
    cues = scene.get("subtitle_cues")
    if cues is None:
        return narration, [narration]
    if not isinstance(cues, list):
        raise RenderError("scene.subtitle_cues 必须是数组")
    if not cues:
        return narration, [narration]
    duration = _seconds(scene.get("duration"), 4.0, "scene.duration")
    current = None
    texts = []
    first_start = duration
    last_end = 0.0
    first_text = ""
    last_text = ""
    for index, cue in enumerate(cues, start=1):
        if not isinstance(cue, dict):
            raise RenderError(f"subtitle cue {index} 必须是对象")
        start = _seconds(cue.get("start"), 0.0, f"subtitle cue {index}.start")
        end = _seconds(cue.get("end"), duration, f"subtitle cue {index}.end")
        if end <= start:
            raise RenderError(f"subtitle cue {index} 的 end 必须大于 start")
        text = str(cue.get("text") or "")
        texts.append(text)
        if index == 1:
            first_start, first_text = start, text
        last_end, last_text = end, text
        if start <= time_seconds < end and current is None:
            current = text
    if current is None:
        if time_seconds < first_start:
            current = first_text
        elif time_seconds >= last_end:
            current = last_text
        else:
            current = ""
    return current, texts


def _draw_subtitle(
    image: Image.Image,
    scene: dict,
    job: dict,
    time_seconds: float,
) -> Image.Image:
    current, all_texts = _subtitle_content(scene, time_seconds)
    if not current:
        return image
    width, height = image.size
    unit = _unit(width, height)
    margin = int(width * (0.066 if height > width else 0.06))
    theme = _theme(job)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    band_bottom = int(height * 0.94)
    padding_x = max(18, int(25 * unit))
    padding_y = max(14, int(19 * unit))
    band_width = width - 2 * margin - 2 * padding_x - max(6, int(8 * unit))
    max_band_height = band_bottom - int(height * 0.14)
    base_size = max(18, int(23 * unit))

    wrapped = []
    font = _font(base_size)
    line_height = font.size
    needed_height = 0
    for size in range(base_size, 7, -1):
        font = _font(size)
        line_height = font.size + max(5, int(7 * unit))
        wrapped = [_wrap(draw, text, font, band_width) for text in all_texts]
        needed_height = max(len(lines) for lines in wrapped) * line_height + 2 * padding_y
        if needed_height <= max_band_height:
            break
    if needed_height > max_band_height:
        raise RenderError("字幕文本过长，无法在当前分辨率完整显示；请拆分字幕 cue，渲染不会静默截断")

    # 同一分镜使用固定字幕带高度，cue 切换只替换文字，不引发布局跳动。
    band_height = max(int(height * 0.108), needed_height)
    band_top = band_bottom - band_height
    progress = _entrance(time_seconds, 0.26, 0.40)
    alpha = int(255 * progress)
    offset = int((1 - progress) * 8 * unit)
    draw.rounded_rectangle(
        (margin, band_top + offset, width - margin, band_bottom + offset),
        radius=max(12, int(18 * unit)), fill=_rgba(theme["ink"], 242 * progress),
    )
    draw.rounded_rectangle(
        (margin + padding_x - max(7, int(9 * unit)), band_top + padding_y + offset,
         margin + padding_x - max(3, int(4 * unit)), band_bottom - padding_y + offset),
        radius=max(1, int(2 * unit)), fill=_rgba(theme["accent_2"], alpha),
    )
    current_lines = _wrap(draw, current, font, band_width)
    text_y = band_top + padding_y + offset
    for line in current_lines:
        draw.text((margin + padding_x, text_y), line, font=font, fill=(255, 255, 255, alpha))
        text_y += line_height
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _mapped_bbox(action: dict, placement: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    label = action.get("target_label") or "未命名控件"
    raw = action.get("bbox_normalized")
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise RenderError(f"动作目标《{label}》缺少有效 bbox_normalized")
    try:
        bbox = [float(value) for value in raw]
    except (TypeError, ValueError) as exc:
        raise RenderError(f"动作目标《{label}》的 bbox_normalized 不是数值") from exc
    if (
        not all(math.isfinite(value) for value in bbox)
        or not all(0 <= value <= 1 for value in bbox)
        or bbox[0] >= bbox[2]
        or bbox[1] >= bbox[3]
    ):
        raise RenderError(f"动作目标《{label}》的 bbox_normalized 必须在 0 到 1 内且坐标有序")
    width = placement[2] - placement[0]
    height = placement[3] - placement[1]
    mapped = (
        int(round(placement[0] + bbox[0] * width)),
        int(round(placement[1] + bbox[1] * height)),
        int(round(placement[0] + bbox[2] * width)),
        int(round(placement[1] + bbox[3] * height)),
    )
    return mapped


def _focus_camera(
    image: Image.Image,
    placement: tuple[int, int, int, int],
    visual: dict,
    scene: dict,
    time_seconds: float,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """动作期间仅推近截图，返回与缩放后素材一致的动作坐标映射框。"""
    actions = visual.get("actions") or []
    if not isinstance(actions, list):
        return image, placement
    duration = _seconds(scene.get("duration"), 4.0, "scene.duration")
    focused_action = None
    focused_progress = 0.0
    focused_kind = ""
    for index, action in enumerate(actions, start=1):
        if not isinstance(action, dict):
            continue
        start = _seconds(action.get("start"), 0.0, f"action {index}.start")
        end = _seconds(action.get("end"), duration, f"action {index}.end")
        if end <= start:
            raise RenderError(f"action {index} 的 end 必须大于 start")
        kind = str(action.get("type") or "").lower()
        if start <= time_seconds < end and kind in {"tap", "highlight"}:
            focused_action = action
            focused_progress = (time_seconds - start) / (end - start)
            focused_kind = kind
            break
    if focused_action is None:
        return image, placement

    pulse = math.sin(math.pi * focused_progress)
    scale = 1 + (0.055 if focused_kind == "highlight" else 0.04) * pulse
    if scale <= 1.0001:
        return image, placement
    source = image.crop(placement)
    scaled_width = max(source.width + 1, math.ceil(source.width * scale))
    scaled_height = max(source.height + 1, math.ceil(source.height * scale))
    resized = source.resize((scaled_width, scaled_height), Image.Resampling.BICUBIC)
    target = _mapped_bbox(focused_action, placement)
    focus_x = ((target[0] + target[2]) / 2 - placement[0]) / max(1, source.width)
    focus_y = ((target[1] + target[3]) / 2 - placement[1]) / max(1, source.height)
    left = int(round(focus_x * (scaled_width - source.width)))
    top = int(round(focus_y * (scaled_height - source.height)))
    left = min(scaled_width - source.width, max(0, left))
    top = min(scaled_height - source.height, max(0, top))
    focused = resized.crop((left, top, left + source.width, top + source.height))
    result = image.copy()
    result.paste(focused, (placement[0], placement[1]))
    virtual_placement = (
        placement[0] - left,
        placement[1] - top,
        placement[0] - left + scaled_width,
        placement[1] - top + scaled_height,
    )
    return result, virtual_placement


def _draw_dynamic(
    image: Image.Image,
    visual: dict,
    placement: tuple[int, int, int, int],
    scene: dict,
    job: dict,
    time_seconds: float,
) -> Image.Image:
    actions = visual.get("actions") or []
    if not isinstance(actions, list):
        raise RenderError("visual.actions 必须是数组")
    scene_duration = _seconds(scene.get("duration"), 4.0, "scene.duration")
    active = []
    for index, action in enumerate(actions, start=1):
        if not isinstance(action, dict):
            raise RenderError(f"visual action {index} 必须是对象")
        start = _seconds(action.get("start"), 0.0, f"action {index}.start")
        end = _seconds(action.get("end"), scene_duration, f"action {index}.end")
        if end <= start:
            raise RenderError(f"action {index} 的 end 必须大于 start")
        if start <= time_seconds < end:
            kind = str(action.get("type") or "").lower()
            if kind not in {"tap", "highlight"}:
                raise RenderError(f"不支持的动作类型：{action.get('type')}")
            progress = (time_seconds - start) / (end - start)
            active.append((kind, progress, _mapped_bbox(action, placement), index))
    if not active:
        return image

    theme = _theme(job)
    accent = ImageColor.getrgb(theme["accent"])
    ink = ImageColor.getrgb(theme["ink"])
    unit = _unit(image.width, image.height)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    for kind, progress, box, _ in active:
        if kind != "highlight":
            continue
        pulse = math.sin(math.pi * progress)
        radius = max(4, int(9 * unit))
        draw.rounded_rectangle(
            box, radius=radius, fill=accent + (int(30 + 24 * pulse),),
            outline=accent + (235,), width=max(2, int(4 * unit)),
        )
        padding = max(2, int((3 + 3 * pulse) * unit))
        draw.rounded_rectangle(
            (box[0] - padding, box[1] - padding, box[2] + padding, box[3] + padding),
            radius=radius + padding, outline=accent + (int(75 + 80 * pulse),),
            width=max(1, int(2 * unit)),
        )

    for kind, progress, box, action_index in active:
        if kind != "tap":
            continue
        target_x = (box[0] + box[2]) / 2
        target_y = (box[1] + box[3]) / 2
        previous_taps = [
            action for action in actions[:action_index - 1]
            if str(action.get("type") or "").lower() == "tap"
        ]
        if previous_taps:
            previous_box = _mapped_bbox(previous_taps[-1], placement)
            start_x = (previous_box[0] + previous_box[2]) / 2
            start_y = (previous_box[1] + previous_box[3]) / 2
        else:
            start_x = placement[0] + (placement[2] - placement[0]) * 0.82
            start_y = placement[1] + (placement[3] - placement[1]) * 0.84
        move_progress = min(1.0, progress / 0.42)
        eased = 1 - (1 - move_progress) ** 3
        cx = int(round(start_x + (target_x - start_x) * eased))
        cy = int(round(start_y + (target_y - start_y) * eased))
        press_progress = max(0.0, (progress - 0.42) / 0.58)
        press = math.sin(math.pi * press_progress)
        if press_progress > 0:
            radius = max(6, int((12 + 30 * press_progress) * unit))
            alpha = max(18, int(205 * (1 - press_progress)))
            draw.ellipse(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                outline=accent + (alpha,), width=max(2, int(4 * unit)),
            )
            target_radius = max(3, int((4 + 3 * press) * unit))
            draw.ellipse(
                (cx - target_radius, cy - target_radius, cx + target_radius, cy + target_radius),
                fill=accent + (210,),
            )
        scale = unit * (1 - 0.15 * press)
        pointer_shape = ((0, 0), (0, 30), (8, 23), (14, 37), (20, 34), (14, 21), (26, 21))
        points = [(int(cx + x * scale), int(cy + y * scale)) for x, y in pointer_shape]
        draw.polygon(points, fill=(255, 255, 255, 248))
        draw.line(
            points + [points[0]], fill=ink + (255,), width=max(1, int(2 * unit)), joint="curve"
        )

    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _camera_and_transition(
    image: Image.Image,
    scene: dict,
    job: dict,
    index: int,
    total: int,
    time_seconds: float,
) -> Image.Image:
    # 分镜间沿用现有逐段合成接口，以直接切换和内容入场衔接，避免透明空帧。
    # 镜头运动只发生在 _focus_camera 的素材区域，标题和字幕不参与整帧缩放。
    return image


def render_frame(
    scene: dict, job: dict, index: int, total: int, time_seconds: float = 0.0
) -> Image.Image:
    time_seconds = max(0.0, _seconds(time_seconds, 0.0, "time_seconds"))
    visuals = _scene_visuals(scene)
    visual_index, visual = _active_visual(visuals, scene, time_seconds)
    signatures = []
    for item in visuals:
        path = Path(str(item["image"]))
        try:
            stat = path.stat()
        except OSError as exc:
            raise RenderError(f"视觉素材缺失：{path}") from exc
        signatures.append((str(path), stat.st_mtime_ns, stat.st_size))

    # 动态字幕绝不进入静态主体缓存，避免 cue 切换复用错误画面。
    static_scene = {
        key: value for key, value in scene.items() if key not in {"narration", "subtitle_cues"}
    }
    scene_json = json.dumps(static_scene, ensure_ascii=False, sort_keys=True, default=str)
    job_json = json.dumps(job, ensure_ascii=False, sort_keys=True, default=str)
    signature_json = json.dumps(signatures)

    def load_base(loader_index: int):
        return _cached_static_base(
            scene_json, job_json, index, total, loader_index, signature_json
        )

    empty_base, _ = load_base(-1)
    image = empty_base.copy()
    if visual is not None and visual_index is not None:
        current_base, placement = load_base(visual_index)
        image = current_base.copy()

        # 相邻素材交界处只交叉溶解主体，标题、要点与字幕保持独立稳定。
        if visual_index > 0:
            start = _seconds(visual.get("start"), 0.0, f"visual {visual_index + 1}.start")
            previous = visuals[visual_index - 1]
            previous_end = _seconds(
                previous.get("end"), _seconds(scene.get("duration"), 4.0, "scene.duration"),
                f"visual {visual_index}.end",
            )
            segment_duration = max(
                0.1,
                _seconds(visual.get("end"), _seconds(scene.get("duration"), 4.0, "scene.duration"), "visual.end") - start,
            )
            dissolve_duration = min(0.32, segment_duration / 3)
            if abs(previous_end - start) <= 0.08 and time_seconds < start + dissolve_duration:
                previous_base, _ = load_base(visual_index - 1)
                mix = _smooth((time_seconds - start) / dissolve_duration)
                image = Image.blend(previous_base, current_base, mix)
        elif visual_index == 0:
            start = _seconds(visual.get("start"), 0.0, "visual 1.start")
            reveal = _entrance(time_seconds, start + 0.03, 0.44)
            if reveal < 1.0:
                image = Image.blend(empty_base, image, reveal)

        if placement is not None:
            image, focused_placement = _focus_camera(image, placement, visual, scene, time_seconds)
            image = _draw_dynamic(image, visual, focused_placement, scene, job, time_seconds)

    image = _draw_content(image, scene, job, index, time_seconds)
    image = _draw_subtitle(image, scene, job, time_seconds)
    return _camera_and_transition(image, scene, job, index, total, time_seconds)


def render_scene(
    scene: dict,
    job: dict,
    path: Path,
    index: int,
    total: int,
    time_seconds: float = 0.0,
) -> None:
    image = render_frame(scene, job, index, total, time_seconds)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


def _stream_rawvideo(
    command: list[str],
    scene: dict,
    job: dict,
    index: int,
    total: int,
    fps: int,
    frame_count: int,
) -> None:
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )
    try:
        for frame_index in range(frame_count):
            frame = render_frame(scene, job, index, total, frame_index / fps)
            process.stdin.write(frame.tobytes())
        process.stdin.close()
    except Exception as exc:
        if process.poll() is None:
            process.kill()
        process.wait()
        detail = process.stderr.read().decode("utf-8", errors="replace")[-2000:]
        if isinstance(exc, RenderError):
            raise
        raise RenderError(f"FFmpeg 帧管道写入失败：{detail or exc}") from exc
    try:
        returncode = process.wait(timeout=600)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        process.wait()
        raise RenderError("FFmpeg 分镜编码超时") from exc
    detail = process.stderr.read().decode("utf-8", errors="replace")[-2000:]
    if returncode != 0:
        raise RenderError(f"命令执行失败：ffmpeg：{detail}")


def compose_video(
    scenes: list[dict],
    job: dict,
    work_dir: Path,
    destination: Path,
    progress: Any = None,
) -> dict[str, Any]:
    if not scenes:
        raise RenderError("分镜为空，无法渲染视频")
    ffmpeg = _ffmpeg()
    fps = prompts.resolve_fps(job.get("fps"))
    width, height = video_size(job)
    work_dir.mkdir(parents=True, exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    for index, scene in enumerate(scenes, start=1):
        clip = work_dir / f"scene-{index:02d}.mp4"
        duration = max(1.0, float(scene.get("duration") or 4.0))
        frame_count = max(1, math.ceil(duration * fps - 1e-9))
        command = [
            ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s:v", f"{width}x{height}", "-framerate", str(fps), "-i", "-",
        ]
        audio = scene.get("audio_path")
        if audio and Path(audio).is_file():
            command.extend(["-i", str(audio)])
        else:
            command.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
        command.extend(
            [
                "-t", f"{duration:.3f}", "-r", str(fps), "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-af", "apad", "-c:a", "aac", "-b:a", "128k",
                "-video_track_timescale", "90000", "-movflags", "+faststart", str(clip),
            ]
        )
        _stream_rawvideo(command, scene, job, index, len(scenes), fps, frame_count)
        clips.append(clip)
        if progress:
            progress(f"正在渲染分镜 {index}/{len(scenes)}", f"分镜 {index}/{len(scenes)} 渲染完成")

    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{clip.as_posix()}'\n" for clip in clips), encoding="utf-8"
    )
    temporary = destination.with_suffix(".building.mp4")
    _run(
        [
            ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0",
            "-i", str(concat_file), "-c", "copy", "-movflags", "+faststart", str(temporary),
        ]
    )
    os.replace(temporary, destination)
    return validate_video(destination, job)


def validate_video(path: Path, job: dict) -> dict[str, Any]:
    result = _run(
        [
            _ffprobe(), "-v", "error", "-show_streams", "-show_format",
            "-of", "json", str(path),
        ],
        timeout=60,
    )
    metadata = json.loads(result.stdout.decode("utf-8"))
    streams = metadata.get("streams") or []
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    if not video:
        raise RenderError("成片校验失败：没有视频流")
    expected = video_size(job)
    actual = (int(video.get("width") or 0), int(video.get("height") or 0))
    if actual != expected:
        raise RenderError(f"成片校验失败：分辨率 {actual[0]}×{actual[1]} 与目标 {expected[0]}×{expected[1]} 不符")
    duration = float((metadata.get("format") or {}).get("duration") or 0)
    if duration <= 0 or path.stat().st_size < 1024:
        raise RenderError("成片校验失败：文件为空或时长无效")
    _run([_ffmpeg(), "-v", "error", "-i", str(path), "-f", "null", "-"], timeout=600)
    return {
        "duration": round(duration, 3),
        "width": actual[0],
        "height": actual[1],
        "size": path.stat().st_size,
        "has_audio": any(item.get("codec_type") == "audio" for item in streams),
    }
