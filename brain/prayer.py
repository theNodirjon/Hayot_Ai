"""Namoz vaqtlari.

Asosiy manba: namoz-vaqti.uz (O'zbekiston Din ishlari qo'mitasi ma'lumotlari, rasmiy JSON API).
Zaxira: serverning o'zida hisoblash (sayt javob bermasa) — Toshkent jadvaliga moslab sozlangan.
Vaqt mintaqasi: O'zbekiston (UTC+5).
"""
import json
import math
import urllib.request
from datetime import date, datetime, timedelta

from django.utils import timezone

PRAYERS = {
    "fajr": ("Bomdod", "Fajr"),
    "sunrise": ("Quyosh chiqishi", "Sunrise"),
    "dhuhr": ("Peshin", "Dhuhr"),
    "asr": ("Asr", "Asr"),
    "maghrib": ("Shom", "Maghrib"),
    "isha": ("Xufton", "Isha"),
}

# shahar: (kenglik, uzunlik)
CITIES = {
    "Tashkent": (41.2995, 69.2401), "Samarkand": (39.6270, 66.9750), "Bukhara": (39.7747, 64.4286),
    "Andijan": (40.7821, 72.3442), "Namangan": (41.0011, 71.6725), "Fergana": (40.3842, 71.7843),
    "Nukus": (42.4600, 59.6166), "Qarshi": (38.8606, 65.7891), "Termez": (37.2242, 67.2783),
    "Urgench": (41.5500, 60.6333), "Navoi": (40.0844, 65.3792), "Jizzakh": (40.1158, 67.8422),
    "Gulistan": (40.4897, 68.7842),
}
UTC_OFFSET = 5
FAJR_ANGLE, ISHA_ANGLE, ASR_FACTOR = 15.8, 15.5, 2.0
MAGHRIB_DELAY_MIN = 4   # rasmiy jadval quyosh botgach ~4 daqiqa keyin

_d2r = math.pi / 180.0


def _sin(d): return math.sin(d * _d2r)
def _cos(d): return math.cos(d * _d2r)
def _tan(d): return math.tan(d * _d2r)
def _acos(x): return math.acos(max(-1.0, min(1.0, x))) / _d2r
def _arccot(x): return math.atan(1.0 / x) / _d2r


def _julian(y, m, d):
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + b - 1524.5


def _sun(jd):
    """Quyosh og'ishi (deklinatsiya) va vaqt tenglamasi (soat)."""
    d = jd - 2451545.0
    g = (357.529 + 0.98560028 * d) % 360
    q = (280.459 + 0.98564736 * d) % 360
    L = (q + 1.915 * _sin(g) + 0.020 * _sin(2 * g)) % 360
    e = 23.439 - 0.00000036 * d
    ra = math.atan2(_cos(e) * _sin(L), _cos(L)) / _d2r / 15.0
    eqt = q / 15.0 - ((ra + 24) % 24)
    if eqt > 12:
        eqt -= 24
    if eqt < -12:
        eqt += 24
    decl = math.asin(_sin(e) * _sin(L)) / _d2r
    return decl, eqt


def _fmt(hours):
    hours = (hours + 0.5 / 60) % 24   # eng yaqin daqiqagacha yaxlitlash
    h = int(hours)
    m = int((hours - h) * 60)
    return f"{h:02d}:{m:02d}"


def local_times(city, day):
    """Sayt javob bermasa: o'zimizda hisoblangan vaqtlar."""
    lat, lng = CITIES.get(city, CITIES["Tashkent"])
    decl, eqt = _sun(_julian(day.year, day.month, day.day) + 0.5)
    noon = 12 + UTC_OFFSET - lng / 15.0 - eqt

    def at(angle, ccw=False):
        x = (-_sin(angle) - _sin(decl) * _sin(lat)) / (_cos(decl) * _cos(lat))
        t = _acos(x) / 15.0
        return noon - t if not ccw else noon + t

    asr_angle = -_arccot(ASR_FACTOR + _tan(abs(lat - decl)))
    return {
        "fajr": _fmt(at(FAJR_ANGLE)),
        "sunrise": _fmt(at(0.833)),
        "dhuhr": _fmt(noon),
        "asr": _fmt(at(asr_angle, True)),
        "maghrib": _fmt(at(0.833, True) + MAGHRIB_DELAY_MIN / 60.0),
        "isha": _fmt(at(ISHA_ANGLE, True)),
    }


# ---------- Asosiy manba: namoz-vaqti.uz ----------
SITE_SLUGS = {
    "Tashkent": "toshkent-shahri", "Samarkand": "samarqand-shahri", "Bukhara": "buxoro-shahri",
    "Andijan": "andijon-shahri", "Namangan": "namangan-shahri", "Fergana": "fargona-shahri",
    "Nukus": "nukus-shahri", "Qarshi": "qarshi-shahri", "Termez": "termiz-shahri",
    "Urgench": "urganch-shahri", "Navoi": "navoiy-shahri", "Jizzakh": "jizzax-shahri",
    "Gulistan": "guliston-shahri",
}
_SITE_KEYS = {"fajr": "bomdod", "sunrise": "quyosh", "dhuhr": "peshin",
              "asr": "asr", "maghrib": "shom", "isha": "xufton"}
_month_cache = {}   # (shahar, "YYYY-MM") -> {"DD.MM.YYYY": {...}}


def parse_site_month(payload):
    """Sayt JSON'idan {'DD.MM.YYYY': {'fajr': 'HH:MM', ...}} ajratadi."""
    out = {}
    for row in payload.get("period_table", []):
        t = row["times"]
        out[row["date"]] = {k: str(t[v])[:5] for k, v in _SITE_KEYS.items()}
    if not out:
        raise ValueError("jadval bo'sh")
    return out


def _site_month(city, year, month):
    key = (city, f"{year}-{month:02d}")
    if key in _month_cache:
        return _month_cache[key]
    slug = SITE_SLUGS[city]
    url = f"https://namoz-vaqti.uz/en/namoz-vaqtlari/{slug}/oylik/{year}-{month:02d}?format=json"
    req = urllib.request.Request(url, headers={"User-Agent": "Hayot/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        table = parse_site_month(json.loads(r.read().decode("utf-8")))
    _month_cache[key] = table
    return table


def day_times(city="Tashkent", day=None, country="Uzbekistan"):
    """{'fajr': 'HH:MM', ...} — berilgan kun uchun. Avval rasmiy sayt, bo'lmasa o'zimizning hisob."""
    day = day or timezone.localdate()
    try:
        return _site_month(city, day.year, day.month)[f"{day:%d.%m.%Y}"]
    except Exception as e:
        print("namoz-vaqti.uz ishlamadi, o'zim hisoblayman:", repr(e))
        return local_times(city, day)


def prayer_moment(prayer, city, day):
    t = day_times(city, day)[prayer]
    h, m = map(int, t.split(":"))
    return timezone.make_aware(datetime(day.year, day.month, day.day, h, m))


def next_prayer_due(prayer, city, minutes_before=0, after=None):
    """Keyin keladigan eng yaqin vaqt (namozdan minutes_before daqiqa oldin)."""
    after = after or timezone.now()
    day = timezone.localdate()
    for i in range(3):
        due = prayer_moment(prayer, city, day + timedelta(days=i)) - timedelta(minutes=minutes_before)
        if due > after:
            return due
    raise ValueError("vaqt topilmadi")


def parse_repeat(repeat):
    """'pr:fajr:Tashkent:10' -> ('fajr', 'Tashkent', 10) yoki None."""
    if not repeat.startswith("pr:"):
        return None
    try:
        _, prayer, city, mins = repeat.split(":")
        return prayer, city, int(mins)
    except ValueError:
        return None
