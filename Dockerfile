FROM python:3.13-slim

# Python 不缓冲 stdout，日志可被容器直接采集
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8765 \
    DATA_DIR=/app/data

WORKDIR /app

# 自研 C2V Agent 需要视频合成、中文字体与基础离线旁白能力。
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg fontconfig fonts-noto-cjk espeak-ng \
    && rm -rf /var/lib/apt/lists/*

# 1) Python 依赖（requirements.txt 使用精确版本锁定，构建结果可复现）
#    走阿里云 PyPI 镜像，避免国内直连 pypi.org 超时/元数据不一致
COPY requirements.txt ./
RUN pip install --no-cache-dir \
      -i https://mirrors.aliyun.com/pypi/simple/ \
      --retries 5 --timeout 60 \
      -r requirements.txt

# 2) 源码与静态前端（web/ 由 FastAPI 直接托管，无 Node 构建步骤）
COPY server ./server
COPY web ./web

# 3) 运行时数据目录（SQLite + 上传材料 + 成片，建议挂载持久卷，见 deploy/deploy.yaml）
RUN mkdir -p /app/data

EXPOSE 8765

# 任务状态与 SQLite 连接均为进程内单例：
# 必须单进程运行，禁止追加 --workers > 1
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8765"]
