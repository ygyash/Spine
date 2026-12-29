# Audiobook service with the free Kokoro voices.
#   docker build -t epub-audiobook .
#   docker run -d -p 8750:8750 -e AUDIOBOOK_TOKEN=<long secret> -v ./library:/data epub-audiobook
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY epub_audiobook ./epub_audiobook
RUN pip install --no-cache-dir ".[kokoro,server,claude]"

# Voice model (about 340 MB) baked into the image so the container works offline.
ENV EPUB_AUDIOBOOK_MODELS=/models
RUN epub-audiobook fetch-models --model-dir /models && epub-audiobook fetch-models --model-dir /models --quality int8

ENV AUDIOBOOK_DATA=/data
VOLUME ["/data"]
EXPOSE 8750
# PORT is set by hosts like Railway; 8750 otherwise.
CMD ["sh", "-c", "epub-audiobook serve --data ${AUDIOBOOK_DATA} --port ${PORT:-8750} --model-dir /models ${AUDIOBOOK_ARGS}"]
