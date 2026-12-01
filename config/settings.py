
"""
Django settings for Game Inn project.

Supports:
- Local development
- Automated testing
- Production deployment
- Neon PostgreSQL
- Render deployment
- WhiteNoise static file serving
- Secure HTTPS configuration
- Optional email configuration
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

ENVIRONMENT = os.getenv(
    "ENVIRONMENT", "development"
).strip().lower()

if ENVIRONMENT not in ("development", "production", "testing"):
    raise ImproperlyConfigured(
        "ENVIRONMENT must be development, production, or testing."
    )

IS_PRODUCTION = ENVIRONMENT == "production"

IS_TESTING = (
    ENVIRONMENT == "testing"
    or "test" in sys.argv
)


# ==========================================================
# ENVIRONMENT VARIABLE HELPERS
# ==========================================================

def get_bool_env(name, default):
    """
    Read and validate Boolean environment variables.
    """

    value = os.getenv(name, str(default)).strip().lower()

    if value not in ("true", "false"):
        raise ImproperlyConfigured(
            f"{name} must be either true or false."
        )

    return value == "true"


# ==========================================================
# DEBUG CONFIGURATION
# ==========================================================

DEBUG = get_bool_env(
    "DEBUG",
    not IS_PRODUCTION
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

    SECRET_KEY = (
        "dev-secret-key-change-me-before-deployment"
    )


if IS_PRODUCTION:

    if SECRET_KEY == "dev-secret-key-change-me-before-deployment":
        raise ImproperlyConfigured(
            "The development SECRET_KEY cannot be used in production."
        )

    if (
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


# Render automatically provides its deployment hostname.

render_hostname = os.getenv(
    "RENDER_EXTERNAL_HOSTNAME", ""
).strip()

if render_hostname and render_hostname not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(render_hostname)


if IS_PRODUCTION:

    if not os.getenv("ALLOWED_HOSTS", "").strip():
        raise ImproperlyConfigured(
            "ALLOWED_HOSTS must be explicitly configured in production."
        )

    if not ALLOWED_HOSTS or any(
        "*" in host or host.startswith(".")
        for host in ALLOWED_HOSTS
    ):
        raise ImproperlyConfigured(
            "Configure specific ALLOWED_HOSTS domains in production."
        )


# ==========================================================
# CSRF AND PUBLIC URL CONFIGURATION
# ==========================================================

CSRF_TRUSTED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "CSRF_TRUSTED_ORIGINS", ""
    ).split(",")
    if origin.strip()
]


# Validate CSRF trusted origins.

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


# Public website URL.

PUBLIC_URL = os.getenv(
    "PUBLIC_URL", ""
).strip().rstrip("/")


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

    if (
        not PUBLIC_URL
        or urlparse(PUBLIC_URL).scheme != "https"
    ):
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

if IS_PRODUCTION:

    # Only trust this header when the hosting proxy overwrites it.
    SECURE_PROXY_SSL_HEADER = (
        "HTTP_X_FORWARDED_PROTO",
        "https",
    )

    if not get_bool_env("SECURE_SSL_REDIRECT", True):
        raise ImproperlyConfigured(
            "SECURE_SSL_REDIRECT must be enabled in production."
        )

    if not get_bool_env("SESSION_COOKIE_SECURE", True):
        raise ImproperlyConfigured(
            "SESSION_COOKIE_SECURE must be enabled in production."
        )

    if not get_bool_env("CSRF_COOKIE_SECURE", True):
        raise ImproperlyConfigured(
            "CSRF_COOKIE_SECURE must be enabled in production."
        )

    SECURE_SSL_REDIRECT = True

    SESSION_COOKIE_SECURE = True

    CSRF_COOKIE_SECURE = True

else:

    # Local development and automated testing.

    SECURE_SSL_REDIRECT = False

    SESSION_COOKIE_SECURE = False

    CSRF_COOKIE_SECURE = False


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
    and get_bool_env("ENABLE_HSTS", False)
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


    if not 1 <= configured_hsts_seconds <= 31536000:
        raise ImproperlyConfigured(
            "SECURE_HSTS_SECONDS must be between 1 and 31536000."
        )


    if (
        not PUBLIC_URL
        or urlparse(PUBLIC_URL).scheme != "https"
        or not SECURE_SSL_REDIRECT
        or not SESSION_COOKIE_SECURE
        or not CSRF_COOKIE_SECURE
    ):
        raise ImproperlyConfigured(
            "HSTS requires verified HTTPS and secure cookies."
        )


    SECURE_HSTS_SECONDS = configured_hsts_seconds

    SECURE_HSTS_INCLUDE_SUBDOMAINS = get_bool_env(
        "SECURE_HSTS_INCLUDE_SUBDOMAINS", False
    )

    SECURE_HSTS_PRELOAD = get_bool_env(
        "SECURE_HSTS_PRELOAD", False
    )


    if SECURE_HSTS_PRELOAD and (
        SECURE_HSTS_SECONDS != 31536000
        or not SECURE_HSTS_INCLUDE_SUBDOMAINS
    ):
        raise ImproperlyConfigured(
            "HSTS preload requires one year of HSTS and "
            "includeSubDomains. Enable it only after verifying "
            "all affected domains."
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

        "DIRS": [
            BASE_DIR / "templates"
        ],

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

DATABASE_URL = os.getenv(
    "DATABASE_URL", ""
).strip()


if IS_TESTING:

    # Fast isolated tests.
    # PostgreSQL integration testing will be performed separately.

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

    # Local development fallback.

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
        "OPTIONS": {
            "min_length": 12
        },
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
        "BACKEND": (
            "django.core.files.storage.FileSystemStorage"
        ),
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

EMAIL_HOST = os.getenv(
    "EMAIL_HOST", ""
).strip()

try:
    EMAIL_PORT = int(
        os.getenv("EMAIL_PORT", "587")
    )
except ValueError as exc:
    raise ImproperlyConfigured(
        "EMAIL_PORT must be a valid integer."
    ) from exc

if not 1 <= EMAIL_PORT <= 65535:
    raise ImproperlyConfigured(
        "EMAIL_PORT must be between 1 and 65535."
    )

EMAIL_HOST_USER = os.getenv(
    "EMAIL_HOST_USER", ""
).strip()

CONTACT_NOTIFICATION_EMAIL = (
    os.getenv("CONTACT_NOTIFICATION_EMAIL", "").strip()
    or EMAIL_HOST_USER
)

CONTACT_EMAIL_PROVIDER = os.getenv(
    "CONTACT_EMAIL_PROVIDER", "smtp"
).strip().lower()

if CONTACT_EMAIL_PROVIDER not in ("smtp", "resend"):
    raise ImproperlyConfigured(
        "CONTACT_EMAIL_PROVIDER must be either smtp or resend."
    )

RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL", "").strip()

EMAIL_HOST_PASSWORD = os.getenv(
    "EMAIL_HOST_PASSWORD", ""
)

EMAIL_USE_TLS = get_bool_env(
    "EMAIL_USE_TLS", True
)

EMAIL_USE_SSL = get_bool_env(
    "EMAIL_USE_SSL", False
)

EMAIL_TIMEOUT = 10

DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL",
    EMAIL_HOST_USER or "webmaster@localhost",
).strip()

# Manual UPI testing only; this setting never verifies or transfers money.
UPI_TEST_MODE_ENABLED = get_bool_env("UPI_TEST_MODE_ENABLED", False)
UPI_ID = os.getenv("UPI_ID", "").strip()
UPI_MERCHANT_NAME = os.getenv("UPI_MERCHANT_NAME", "Game Inn").strip()
UPI_PAYMENT_INSTRUCTIONS = os.getenv(
    "UPI_PAYMENT_INSTRUCTIONS",
    "Pay using your UPI app, then submit the reference for staff verification.",
).strip()

if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ImproperlyConfigured(
        "EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be True."
    )

# Use SMTP only when all credentials are configured.
# Otherwise use console backend without requiring credentials.

if (
    EMAIL_HOST
    and EMAIL_HOST_USER
    and EMAIL_HOST_PASSWORD
):

    EMAIL_BACKEND = os.getenv(
        "EMAIL_BACKEND",
        "django.core.mail.backends.smtp.EmailBackend"
    )

else:

    EMAIL_BACKEND = (
        "django.core.mail.backends.console.EmailBackend"
    )


# ==========================================================
# DEFAULT PRIMARY KEY
# ==========================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
