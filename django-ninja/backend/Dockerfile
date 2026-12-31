FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpq-dev gcc ffmpeg ghostscript tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY django-ninja/backend/requirements.txt /tmp/django-requirements.txt
COPY requirements.txt /tmp/pipeline-requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir \
        -r /tmp/django-requirements.txt \
        -r /tmp/pipeline-requirements.txt

RUN groupadd -g 1000 app && useradd -m -u 1000 -g 1000 app

COPY django-ninja/backend /app
RUN chown -R app:app /app && chmod +x /app/entrypoint.sh

USER app

EXPOSE 8000

CMD ["/app/entrypoint.sh"]
