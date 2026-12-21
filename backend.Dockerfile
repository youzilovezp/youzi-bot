# 后端镜像：Python 3.13 slim + 依赖 + Alembic 迁移 + uvicorn
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
# 不钉 PIP_INDEX_URL：写死国内镜像会让镜像外的机器（CI、Linux 开发机、
# 其它国家）拉包变慢甚至拉不到。
# 国内用户想走镜像时加 --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple。
# ARG 在后续 RUN 里就是环境变量，不用再 ENV 转发（ENV 转发的空值会让 pip 拿到空索引）。
ARG PIP_INDEX_URL

WORKDIR /app

# 先装依赖（利用层缓存）
COPY pyproject.toml ./
# 依赖清单在 pyproject.toml 里，这里用 pip 直接装，避免再维护一份重复的版本列表。
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
      "fastapi==0.168.1" "uvicorn[standard]>=0.34" "pydantic>=2.10" \
      "pydantic-settings>=2.7" "sqlalchemy>=2.0.36" "alembic>=1.14" \
      "psycopg[binary]>=3.2" "httpx>=0.28" "python-statemachine==3.2.2" \
      "lark-oapi==1.9.0" "apscheduler>=3.11" "python-multipart>=0.0.20" \
      "pytest>=8.3" "pytest-env>=1.1" "anyio>=4.8"

COPY src ./src
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY scripts ./scripts

ENV PYTHONPATH=/app/src

# 启动：先跑迁移再起服务（幂等）
CMD ["sh", "-c", "alembic upgrade head && python -m pmtool"]
