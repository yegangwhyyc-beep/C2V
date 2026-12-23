"""材料处理：PDF 走 Files API，Word / TXT 提取正文后作为文本块提交。"""

import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps

from . import config
from .ark import ArkClient, ArkError

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class MaterialError(Exception):
    pass


def detect_kind(filename: str) -> str | None:
    return config.SUPPORTED_MATERIALS.get(Path(filename).suffix.lower())


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise MaterialError("Word 文档结构不完整，未找到正文内容")
            xml = archive.read("word/document.xml")
        root = ET.fromstring(xml)
    except zipfile.BadZipFile as exc:
        raise MaterialError("无法解析该 Word 文档，请另存为 .docx 后重试") from exc
    except ET.ParseError as exc:
        raise MaterialError("Word 文档正文解析失败") from exc

    paragraphs: list[str] = []
    for paragraph in root.iter(f"{W_NS}p"):
        pieces: list[str] = []
        for node in paragraph.iter():
            if node.tag == f"{W_NS}t":
                pieces.append(node.text or "")
            elif node.tag == f"{W_NS}tab":
                pieces.append("\t")
            elif node.tag == f"{W_NS}br":
                pieces.append("\n")
        line = "".join(pieces).strip()
        if line:
            paragraphs.append(line)
    return "\n".join(paragraphs)


def _extract_doc(path: Path) -> str:
    """旧版 .doc：优先使用 macOS 自带 textutil 转纯文本。"""
    try:
        result = subprocess.run(
            ["textutil", "-convert", "txt", "-stdout", str(path)],
            capture_output=True,
            timeout=90,
        )
    except FileNotFoundError as exc:
        raise MaterialError("当前环境不支持解析 .doc，请另存为 .docx 或 PDF 后重试") from exc
    except subprocess.TimeoutExpired as exc:
        raise MaterialError("解析 .doc 超时，请另存为 .docx 或 PDF 后重试") from exc
    if result.returncode != 0:
        raise MaterialError("解析 .doc 失败，请另存为 .docx 或 PDF 后重试")
    return result.stdout.decode("utf-8", errors="replace")


def _extract_txt(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def extract_text(path: Path, kind: str) -> str:
    if kind == "docx":
        return _extract_docx(path)
    if kind == "doc":
        return _extract_doc(path)
    if kind == "txt":
        return _extract_txt(path)
    raise MaterialError(f"暂不支持的材料类型：{kind}")


def chunk_text(text: str, limit: int, max_chunks: int) -> tuple[list[str], bool]:
    chunks: list[str] = []
    remaining = text
    while remaining and len(chunks) < max_chunks:
        if len(remaining) <= limit:
            chunks.append(remaining)
            remaining = ""
            break
        cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    return chunks, bool(remaining)


async def _file_block(
    path: Path,
    name: str,
    block_type: str,
    context: str,
    ark: ArkClient,
    label: str,
    include_meta: bool = True,
) -> tuple[dict, str]:
    uploaded = await ark.upload_file(path)
    file_id = uploaded.get("id")
    if not file_id:
        raise ArkError(f"上传{label}后未返回文件 ID")
    detail = await ark.wait_for_file(file_id)
    download_url = detail.get("download_url")
    if not download_url:
        raise ArkError(f"{label}已上传，但未取得可读取的下载地址")
    block: dict = {
        "type": block_type,
        "source": {"type": "url", "url": download_url},
    }
    # 上游仅 document 块支持 title/context，图片与视频块只传 type/source。
    if include_meta:
        block["title"] = name
        block["context"] = context
    return block, f"{label}已上传并解析（文件 ID：{file_id}）"


async def _pdf_block(path: Path, name: str, ark: ArkClient) -> tuple[dict, str]:
    return await _file_block(
        path,
        name,
        "document",
        "产品知识讲解视频的原始材料，作为讲解内容依据",
        ark,
        "PDF 材料",
    )


def _optimized_image(path: Path) -> Path:
    """压缩截图尺寸与体积；无法解析的格式回退为原文件。"""
    tmp_path: Path | None = None
    try:
        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image)
            if getattr(image, "is_animated", False):
                image.seek(0)
            if image.mode in ("RGBA", "LA") or (
                image.mode == "P" and "transparency" in image.info
            ):
                background = Image.new("RGB", image.size, (255, 255, 255))
                rgba = image.convert("RGBA")
                background.paste(rgba, mask=rgba.split()[-1])
                image = background
            elif image.mode != "RGB":
                image = image.convert("RGB")
            image.thumbnail(
                (config.MAX_IMAGE_EDGE, config.MAX_IMAGE_EDGE), Image.LANCZOS
            )
            fd, tmp_name = tempfile.mkstemp(
                suffix=".jpg", prefix=".shot-", dir=str(path.parent)
            )
            os.close(fd)
            tmp_path = Path(tmp_name)
            image.save(
                tmp_path,
                format="JPEG",
                quality=config.IMAGE_JPEG_QUALITY,
                optimize=True,
            )
            if tmp_path.stat().st_size < path.stat().st_size:
                return tmp_path
    except Exception:  # noqa: BLE001
        pass
    if tmp_path is not None:
        tmp_path.unlink(missing_ok=True)
    return path


async def _image_block(path: Path, name: str, ark: ArkClient) -> tuple[dict, str]:
    optimized = _optimized_image(path)
    try:
        return await _file_block(
            optimized,
            name,
            "image",
            "手机功能操作界面截图，作为界面布局、菜单与按钮原文及位置的依据",
            ark,
            "功能截图",
            include_meta=False,
        )
    finally:
        if optimized != path:
            optimized.unlink(missing_ok=True)


VIDEO_KINDS = set(config.SUPPORTED_VIDEOS.values())


async def _video_block(path: Path, name: str, ark: ArkClient) -> tuple[dict, str]:
    return await _file_block(
        path,
        name,
        "video",
        "手机功能操作演示视频，作为操作步骤、界面与按钮原文及结果反馈的依据",
        ark,
        "功能视频",
        include_meta=False,
    )


BLOCK_KIND_LABELS = {
    "document": "文档附件",
    "image": "图片附件",
    "video": "视频附件",
}


def blocks_to_prompt(blocks: list[dict]) -> str:
    """把即将提交给方舟的内容块还原成完整可读的 prompt 文本。"""
    parts: list[str] = []
    for block in blocks:
        block_type = block.get("type")
        if block_type == "text":
            text = block.get("text") or ""
            if text.strip():
                parts.append(text)
            continue
        if block_type in BLOCK_KIND_LABELS:
            lines = [f"【{BLOCK_KIND_LABELS[block_type]}：{block.get('title') or ''}】"]
            if block.get("context"):
                lines.append(str(block["context"]))
            source = block.get("source") or {}
            if isinstance(source, dict) and source.get("url"):
                lines.append(f"source: {source['url']}")
            parts.append("\n".join(lines))
            continue
        parts.append(json.dumps(block, ensure_ascii=False))
    return "\n\n".join(parts)


async def prepare_material(
    job: dict, ark: ArkClient, instruction: str
) -> tuple[list[dict], str]:
    """返回 (内容块列表, 人类可读的材料处理说明)。"""
    blocks: list[dict] = [{"type": "text", "text": instruction}]
    notes: list[str] = []
    screenshots = job.get("screenshots") or []
    # 预留：指令块 + 截图说明块 + 每张截图一个 image 块
    reserved = 1 + (1 if screenshots else 0) + len(screenshots)
    chunk_budget = max(1, min(config.MAX_MATERIAL_BLOCKS, config.MAX_CONTENT_BLOCKS - reserved))

    material_path = job.get("material_path")
    if material_path:
        path = Path(material_path)
        kind = job.get("material_kind") or ""
        name = job.get("material_name") or path.name
        if not path.exists() or path.stat().st_size == 0:
            raise MaterialError("材料文件不存在或为空，请重新上传")

        if kind == "pdf":
            block, note = await _pdf_block(path, name, ark)
            blocks.append(block)
            notes.append(note)
        else:
            text = normalize_text(extract_text(path, kind))
            if len(text) < 10:
                raise MaterialError("未能从材料中提取到有效文字，请检查文档内容后重试")

            chunks, truncated = chunk_text(text, config.TEXT_BLOCK_LIMIT, chunk_budget)
            total = len(chunks)
            for index, chunk in enumerate(chunks, start=1):
                blocks.append(
                    {
                        "type": "text",
                        "text": f"【材料 {index}/{total}：{name}】\n{chunk}",
                    }
                )
            note = f"已从 {name} 提取约 {len(text)} 字正文（{total} 个文本块）"
            if truncated:
                note += "，内容较长已截断，建议精简材料"
            notes.append(note)

    shot_items: list[tuple[Path, str]] = []
    video_items: list[tuple[Path, str]] = []
    label_lines: list[str] = []
    image_index = 0
    video_index = 0
    for index, item in enumerate(screenshots, start=1):
        shot_path = Path(item.get("path") or "")
        shot_name = item.get("name") or f"功能附件 {index}"
        is_video = (item.get("kind") or "").lower() in VIDEO_KINDS
        label_kind = "功能视频" if is_video else "功能截图"
        if not shot_path.is_file() or shot_path.stat().st_size == 0:
            raise MaterialError(f"{label_kind} {shot_name} 不存在或为空，请重新上传")
        note = (item.get("note") or "").strip()
        if is_video:
            video_index += 1
            label = f"视频{video_index}：{shot_name}"
            video_items.append((shot_path, shot_name))
        else:
            image_index += 1
            label = f"图{image_index}：{shot_name}"
            shot_items.append((shot_path, shot_name))
        if note:
            label += f"（步骤{index}：{note}）"
        label_lines.append(f"【{label}】")
    if shot_items or video_items:
        # 所有附件的编号与说明合并为一个文本块，避免内容块总数超过上游 20 个上限
        blocks.append({"type": "text", "text": "附件说明：\n" + "\n".join(label_lines)})
        for shot_path, shot_name in shot_items:
            block, _ = await _image_block(shot_path, shot_name, ark)
            blocks.append(block)
        for video_path, video_name in video_items:
            block, _ = await _video_block(video_path, video_name, ark)
            blocks.append(block)
    if shot_items:
        notes.append(f"已上传 {len(shot_items)} 张手机功能截图")
    if video_items:
        notes.append(f"已上传 {len(video_items)} 个手机功能视频")

    if not notes:
        return blocks, "未上传材料，仅根据制作要求生成"
    return blocks, "；".join(notes)


async def prepare_reply_attachments(
    files: list[dict[str, str]], ark: ArkClient
) -> tuple[list[dict], str]:
    """把补充说明中上传的多份材料转换为消息内容块。"""
    blocks: list[dict] = []
    notes: list[str] = []
    for item in files:
        path = Path(item["path"])
        kind = item["kind"]
        name = item["name"]
        if not path.exists() or path.stat().st_size == 0:
            raise MaterialError(f"材料 {name} 不存在或为空，请重新上传")
        if kind == "pdf":
            block, note = await _pdf_block(path, name, ark)
            blocks.append(block)
            notes.append(note)
            continue
        text = normalize_text(extract_text(path, kind))
        if len(text) < 10:
            raise MaterialError(
                f"未能从材料 {name} 中提取到有效文字，请检查文档内容后重试"
            )
        chunks, truncated = chunk_text(
            text, config.TEXT_BLOCK_LIMIT, config.MAX_MATERIAL_BLOCKS
        )
        total = len(chunks)
        for index, chunk in enumerate(chunks, start=1):
            blocks.append(
                {
                    "type": "text",
                    "text": f"【补充材料 {index}/{total}：{name}】\n{chunk}",
                }
            )
        note = f"已从 {name} 提取约 {len(text)} 字正文（{total} 个文本块）"
        if truncated:
            note += "，内容较长已截断"
        notes.append(note)
    return blocks, "；".join(notes)
