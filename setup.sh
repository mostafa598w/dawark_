#!/bin/sh
set -eu

if [ ! -d venv ]; then
  python3 -m venv venv
fi
. venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_roles
python manage.py createsuperuser
python manage.py runserver
