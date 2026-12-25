"""全局配置，只从服务端环境变量 / .env 读取，绝不向前端暴露 API Key。"""

import os
import secrets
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
# 默认制作引擎；创建任务时仍可按任务覆盖为 ark 或 self。
C2V_ENGINE = _env("C2V_ENGINE", "ark").lower()

# 自研引擎：分镜模型走 OpenAI 兼容接口；未配置模型时使用本地确定性规划。
SELF_LLM_BASE_URL = _env("SELF_LLM_BASE_URL", ARK_BASE_URL).rstrip("/")
# 与方舟共用 GitHub Secret ARK_API_KEY，不再单独配置自研引擎密钥。
SELF_LLM_API_KEY = ARK_API_KEY
SELF_LLM_MODEL = _env("SELF_LLM_MODEL")
# 方舟音频生成模型，与分镜模型共用 ARK_API_KEY。
SELF_TTS_MODEL = _env("SELF_TTS_MODEL")
# 自定义 TTS 命令必须包含 {text} 与 {output}；缺省时使用 macOS say。
SELF_TTS_COMMAND = _env("SELF_TTS_COMMAND")

DATA_DIR = Path(_env("DATA_DIR") or (ROOT_DIR / "data")).expanduser().resolve()
VIDEO_DIR = DATA_DIR / "videos"
MATERIAL_DIR = DATA_DIR / "materials"
SELF_WORK_DIR = DATA_DIR / "self_agent"
DB_PATH = DATA_DIR / "app.db"

PORT = int(_env("PORT", "8765"))
WATCH_TIMEOUT = int(_env("WATCH_TIMEOUT", "3600"))
POLL_INTERVAL = int(_env("POLL_INTERVAL", "15"))
STREAM_RETRY_DELAY = float(_env("STREAM_RETRY_DELAY", "2"))
MAX_MATERIAL_BYTES = int(_env("MAX_MATERIAL_BYTES", str(100 * 1024 * 1024)))
MAX_SCREENSHOTS = int(_env("MAX_SCREENSHOTS", "10"))
MAX_SCREENSHOT_BYTES = int(_env("MAX_SCREENSHOT_BYTES", str(20 * 1024 * 1024)))
MAX_VIDEO_BYTES = int(_env("MAX_VIDEO_BYTES", str(200 * 1024 * 1024)))

TEXT_BLOCK_LIMIT = 30000
MAX_MATERIAL_BLOCKS = 10
# 上游 user.message 最多支持 20 个内容块
MAX_CONTENT_BLOCKS = 20
# 上传上游前压缩截图，避免多张原图导致模型请求负载过大
MAX_IMAGE_EDGE = 1600
IMAGE_JPEG_QUALITY = 82

# ---- 登录认证（单账号 + HMAC 签名 Cookie，无需数据库） ----
# 未设置 AUTH_PASSWORD 时自动关闭认证，便于本地开发；部署到公网必须设置。
AUTH_USERNAME = _env("AUTH_USERNAME", "admin")
AUTH_PASSWORD = _env("AUTH_PASSWORD")
AUTH_ENABLED = bool(AUTH_PASSWORD)
AUTH_COOKIE_NAME = "c2v_session"
AUTH_TTL_SECONDS = int(_env("AUTH_TTL_SECONDS", str(7 * 24 * 3600)))
# 裸 IP + HTTP 访问时必须为 0；接入 HTTPS 后应为 1。
AUTH_COOKIE_SECURE = _env("AUTH_COOKIE_SECURE", "0") == "1"
_AUTH_SECRET_CONFIGURED = bool(_env("AUTH_SECRET"))
# 未配置时随机生成，进程重启会让已登录会话失效，因此生产环境务必显式配置。
AUTH_SECRET = _env("AUTH_SECRET") or secrets.token_urlsafe(32)

SUPPORTED_MATERIALS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".txt": "txt",
}

SUPPORTED_SCREENSHOTS = {
    ".png": "png",
    ".jpg": "jpg",
    ".jpeg": "jpeg",
    ".webp": "webp",
    ".gif": "gif",
    ".bmp": "bmp",
    ".tif": "tiff",
    ".tiff": "tiff",
    ".heic": "heic",
    ".heif": "heif",
    ".ico": "ico",
    ".jp2": "jp2",
    ".sgi": "sgi",
    ".icns": "icns",
}

SUPPORTED_VIDEOS = {
    ".mp4": "mp4",
    ".avi": "avi",
    ".mov": "mov",
}


def ensure_dirs() -> None:
    for path in (DATA_DIR, VIDEO_DIR, MATERIAL_DIR):
        path.mkdir(parents=True, exist_ok=True)
