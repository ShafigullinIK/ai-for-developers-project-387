import os
from datetime import time
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.getenv("DJANGO_DEBUG") == "1"
SECRET_KEY = (
    os.getenv("DJANGO_SECRET_KEY", "django-insecure-local-development")
    if DEBUG
    else os.environ["DJANGO_SECRET_KEY"]
)
ALLOWED_HOSTS = os.getenv(
    "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,calendar.test"
).split(",")

if os.getenv("DJANGO_HTTPS") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "call_calendar",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
if os.getenv("DJANGO_SERVE_STATIC") == "1":
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "call_calendar.urls"
WSGI_APPLICATION = "call_calendar.wsgi.application"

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

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "call_calendar"),
        "USER": os.getenv("POSTGRES_USER", "call_calendar"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "call_calendar"),
        "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
    },
}
if database_url := os.getenv("DATABASE_URL"):
    DATABASES["default"] = dj_database_url.parse(database_url)

LANGUAGE_CODE = "ru"
CALENDAR_TIME_ZONE = "Asia/Almaty"
TIME_ZONE = CALENDAR_TIME_ZONE
CALL_TYPES = {
    "short": {
        "name": "Короткий звонок",
        "description": "Короткое обсуждение одного вопроса.",
        "duration_minutes": 30,
    },
    "hour": {
        "name": "Часовой звонок",
        "description": "Подробное обсуждение нескольких вопросов.",
        "duration_minutes": 60,
    },
}
CALL_SCHEDULE = {weekday: ((time(9), time(18)),) for weekday in range(5)}
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "build" / "static"]
STATIC_ROOT = BASE_DIR / "build" / "collected-static"
