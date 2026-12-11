@echo off
chcp 65001 >nul
REM Local development setup (SQLite). Never use this script on production.
if not exist venv python -m venv venv
call venv\Scripts\activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_roles
python manage.py createsuperuser
echo.
echo Open http://127.0.0.1:8000
python manage.py runserver
