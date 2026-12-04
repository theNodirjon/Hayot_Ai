"""Namoz vaqtlari (Aladhan API). O'zbekiston uchun: Hanafiy mazhabi (Asr), MWL usuli."""
import json
import urllib.parse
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


ISLOM_REGIONS = {"Tashkent": "Toshkent", "Samarkand": "Samarqand", "Bukhara": "Buxoro", "Andijan": "Andijon",
                 "Namangan": "Namangan", "Fergana": "Farg'ona", "Nukus": "Nukus", "Qarshi": "Qarshi",
                 "Termez": "Termiz", "Urgench": "Urganch", "Navoi": "Navoiy", "Jizzakh": "Jizzax",
                 "Gulistan": "Guliston"}
_ISLOM_KEYS = {"fajr": "tong_saharlik", "sunrise": "quyosh", "dhuhr": "peshin",
               "asr": "asr", "maghrib": "shom_iftor", "isha": "hufton"}


def _islom_times(city, day):
    """Zaxira manba: islomapi.uz (O'zbekiston musulmonlari idorasi taqvimi)."""
    region = ISLOM_REGIONS.get(city, city)
    url = (f"https://islomapi.uz/api/daily?region={urllib.parse.quote(region)}"
           f"&month={day.month}&day={day.day}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Hayot/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        times = json.loads(r.read().decode("utf-8"))["times"]
    return {k: str(times[v])[:5] for k, v in _ISLOM_KEYS.items()}


def day_times(city="Tashkent", day=None, country="Uzbekistan"):
    """{'fajr': 'HH:MM', ...} — berilgan kun uchun. Asosiy manba ishlamasa, zaxirasi sinaladi."""
    day = day or timezone.localdate()
    try:
        return _aladhan_times(city, day, country)
    except Exception as e1:
        print("Aladhan ishlamadi:", repr(e1))
        try:
            return _islom_times(city, day)
        except Exception as e2:
            print("islomapi ishlamadi:", repr(e2))
            raise RuntimeError(f"aladhan: {e1!r}; islomapi: {e2!r}")


def _aladhan_times(city, day, country):
    url = (f"https://api.aladhan.com/v1/timingsByCity/{day:%d-%m-%Y}"
           f"?city={urllib.parse.quote(city)}&country={urllib.parse.quote(country)}&method=3&school=1")
    req = urllib.request.Request(url, headers={"User-Agent": "Hayot/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.loads(r.read().decode("utf-8"))["data"]["timings"]
    return {k: data[v[1]][:5] for k, v in PRAYERS.items()}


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
