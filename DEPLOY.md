# Production deployment and database operations

Dawrak production requires Microsoft SQL Server and HTTPS. The application remains a single Django service. The host must provide persistent storage for uploaded business logos (`MEDIA_ROOT`) or configure durable object storage before accepting production uploads.

## Environment configuration

Set the variables outside source control and do not log their values:

- `DJANGO_ENV=production`
- `DJANGO_DEBUG=0`
- `DJANGO_SECRET_KEY` to a randomly generated secret stored by the host's secret manager
- `DJANGO_ALLOWED_HOSTS` to the exact hostnames, comma separated
- `CSRF_TRUSTED_ORIGINS` to the matching HTTPS origins
- `DJANGO_SSL_REDIRECT=1` when the reverse proxy forwards `X-Forwarded-Proto: https`
- `DB_ENGINE=mssql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and optional `DB_PORT`
- `DB_ODBC_DRIVER=ODBC Driver 18 for SQL Server`; keep `DB_TRUST_SERVER_CERTIFICATE=0` when the database certificate is trusted
- `DB_CONN_MAX_AGE=60`
- `DJANGO_CACHE_BACKEND=django.core.cache.backends.db.DatabaseCache` and `DJANGO_CACHE_LOCATION=dawrak_cache`, or a configured shared cache backend

The production database cache is shared across Django workers and supports the public endpoint rate limits. If a different shared cache is used, install and configure its backend package and connection through environment variables. Local memory cache is only intended for local development.

## Safe rollout

1. Take a verified SQL Server backup and a separate backup of uploaded media files.
2. Restore the backup into a staging database and deploy the same application build there.
3. Review `python manage.py migrate --plan`, then apply migrations in staging and validate the customer, owner, and admin flows.
4. In production, deploy the application code, run `python manage.py migrate --plan`, review the plan, then run `python manage.py migrate` during the agreed maintenance window.
5. Create the production shared cache table once: `python manage.py createcachetable dawrak_cache`.
6. Run `python manage.py collectstatic --noinput`, then restart the WSGI application and verify health and logs.

The checked-in `core` migration adds business logo storage, employee service assignments, and employee availability. It does not delete existing records. Do not use `seed_demo --reset` on production.

## Backup and restore

SQL Server backup example (choose a protected path writable by the SQL Server service account):

```sql
BACKUP DATABASE [DawrakDB]
TO DISK = N'<secure-backup-path>\DawrakDB_YYYYMMDD_HHMM.bak'
WITH COPY_ONLY, CHECKSUM, COMPRESSION;
RESTORE VERIFYONLY
FROM DISK = N'<secure-backup-path>\DawrakDB_YYYYMMDD_HHMM.bak'
WITH CHECKSUM;
```

Retain backups according to the business recovery policy and test restoration into an isolated database. To restore, stop the application, restore the selected backup to a staging or replacement database, verify it, point the application to that database, deploy a compatible application version, and check migrations before bringing traffic back. Restore media backups from the matching backup window as well. Do not overwrite the only production database during a restore test.

## Local tests

Use the local SQLite configuration and run `python manage.py check`, `python manage.py makemigrations --check --dry-run`, and `python manage.py test core`. These checks do not prove SQL Server runtime compatibility or production concurrency behavior; those require a staging SQL Server instance with the configured ODBC driver.
