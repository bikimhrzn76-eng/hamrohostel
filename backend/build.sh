#!/usr/bin/env bash
# Render build step: install, collect static files, create/upgrade tables, optionally create the platform admin.
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
if [ -n "$DJANGO_SUPERUSER_PHONE" ]; then
  # Needs DJANGO_SUPERUSER_PHONE (+97798XXXXXXXX), DJANGO_SUPERUSER_FULL_NAME and DJANGO_SUPERUSER_PASSWORD.
  # Safe to repeat: it just reports that the user already exists.
  python manage.py createsuperuser --no-input || true
fi
