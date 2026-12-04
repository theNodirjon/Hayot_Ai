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


def day_times(city="Tashkent", day=None, country="Uzbekistan"):
    """{'fajr': 'HH:MM', ...} — berilgan kun uchun."""
    day = day or timezone.localdate()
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
