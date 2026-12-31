#!/bin/sh
set -e

# Schema changes are applied on purpose:
#   python manage.py migrate --noinput

if [ "${DJANGO_DEBUG:-0}" = "0" ]; then
    echo "Collecting static files..."
    python manage.py collectstatic --noinput
    echo "Starting gunicorn (ASGI / UvicornWorker)..."
    exec gunicorn config.asgi:application \
        -k uvicorn.workers.UvicornWorker \
        --bind 0.0.0.0:8000 \
        --workers 4 \
        --timeout 300 \
        --access-logfile - \
        --error-logfile -
else
    echo "Starting uvicorn (ASGI, reload)..."
    exec uvicorn config.asgi:application \
        --host 0.0.0.0 \
        --port 8000 \
        --reload \
        --timeout-keep-alive 300
fi
