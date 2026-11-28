"""
core/prod_settings.py — SERVER uchun sozlamalar.

Kompyuteringizdagi core/settings.py o'zgarmaydi: bu fayl uni oladi va server uchun
kerakli joylarini almashtiradi. Maxfiy qiymatlar kodda emas, serverdagi .env faylida turadi.

Serverda ishlatish:  DJANGO_SETTINGS_MODULE=core.prod_settings
"""

import os

from .settings import *  # noqa: F401,F403

DEBUG = os.environ.get("DJANGO_DEBUG") == "1"
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

# Masalan: hayot.example.uz
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS]

# HTTPS (Caddy beradi). Mikrofon faqat HTTPS saytda ishlaydi.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30   # 30 kun akkauntdan chiqarib yubormaydi

# Statik fayllar va ovoz fayllari (ularni Caddy o'zi tarqatadi)
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"  # noqa: F405
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"  # noqa: F405

# SQLite bir vaqtda bir nechta so'rovga chidashi uchun
DATABASES["default"].setdefault("OPTIONS", {})["timeout"] = 20  # noqa: F405

TIME_ZONE = "Asia/Tashkent"
USE_TZ = True

# Ro'yxatdan o'tish uchun taklif kodi (bo'sh qoldirilsa — istalgan odam ro'yxatdan o'ta oladi)
HAYOT_INVITE_CODE = os.environ.get("HAYOT_INVITE_CODE", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}
