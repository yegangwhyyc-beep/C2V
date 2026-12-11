FROM python:3.13-slim

# Python 不缓冲 stdout，日志可被容器直接采集
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8765 \
    DATA_DIR=/app/data

WORKDIR /app

# 1) Python 依赖（requirements.txt 为 >= 约束，构建时取最新兼容版本）
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 2) 源码与静态前端（web/ 由 FastAPI 直接托管，无 Node 构建步骤）
COPY server ./server
COPY web ./web

# 3) 运行时数据目录（SQLite + 上传材料 + 成片，建议挂载持久卷，见 deploy/deploy.yaml）
RUN mkdir -p /app/data

EXPOSE 8765

# 任务状态与 SQLite 连接均为进程内单例：
# 必须单进程运行，禁止追加 --workers > 1
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8765"]
