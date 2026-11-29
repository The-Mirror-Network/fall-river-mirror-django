#!/bin/sh
set -e

# Schema changes are applied on purpose:
#   python manage.py migrate --noinput

if [ "${DJANGO_DEBUG:-0}" = "0" ]; then
    echo "Collecting static files..."
    python manage.py collectstatic --noinput
    echo "Starting gunicorn..."
    exec gunicorn config.wsgi:application \
        --bind 0.0.0.0:8000 \
        --workers 4 \
        --timeout 120 \
        --access-logfile - \
        --error-logfile -
else
    echo "Starting Django development server..."
    exec python manage.py runserver 0.0.0.0:8000
fi
