FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive \
    MALLOC_ARENA_MAX=2 \
    MALLOC_TRIM_THRESHOLD_=131072 \
    TZ=Asia/Kolkata

WORKDIR /app

# tzdata for zoneinfo; ffmpeg/ffprobe is optional (media_probe falls back without it).
# Skipping ffmpeg keeps the image small enough for Koyeb's free builder.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tzdata \
    && ln -fs /usr/share/zoneinfo/Asia/Kolkata /etc/localtime \
    && echo Asia/Kolkata > /etc/timezone \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*

COPY requirements.txt .
RUN pip install --upgrade pip setuptools wheel \
    && pip install --no-cache-dir --prefer-binary -r requirements.txt

COPY . .

EXPOSE 8080

CMD ["python", "-O", "bot.py"]
