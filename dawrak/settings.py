import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ENVIRONMENT = os.environ.get("DJANGO_ENV", "local").strip().lower()
if ENVIRONMENT not in {"local", "production"}:
    raise RuntimeError("DJANGO_ENV must be 'local' or 'production'")
DEBUG = os.environ.get("DJANGO_DEBUG", "1" if ENVIRONMENT == "local" else "0") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
if ENVIRONMENT == "production" and (DEBUG or SECRET_KEY == "dev-only-change-me"):
    raise RuntimeError("Production requires DJANGO_DEBUG=0 and a unique DJANGO_SECRET_KEY")
ALLOWED_HOSTS = [h.strip() for h in os.environ.get(
    "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1" if ENVIRONMENT == "local" else ""
).split(",") if h.strip()]
if ENVIRONMENT == "production" and not ALLOWED_HOSTS:
    raise RuntimeError("Set DJANGO_ALLOWED_HOSTS in production")

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "core",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.PublicWriteRateLimitMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "dawrak.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "dawrak.wsgi.application"

# DB_ENGINE=sqlite (default, quick local demo) or DB_ENGINE=mssql (SQL Server)
if ENVIRONMENT == "production" and "DB_ENGINE" not in os.environ:
    raise RuntimeError("Set DB_ENGINE explicitly in production")
DB_ENGINE = os.environ.get("DB_ENGINE", "sqlite" if ENVIRONMENT == "local" else "mssql").lower()
if ENVIRONMENT == "production" and DB_ENGINE != "mssql":
    raise RuntimeError("Production must explicitly use DB_ENGINE=mssql")
if DB_ENGINE == "mssql":
    if ENVIRONMENT == "production" and not all(os.environ.get(k) for k in
            ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST")):
        raise RuntimeError("Production SQL Server requires DB_NAME, DB_USER, DB_PASSWORD, and DB_HOST")
    trust_server_certificate = os.environ.get("DB_TRUST_SERVER_CERTIFICATE", "0") == "1"
    DATABASES = {
        "default": {
            "ENGINE": "mssql",
            "NAME": os.environ.get("DB_NAME", "DawrakDB"),
            "USER": os.environ.get("DB_USER", "sa"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "1433"),
            "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
            "OPTIONS": {
                "driver": os.environ.get("DB_ODBC_DRIVER", "ODBC Driver 18 for SQL Server"),
                "extra_params": "Encrypt=yes;TrustServerCertificate=" + ("yes" if trust_server_certificate else "no"),
            },
        }
    }
elif DB_ENGINE == "sqlite":
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                             "NAME": os.environ.get("DB_NAME", BASE_DIR / "db.sqlite3")}}
else:
    raise RuntimeError("DB_ENGINE must be 'sqlite' or 'mssql'")

AUTH_USER_MODEL = "core.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home_redirect"
LOGOUT_REDIRECT_URL = "login"

LANGUAGE_CODE = "ar"
TIME_ZONE = "Africa/Cairo"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Security
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
if not DEBUG:
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = os.environ.get("DJANGO_SSL_REDIRECT", "1" if ENVIRONMENT == "production" else "0") == "1"
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000" if ENVIRONMENT == "production" else "0"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = ENVIRONMENT == "production"
    SECURE_HSTS_PRELOAD = ENVIRONMENT == "production"

# LocMemCache is appropriate for local development only. Production can point
# Django's cache at a shared backend when one is provisioned; no Redis dependency
# is required for the current modular monolith.
CACHES = {"default": {
    "BACKEND": os.environ.get(
        "DJANGO_CACHE_BACKEND",
        "django.core.cache.backends.db.DatabaseCache" if ENVIRONMENT == "production"
        else "django.core.cache.backends.locmem.LocMemCache",
    ),
    "LOCATION": os.environ.get("DJANGO_CACHE_LOCATION", "dawrak_cache" if ENVIRONMENT == "production" else "dawrak-local"),
}}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
    "loggers": {"django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
}

# Queue / Move Now defaults
QUEUE_POLL_SECONDS = 8
DEFAULT_TRAVEL_BUFFER_MIN = 10
