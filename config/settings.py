
"""
Django settings for Game Inn project.
Production-ready configuration for development and deployment.
"""

import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import dj_database_url
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured


# ==========================================================
# BASE CONFIGURATION
# ==========================================================

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()

if ENVIRONMENT not in ("development", "production", "testing"):
    raise ImproperlyConfigured(
        "ENVIRONMENT must be development, production, or testing."
    )

IS_PRODUCTION = ENVIRONMENT == "production"
IS_TESTING = ENVIRONMENT == "testing" or "test" in sys.argv


# ==========================================================
# DEBUG CONFIGURATION
# ==========================================================

DEBUG = (
    os.getenv("DEBUG", "true" if not IS_PRODUCTION else "false").lower()
    == "true"
)

if IS_PRODUCTION:
    DEBUG = False


# ==========================================================
# SECRET KEY
# ==========================================================

SECRET_KEY = os.getenv("SECRET_KEY", "").strip()

if not SECRET_KEY:
    if IS_PRODUCTION:
        raise ImproperlyConfigured(
            "SECRET_KEY must be configured in production."
        )

    SECRET_KEY = "dev-secret-key-change-me-before-deployment"

if IS_PRODUCTION and SECRET_KEY == "dev-secret-key-change-me-before-deployment":
    raise ImproperlyConfigured(
        "The development SECRET_KEY cannot be used in production."
    )

if IS_PRODUCTION and (
    len(SECRET_KEY) < 50
    or len(set(SECRET_KEY)) < 5
    or SECRET_KEY.startswith("django-insecure-")
):
    raise ImproperlyConfigured(
        "Production SECRET_KEY must be long and randomly generated."
    )


# ==========================================================
# HOST CONFIGURATION
# ==========================================================

allowed_hosts = os.getenv(
    "ALLOWED_HOSTS",
    "" if IS_PRODUCTION else "localhost,127.0.0.1,testserver",
)

ALLOWED_HOSTS = [
    host.strip()
    for host in allowed_hosts.split(",")
    if host.strip()
]

# Render automatically provides this hostname.
render_hostname = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()

if render_hostname and render_hostname not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(render_hostname)

if IS_PRODUCTION:
    if not os.getenv("ALLOWED_HOSTS", "").strip():
        raise ImproperlyConfigured(
            "ALLOWED_HOSTS must be explicitly configured in production."
        )

    if not ALLOWED_HOSTS or any(
        "*" in host or host.startswith(".") for host in ALLOWED_HOSTS
    ):
        raise ImproperlyConfigured(
            "Configure specific ALLOWED_HOSTS domains in production."
        )


# ==========================================================
# CSRF AND PUBLIC URL CONFIGURATION
# ==========================================================

CSRF_TRUSTED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

for origin in CSRF_TRUSTED_ORIGINS:
    parsed_origin = urlparse(origin)

    if (
        parsed_origin.scheme not in ("http", "https")
        or not parsed_origin.hostname
        or parsed_origin.username
        or parsed_origin.password
        or parsed_origin.query
        or parsed_origin.fragment
        or parsed_origin.path not in ("", "/")
    ):
        raise ImproperlyConfigured(
            "Each CSRF_TRUSTED_ORIGINS entry must be a valid origin."
        )

PUBLIC_URL = os.getenv("PUBLIC_URL", "").strip().rstrip("/")

if PUBLIC_URL:
    parsed_public_url = urlparse(PUBLIC_URL)

    if (
        parsed_public_url.scheme not in ("http", "https")
        or not parsed_public_url.hostname
        or parsed_public_url.username
        or parsed_public_url.password
        or parsed_public_url.query
        or parsed_public_url.fragment
        or parsed_public_url.path not in ("", "/")
    ):
        raise ImproperlyConfigured(
            "PUBLIC_URL must be a valid HTTP or HTTPS origin."
        )

    if IS_PRODUCTION and parsed_public_url.scheme != "https":
        raise ImproperlyConfigured(
            "PUBLIC_URL must use HTTPS in production."
        )

    if PUBLIC_URL not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(PUBLIC_URL)

if IS_PRODUCTION:
    if not PUBLIC_URL or urlparse(PUBLIC_URL).scheme != "https":
        raise ImproperlyConfigured(
            "PUBLIC_URL must be the verified HTTPS production URL."
        )

    if not CSRF_TRUSTED_ORIGINS or any(
        urlparse(origin).scheme != "https"
        for origin in CSRF_TRUSTED_ORIGINS
    ):
        raise ImproperlyConfigured(
            "Configure HTTPS-only CSRF_TRUSTED_ORIGINS in production."
        )


# ==========================================================
# HTTPS AND SECURITY SETTINGS
# ==========================================================

# Appropriate for a trusted reverse proxy that sets X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if IS_TESTING or not IS_PRODUCTION:
    SECURE_SSL_REDIRECT = False
else:
    if os.getenv("SECURE_SSL_REDIRECT", "true").lower() != "true":
        raise ImproperlyConfigured(
            "SECURE_SSL_REDIRECT must be enabled in production."
        )

    SECURE_SSL_REDIRECT = True


if IS_TESTING or not IS_PRODUCTION:
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False
else:
    if (
        os.getenv("SESSION_COOKIE_SECURE", "true").lower() != "true"
        or os.getenv("CSRF_COOKIE_SECURE", "true").lower() != "true"
    ):
        raise ImproperlyConfigured(
            "Secure session and CSRF cookies are required in production."
        )

    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True


SECURE_CONTENT_TYPE_NOSNIFF = True

X_FRAME_OPTIONS = "DENY"

SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

SESSION_COOKIE_HTTPONLY = True

SESSION_COOKIE_SAMESITE = "Lax"

CSRF_COOKIE_SAMESITE = "Lax"


# ==========================================================
# HTTP STRICT TRANSPORT SECURITY (HSTS)
# ==========================================================

ENABLE_HSTS = (
    IS_PRODUCTION
    and not IS_TESTING
    and os.getenv("ENABLE_HSTS", "false").lower() == "true"
)

SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False

if ENABLE_HSTS:

    try:
        configured_hsts_seconds = int(
            os.getenv("SECURE_HSTS_SECONDS", "0")
        )
    except ValueError as exc:
        raise ImproperlyConfigured(
            "SECURE_HSTS_SECONDS must be an integer."
        ) from exc

    if configured_hsts_seconds != 31536000:
        raise ImproperlyConfigured(
            "Set SECURE_HSTS_SECONDS=31536000 after HTTPS is verified."
        )

    if (
        not PUBLIC_URL
        or urlparse(PUBLIC_URL).scheme != "https"
        or not SECURE_SSL_REDIRECT
        or not SESSION_COOKIE_SECURE
        or not CSRF_COOKIE_SECURE
    ):
        raise ImproperlyConfigured(
            "HSTS requires the verified HTTPS production configuration."
        )

    SECURE_HSTS_SECONDS = configured_hsts_seconds

    SECURE_HSTS_INCLUDE_SUBDOMAINS = (
        os.getenv("SECURE_HSTS_INCLUDE_SUBDOMAINS", "false").lower()
        == "true"
    )

    SECURE_HSTS_PRELOAD = (
        os.getenv("SECURE_HSTS_PRELOAD", "false").lower() == "true"
    )


# ==========================================================
# INSTALLED APPLICATIONS
# ==========================================================

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "whitenoise.runserver_nostatic",

    "accounts.apps.AccountsConfig",
    "games",
    "bookings",
    "payments",
    "dashboard",
]


# ==========================================================
# MIDDLEWARE
# ==========================================================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",

    # WhiteNoise must follow SecurityMiddleware.
    "whitenoise.middleware.WhiteNoiseMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# ==========================================================
# URL CONFIGURATION
# ==========================================================

ROOT_URLCONF = "config.urls"


# ==========================================================
# TEMPLATES
# ==========================================================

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
                "games.context_processors.business_settings",
            ],
        },
    },
]


# ==========================================================
# WSGI AND ASGI
# ==========================================================

WSGI_APPLICATION = "config.wsgi.application"

ASGI_APPLICATION = "config.asgi.application"


# ==========================================================
# DATABASE CONFIGURATION
# ==========================================================

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

if IS_TESTING:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "test_db.sqlite3",
        }
    }

elif DATABASE_URL:

    if not DATABASE_URL.startswith(
        ("postgres://", "postgresql://")
    ):
        raise ImproperlyConfigured(
            "DATABASE_URL must point to PostgreSQL."
        )

    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=60,
            conn_health_checks=True,
            ssl_require=True,
        )
    }

elif IS_PRODUCTION:
    raise ImproperlyConfigured(
        "DATABASE_URL is required in production."
    )

else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# ==========================================================
# PASSWORD VALIDATION
# ==========================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        )
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
        "OPTIONS": {"min_length": 12},
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        )
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        )
    },
]


# ==========================================================
# INTERNATIONALIZATION
# ==========================================================

LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Kolkata"

USE_I18N = True

USE_TZ = True


# ==========================================================
# STATIC FILE CONFIGURATION
# ==========================================================

STATIC_URL = "/static/"

STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

if DEBUG or IS_TESTING:
    STATICFILES_BACKEND = (
        "django.contrib.staticfiles.storage.StaticFilesStorage"
    )
else:
    STATICFILES_BACKEND = (
        "whitenoise.storage.CompressedManifestStaticFilesStorage"
    )

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": STATICFILES_BACKEND,
    },
}


# ==========================================================
# MEDIA FILE CONFIGURATION
# ==========================================================

MEDIA_URL = "/media/"

MEDIA_ROOT = BASE_DIR / "media"


# ==========================================================
# AUTHENTICATION AND REDIRECTS
# ==========================================================

LOGIN_URL = "login"

LOGIN_REDIRECT_URL = "home"

LOGOUT_REDIRECT_URL = "login"


# ==========================================================
# EMAIL CONFIGURATION
# ==========================================================

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    (
        "django.core.mail.backends.smtp.EmailBackend"
        if IS_PRODUCTION
        else "django.core.mail.backends.console.EmailBackend"
    ),
)

EMAIL_HOST = os.getenv("EMAIL_HOST", "")

EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))

EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")

EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")

EMAIL_USE_TLS = (
    os.getenv("EMAIL_USE_TLS", "true").lower() == "true"
)

EMAIL_USE_SSL = (
    os.getenv("EMAIL_USE_SSL", "false").lower() == "true"
)

EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))

DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL",
    EMAIL_HOST_USER or "webmaster@localhost",
)

if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ImproperlyConfigured(
        "EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be True."
    )

if IS_PRODUCTION:

    if EMAIL_BACKEND.endswith("console.EmailBackend"):
        raise ImproperlyConfigured(
            "Configure a real email backend in production."
        )

    if not EMAIL_HOST or not EMAIL_HOST_USER or not EMAIL_HOST_PASSWORD:
        raise ImproperlyConfigured(
            "Production email requires EMAIL_HOST, "
            "EMAIL_HOST_USER and EMAIL_HOST_PASSWORD."
        )


# ==========================================================
# DEFAULT PRIMARY KEY
# ==========================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
