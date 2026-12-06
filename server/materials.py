"""材料处理：PDF 走 Files API，Word / TXT 提取正文后作为文本块提交。"""

import re
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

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


async def _pdf_block(path: Path, name: str, ark: ArkClient) -> tuple[dict, str]:
    uploaded = await ark.upload_file(path)
    file_id = uploaded.get("id")
    if not file_id:
        raise ArkError("上传材料后未返回文件 ID")
    detail = await ark.wait_for_file(file_id)
    download_url = detail.get("download_url")
    if not download_url:
        raise ArkError("材料文件已上传，但未取得可读取的下载地址")
    block = {
        "type": "document",
        "title": name,
        "context": "产品知识讲解视频的原始材料，作为讲解内容依据",
        "source": {"type": "url", "url": download_url},
    }
    return block, f"PDF 材料已上传并解析（文件 ID：{file_id}）"


async def prepare_material(
    job: dict, ark: ArkClient, instruction: str
) -> tuple[list[dict], str]:
    """返回 (内容块列表, 人类可读的材料处理说明)。"""
    blocks: list[dict] = [{"type": "text", "text": instruction}]
    material_path = job.get("material_path")
    if not material_path:
        return blocks, "未上传材料，仅根据制作要求生成"

    path = Path(material_path)
    kind = job.get("material_kind") or ""
    name = job.get("material_name") or path.name
    if not path.exists() or path.stat().st_size == 0:
        raise MaterialError("材料文件不存在或为空，请重新上传")

    if kind == "pdf":
        block, note = await _pdf_block(path, name, ark)
        blocks.append(block)
        return blocks, note

    text = normalize_text(extract_text(path, kind))
    if len(text) < 10:
        raise MaterialError("未能从材料中提取到有效文字，请检查文档内容后重试")

    chunks, truncated = chunk_text(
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
    note = f"已从 {name} 提取约 {len(text)} 字正文（{total} 个文本块）"
    if truncated:
        note += "，内容较长已截断，建议精简材料"
    return blocks, note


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
