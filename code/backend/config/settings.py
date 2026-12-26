"""
Django settings for the Athena backend.

All environment-dependent values are read from env vars (via a local .env
file in development, and via Render's dashboard env vars in production) —
nothing sensitive is hardcoded here.
"""

import os
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(key, default=False):
    return os.getenv(key, str(default)).strip().lower() in ("1", "true", "yes", "on")


def env_list(key, default=""):
    raw = os.getenv(key, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = os.getenv("SECRET_KEY", "django-insecure-CHANGE-ME-IN-PRODUCTION")
DEBUG = env_bool("DEBUG", default=False)
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", default="localhost,127.0.0.1,testserver")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "corsheaders",
    "core",
    "api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Database -----------------------------------------------------------
# Priority: DATABASE_URL (what Render provides when you link a Postgres
# instance) > discrete DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD (matching
# the existing DataBase/create_database.py .env pattern) > local sqlite so
# `python manage.py runserver` still works with zero config.
DATABASE_URL = os.getenv("DATABASE_URL")

if DATABASE_URL:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=600)}
elif os.getenv("DB_HOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "HOST": os.getenv("DB_HOST"),
            "PORT": os.getenv("DB_PORT", "5432"),
            "NAME": os.getenv("DB_NAME"),
            "USER": os.getenv("DB_USER"),
            "PASSWORD": os.getenv("DB_PASSWORD"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# Use local SQLite for tests so running `manage.py test` is fast and does not require remote DB access
if "test" in sys.argv:
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "test_db.sqlite3",
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# --- Static files (served via whitenoise, no separate host needed) ------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- DRF ------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
}

# --- CORS -------------------------------------------------------------
# Point this at your Vercel frontend URL(s), comma-separated, e.g.
# "https://athena-something.vercel.app,https://athena.yourdomain.com"
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
if DEBUG:
    CORS_ALLOW_ALL_ORIGINS = True
    
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# --- Email / Brevo Configuration ----------------------------------------
# Switch between "smtp" (Brevo SMTP Relay) and "api" (Brevo Transactional Email API)
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "smtp").strip().lower()

# Brevo SMTP Relay settings (used when EMAIL_PROVIDER=smtp)
BREVO_SMTP_HOST = os.getenv("BREVO_SMTP_HOST", "smtp-relay.brevo.com").strip()
BREVO_SMTP_PORT = int(os.getenv("BREVO_SMTP_PORT", 587))
BREVO_SMTP_LOGIN = os.getenv("BREVO_SMTP_LOGIN", "").strip()
BREVO_SMTP_KEY = os.getenv("BREVO_SMTP_KEY", "").strip()

# Brevo Transactional Email API settings (used when EMAIL_PROVIDER=api)
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "").strip()
BREVO_API_URL = os.getenv("BREVO_API_URL", "https://api.brevo.com/v3/smtp/email").strip()

# Common sender settings (shared by both SMTP and API)
BREVO_SENDER_EMAIL = os.getenv("BREVO_SENDER_EMAIL", "").strip()
BREVO_SENDER_NAME = os.getenv("BREVO_SENDER_NAME", "Athena Verification").strip()
BREVO_REPLY_TO = os.getenv("BREVO_REPLY_TO", "").strip()

EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", 15))

# Keep Django's standard EMAIL_* settings wired to Brevo SMTP for compatibility
EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend"
    if (EMAIL_PROVIDER == "smtp" and BREVO_SMTP_LOGIN and BREVO_SMTP_KEY)
    else "django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = BREVO_SMTP_HOST
EMAIL_PORT = BREVO_SMTP_PORT
EMAIL_USE_TLS = True
EMAIL_HOST_USER = BREVO_SMTP_LOGIN
EMAIL_HOST_PASSWORD = BREVO_SMTP_KEY
DEFAULT_FROM_EMAIL = (
    f"{BREVO_SENDER_NAME} <{BREVO_SENDER_EMAIL}>"
    if BREVO_SENDER_EMAIL
    else "Athena Verification <noreply@athena.edu>"
)

# --- OTP Security Configuration -----------------------------------------
OTP_LENGTH = 6
OTP_EXPIRY_MINUTES = int(os.getenv("OTP_EXPIRY_MINUTES", 5))
OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", 60))
OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", 5))
OTP_EMAIL_RATE_LIMIT = int(os.getenv("OTP_EMAIL_RATE_LIMIT", 5))
OTP_IP_RATE_LIMIT = int(os.getenv("OTP_IP_RATE_LIMIT", 15))
OTP_RATE_LIMIT_WINDOW_MINUTES = int(os.getenv("OTP_RATE_LIMIT_WINDOW_MINUTES", 15))
SIGNUP_AUTH_EXPIRY_MINUTES = int(os.getenv("SIGNUP_AUTH_EXPIRY_MINUTES", 15))
AUTH_IP_RATE_LIMIT = int(os.getenv("AUTH_IP_RATE_LIMIT", 30))
AUTH_IP_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("AUTH_IP_RATE_LIMIT_WINDOW_SECONDS", 300))
TRUST_PROXY_HEADERS = env_bool("TRUST_PROXY_HEADERS", default=False)
