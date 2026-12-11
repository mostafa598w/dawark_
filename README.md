# Dawrak

Dawrak is a Django booking and queue platform with separate Admin, Customer, and Business Owner roles. It is a modular monolith using server-rendered HTML, CSS, JavaScript, and either SQLite for local development or Microsoft SQL Server for production.

## Local development

1. Install Python 3.11 or newer. Copy `.env.example` to a local environment file or set its values in your shell. The project reads environment variables directly and does not load `.env` files automatically.
2. Create/activate a virtual environment and install dependencies: `python -m pip install -r requirements.txt`.
3. Apply the checked-in migrations: `python manage.py migrate`.
4. Create the role groups and starter categories: `python manage.py seed_roles`.
5. Create an administrator interactively: `python manage.py createsuperuser`.
6. Start the local server: `python manage.py runserver`.

For an optional demo dataset, run `python manage.py seed_demo` only on a development database. Demo queue entries are marked in the database and shown separately in the owner dashboard. `setup.bat` and `setup.sh` perform the local SQLite setup and ask for the administrator password interactively.

## SQL Server

Install Microsoft ODBC Driver 18 and `requirements-mssql.txt`. Set `DJANGO_ENV=production`, `DJANGO_DEBUG=0`, `DB_ENGINE=mssql`, a unique `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and the SQL Server connection variables. Set `CSRF_TRUSTED_ORIGINS` to the HTTPS origins that serve the application. Production startup intentionally fails when core settings are missing or unsafe.

See [DEPLOY.md](DEPLOY.md) for staging, migration, cache-table, backup, and restore guidance. Never run the demo seed command against production.
