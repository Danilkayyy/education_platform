FROM python:3.11-slim-bookworm

ARG APP_UID=999
ARG APP_GID=999

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/home/app/.cache/huggingface

RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid "$APP_GID" app \
    && useradd --uid "$APP_UID" --gid app --create-home app

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-deps --timeout 90 --retries 3 --index-url https://download.pytorch.org/whl/cpu torch==2.10.0 \
    && python -m pip install --timeout 90 --retries 3 torch==2.10.0 -r requirements.txt \
    && python -m pip check

COPY requirements-rag.txt ./requirements-rag.txt
RUN python -m pip install --timeout 90 --retries 3 --no-deps -r requirements-rag.txt \
    && python -m pip check

COPY --chown=app:app . .
RUN mkdir -p /app/staticfiles /app/media /app/private-cache /app/core/chroma_db /home/app/.cache \
    && chown -R app:app /app/staticfiles /app/media /app/private-cache /app/core/chroma_db /home/app/.cache

USER app
EXPOSE 8000

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120", "backend.wsgi:application"]
