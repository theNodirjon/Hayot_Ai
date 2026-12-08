"""Hayot limitlari.

* Bepul: kuniga HAYOT_DAILY_LIMIT (standart 150) ta xabar. Yarim tundan keyin yangilanadi.
* Obuna (Plus): HAYOT_PLUS_DAILY_LIMIT (standart 1000) — amalda cheklanmagan.
* Promokod bilan kirganlar va egasi (superuser): cheklanmaydi.
* Daqiqasiga 12 tadan ko'p xabar yuborib bo'lmaydi (xato yoki skriptdan himoya).
"""
import math
import time
from datetime import datetime, time as dtime, timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import F
from django.utils import timezone

from .models import UsageDay, UserQuota

BURST_MAX, BURST_WINDOW = 12, 60
REGISTER_MAX, REGISTER_WINDOW = 12, 3600

MESSAGES = {
    "daily": {
        "uz": "Bepul kunlik limit ({n} ta xabar) tugadi. Keyingi bepul limitgacha taxminan {t} qoldi. "
              "Davom etish uchun obuna oling.",
        "ru": "Бесплатный дневной лимит ({n} сообщений) исчерпан. До следующего бесплатного лимита примерно {t}. "
              "Чтобы продолжить, оформите подписку.",
        "en": "You've used today's free limit ({n} messages). The next free limit is in about {t}. "
              "Get a subscription to keep going.",
    },
    "burst": {
        "uz": "Juda tez yuboryapsiz. Bir daqiqa kutib, qayta urinib ko'ring.",
        "ru": "Слишком быстро. Подождите минуту и попробуйте снова.",
        "en": "You're sending messages too fast. Wait a minute and try again.",
    },
    "blocked": {
        "uz": "Bu akkaunt uchun foydalanish cheklangan. Administrator bilan bog'laning.",
        "ru": "Для этого аккаунта доступ ограничен. Свяжитесь с администратором.",
        "en": "Access is restricted for this account. Please contact the administrator.",
    },
}
_UNITS = {
    "uz": {"h": "{n} soat", "m": "{n} daqiqa"},
    "ru": {"h": "{n} ч", "m": "{n} мин"},
    "en": {"h": "{n} hours", "m": "{n} minutes"},
}


def free_limit():
    return int(getattr(settings, "HAYOT_DAILY_LIMIT", 150))


def plus_limit():
    return int(getattr(settings, "HAYOT_PLUS_DAILY_LIMIT", 1000))


def get_quota(user):
    return UserQuota.objects.filter(user=user).first()


def plan_of(user, quota=None):
    """"unlimited" | "plus" | "free" | "blocked"."""
    quota = quota if quota is not None else get_quota(user)
    if quota and quota.blocked and not user.is_superuser:
        return "blocked"
    if user.is_superuser or (quota and quota.unlimited):
        return "unlimited"
    if quota and quota.plus_active:
        return "plus"
    return "free"


def used_today(user):
    row = UsageDay.objects.filter(user=user, day=timezone.localdate()).first()
    return row.count if row else 0


def seconds_to_reset():
    """Keyingi bepul limitgacha (mahalliy yarim tun) necha soniya."""
    now = timezone.localtime()
    tomorrow = datetime.combine(now.date() + timedelta(days=1), dtime.min)
    tomorrow = timezone.make_aware(tomorrow, now.tzinfo)
    return max(60, int((tomorrow - now).total_seconds()))


def human_time(seconds, lang):
    u = _UNITS.get(lang, _UNITS["uz"])
    if seconds >= 3600:
        return u["h"].format(n=max(1, round(seconds / 3600)))
    return u["m"].format(n=max(1, math.ceil(seconds / 60)))


def status(user):
    quota = get_quota(user)
    plan = plan_of(user, quota)
    used = used_today(user)
    if plan in ("unlimited", "blocked"):
        limit = None
    elif plan == "plus":
        limit = quota.daily_limit if (quota and quota.daily_limit is not None) else plus_limit()
    else:
        limit = quota.daily_limit if (quota and quota.daily_limit is not None) else free_limit()
    return {"plan": plan, "limit": limit, "used": used,
            "remaining": None if limit is None else max(0, limit - used),
            "plus_until": quota.plus_until if quota and quota.plus_active else None}


def check(user):
    """None — mumkin. Aks holda {"code": "daily"|"burst"|"blocked", "limit": n, "reset": soniya}."""
    st = status(user)
    if st["plan"] == "blocked":
        return {"code": "blocked", "limit": 0, "reset": 0}
    if st["plan"] == "unlimited":
        return None
    key = f"burst:{user.pk}"
    now = time.time()
    stamps = [t for t in cache.get(key, []) if now - t < BURST_WINDOW]
    if len(stamps) >= BURST_MAX:
        return {"code": "burst", "limit": BURST_MAX, "reset": BURST_WINDOW}
    if st["used"] >= st["limit"]:
        return {"code": "daily", "limit": st["limit"], "reset": seconds_to_reset()}
    stamps.append(now)
    cache.set(key, stamps, BURST_WINDOW)
    return None


def record(user):
    row, _ = UsageDay.objects.get_or_create(user=user, day=timezone.localdate())
    UsageDay.objects.filter(pk=row.pk).update(count=F("count") + 1)


def message(info, lang):
    text = MESSAGES[info["code"]].get(lang, MESSAGES[info["code"]]["uz"])
    return text.format(n=info["limit"], t=human_time(info["reset"], lang))


# ---------- Promokod ----------
def promo_codes():
    raw = getattr(settings, "HAYOT_PROMO_CODES", "") or getattr(settings, "HAYOT_INVITE_CODE", "")
    return {c.strip().lower() for c in str(raw).split(",") if c.strip()}


def promo_valid(code):
    return bool(code and code.strip().lower() in promo_codes())


def apply_promo(user, note="promokod"):
    q, _ = UserQuota.objects.get_or_create(user=user)
    q.unlimited = True
    q.note = note
    q.save(update_fields=["unlimited", "note"])


# ---------- Ro'yxatdan o'tishdan himoya ----------
def client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR", "")) or "?"


def register_blocked(request):
    key = f"reg:{client_ip(request)}"
    now = time.time()
    stamps = [t for t in cache.get(key, []) if now - t < REGISTER_WINDOW]
    if len(stamps) >= REGISTER_MAX:
        return True
    stamps.append(now)
    cache.set(key, stamps, REGISTER_WINDOW)
    return False
