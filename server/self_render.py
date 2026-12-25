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

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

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


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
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
        orphan = lines[index].strip()
        previous = lines[index - 1]
        if (
            len(orphan) == 1 and "\u4e00" <= orphan <= "\u9fff"
            and previous and "\u4e00" <= previous[-1] <= "\u9fff" and len(previous) > 1
        ):
            lines[index] = previous[-1] + lines[index]
            lines[index - 1] = previous[:-1]
    return lines or [""]


def _draw_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    xy: tuple[int, int],
    width: int,
    font: ImageFont.FreeTypeFont,
    fill: str,
    line_gap: int,
    max_lines: int,
) -> int:
    x, y = xy
    lines = _wrap(draw, text, font, width)[:max_lines]
    line_height = font.size + line_gap
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        y += line_height
    return y


def _theme(job: dict) -> dict[str, str]:
    style = prompts.resolve_style(job.get("style"))
    if style == "professional":
        return {"bg": "#F3F6FA", "ink": "#14243A", "accent": "#175CD3", "soft": "#E4EDFB"}
    if style == "lively":
        return {"bg": "#FFF8F2", "ink": "#34221A", "accent": "#E65D2F", "soft": "#FFE7D8"}
    return {"bg": "#F4F7FB", "ink": "#15263B", "accent": "#2764E7", "soft": "#E5EDFF"}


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


def _build_static_base(
    scene: dict, job: dict, index: int, total: int, visual_index: int
) -> tuple[Image.Image, tuple[int, int, int, int] | None]:
    width, height = video_size(job)
    theme = _theme(job)
    image = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(image)
    unit = max(0.65, min(width / 1280, height / 720))
    margin = int(width * (0.09 if width >= height else 0.07))
    title_size = max(28, int(44 * unit))
    body_size = max(20, int(27 * unit))
    small_size = max(15, int(17 * unit))
    visuals = scene.get("visuals") or []
    visual = visuals[visual_index] if visual_index >= 0 else None
    placement = None

    # 固定的几何装饰与页眉；所有位置仅由分辨率决定。
    draw.ellipse(
        (width - int(210 * unit), -int(100 * unit), width + int(80 * unit), int(190 * unit)),
        fill=theme["soft"],
    )
    draw.rounded_rectangle(
        (margin, int(34 * unit), margin + int(190 * unit), int(68 * unit)),
        radius=int(17 * unit), fill=theme["soft"],
    )
    draw.text(
        (margin + int(15 * unit), int(41 * unit)), "C2V · LOCAL AGENT",
        font=_font(small_size, True), fill=theme["accent"],
    )

    template = scene.get("template") or "bullets"
    title = scene.get("title") or f"第 {index} 节"
    if template == "title" and not visuals:
        title_y = int(height * 0.29)
        title_size = max(36, int(58 * unit))
        _draw_text_block(
            draw, title, (margin, title_y), width - 2 * margin,
            _font(title_size, True), theme["ink"], int(15 * unit), 3,
        )
        draw.rounded_rectangle(
            (margin, title_y + int(190 * unit), margin + int(120 * unit), title_y + int(198 * unit)),
            radius=int(4 * unit), fill=theme["accent"],
        )
        subtitle = scene.get("subtitle") or "产品知识讲解"
        _draw_text_block(
            draw, subtitle, (margin, title_y + int(225 * unit)), width - 2 * margin,
            _font(body_size), theme["accent"], int(10 * unit), 2,
        )
    else:
        title_y = int(height * (0.12 if visuals else 0.13))
        title_bottom = _draw_text_block(
            draw, title, (margin, title_y), width - 2 * margin,
            _font(title_size, True), theme["ink"], int(12 * unit), 2,
        )
        card_top = max(
            int(height * (0.26 if visuals else 0.29)), title_bottom + int(18 * unit)
        )
        card_bottom = int(height * (0.78 if visuals else 0.77))
        draw.rounded_rectangle(
            (margin, card_top, width - margin, card_bottom), radius=int(20 * unit), fill="#FFFFFF"
        )
        bullets = [str(item).strip() for item in scene.get("bullets") or [] if str(item).strip()]
        text_width = width - 2 * margin - int(70 * unit)
        text_x = margin + int(35 * unit)
        if visuals:
            image_ratio = 0.50 if width < height else 0.40
            image_width = int((width - 2 * margin) * image_ratio)
            text_width = width - 2 * margin - image_width - int(70 * unit)
            box = (
                width - margin - image_width - int(20 * unit), card_top + int(22 * unit),
                width - margin - int(20 * unit), card_bottom - int(22 * unit),
            )
            if visual:
                image_path = Path(str(visual["image"]))
                try:
                    with Image.open(image_path) as opened:
                        source = ImageOps.exif_transpose(opened).convert("RGB")
                        source = ImageOps.contain(
                            source, (box[2] - box[0], box[3] - box[1]),
                            method=Image.Resampling.LANCZOS,
                        )
                        px = box[0] + (box[2] - box[0] - source.width) // 2
                        py = box[1] + (box[3] - box[1] - source.height) // 2
                        image.paste(source, (px, py))
                        placement = (px, py, px + source.width, py + source.height)
                except Exception as exc:
                    label = visual.get("name") or visual.get("asset_id") or image_path.name
                    raise RenderError(f"视觉素材无法读取：{label}（{image_path}）：{exc}") from exc
        body_font = _font(body_size)
        line_gap = int(10 * unit)
        bullet_gap = int(20 * unit)
        visible_bullets = bullets[:4]
        bullet_height = sum(
            min(3, len(_wrap(draw, bullet, body_font, text_width - int(45 * unit))))
            * (body_font.size + line_gap) + bullet_gap
            for bullet in visible_bullets
        )
        y = card_top + max(
            int(45 * unit), (card_bottom - card_top - bullet_height) // 2
        )
        for bullet_index, bullet in enumerate(visible_bullets, start=1):
            number = bullet_index if template == "steps" else "•"
            badge = _font(body_size, True)
            draw.text((text_x, y), str(number), font=badge, fill=theme["accent"])
            y = _draw_text_block(
                draw, bullet, (text_x + int(45 * unit), y), text_width - int(45 * unit),
                body_font, theme["ink"], line_gap, 3,
            ) + bullet_gap
            if y > card_bottom - int(50 * unit):
                break

    narration = scene.get("narration") or ""
    band_bottom = int(height * 0.94)
    band_width = width - 2 * margin - int(48 * unit)
    max_band_height = band_bottom - int(height * 0.80)
    subtitle_size = max(18, int(22 * unit))
    while True:
        subtitle_font = _font(subtitle_size)
        subtitle_lines = _wrap(draw, narration, subtitle_font, band_width)
        subtitle_line_height = subtitle_font.size + int(8 * unit)
        subtitle_padding = int(40 * unit)
        needed_height = len(subtitle_lines) * subtitle_line_height + subtitle_padding
        if needed_height <= max_band_height or subtitle_size <= 14:
            break
        subtitle_size -= 1
    max_lines = max(1, (max_band_height - subtitle_padding) // subtitle_line_height)
    subtitle_lines = subtitle_lines[:max_lines]
    band_height = max(int(height * 0.12), len(subtitle_lines) * subtitle_line_height + subtitle_padding)
    band_top = band_bottom - band_height
    draw.rounded_rectangle(
        (margin, band_top, width - margin, band_bottom),
        radius=int(16 * unit), fill=theme["ink"],
    )
    text_y = band_top + int(20 * unit)
    for line in subtitle_lines:
        draw.text((margin + int(24 * unit), text_y), line, font=subtitle_font, fill="#FFFFFF")
        text_y += subtitle_line_height
    footer = f"{index:02d} / {total:02d}"
    draw.text(
        (width - margin - int(90 * unit), int(height * 0.965)), footer,
        font=_font(small_size), fill=theme["accent"],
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
    unit = max(0.65, min(image.width / 1280, image.height / 720))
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
    duration = max(0.1, _seconds(scene.get("duration"), 4.0, "scene.duration"))
    progress = min(1.0, max(0.0, time_seconds / duration))
    if scene.get("visuals"):
        scale = 1 + 0.018 * math.sin(math.pi * progress)
        scaled_width = math.ceil(image.width * scale)
        scaled_height = math.ceil(image.height * scale)
        if (scaled_width, scaled_height) != image.size:
            resized = image.resize((scaled_width, scaled_height), Image.Resampling.BILINEAR)
            unit = max(0.65, min(image.width / 1280, image.height / 720))
            left = (scaled_width - image.width) // 2 + int(3 * unit * math.sin(2 * math.pi * progress))
            top = (scaled_height - image.height) // 2 + int(2 * unit * math.sin(math.pi * progress))
            left = min(scaled_width - image.width, max(0, left))
            top = min(scaled_height - image.height, max(0, top))
            image = resized.crop((left, top, left + image.width, top + image.height))

    fade_duration = min(0.24, duration / 8)
    opacity = 1.0
    if index > 1 and fade_duration > 0:
        opacity = min(opacity, time_seconds / fade_duration)
    if index < total and fade_duration > 0:
        opacity = min(opacity, (duration - time_seconds) / fade_duration)
    opacity = min(1.0, max(0.0, opacity))
    if opacity < 1.0:
        background = Image.new("RGB", image.size, _theme(job)["bg"])
        image = Image.blend(background, image, opacity)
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
    base, placement = _cached_static_base(
        json.dumps(scene, ensure_ascii=False, sort_keys=True, default=str),
        json.dumps(job, ensure_ascii=False, sort_keys=True, default=str),
        index,
        total,
        visual_index if visual_index is not None else -1,
        json.dumps(signatures),
    )
    image = base.copy()
    if visual is not None and placement is not None:
        image = _draw_dynamic(image, visual, placement, scene, job, time_seconds)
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
