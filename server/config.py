"""全局配置，只从服务端环境变量 / .env 读取，绝不向前端暴露 API Key。"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
load_dotenv(ROOT_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


ARK_API_KEY = _env("ARK_API_KEY")
ARK_BASE_URL = _env("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3").rstrip("/")
SCENE = "knowledge-video"

DATA_DIR = Path(_env("DATA_DIR") or (ROOT_DIR / "data")).expanduser().resolve()
VIDEO_DIR = DATA_DIR / "videos"
MATERIAL_DIR = DATA_DIR / "materials"
DB_PATH = DATA_DIR / "app.db"

PORT = int(_env("PORT", "8765"))
WATCH_TIMEOUT = int(_env("WATCH_TIMEOUT", "3600"))
POLL_INTERVAL = int(_env("POLL_INTERVAL", "15"))
STREAM_RETRY_DELAY = float(_env("STREAM_RETRY_DELAY", "2"))
MAX_MATERIAL_BYTES = int(_env("MAX_MATERIAL_BYTES", str(100 * 1024 * 1024)))

TEXT_BLOCK_LIMIT = 30000
MAX_MATERIAL_BLOCKS = 10

SUPPORTED_MATERIALS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".txt": "txt",
}


def ensure_dirs() -> None:
    for path in (DATA_DIR, VIDEO_DIR, MATERIAL_DIR):
        path.mkdir(parents=True, exist_ok=True)
