"""
brain/tools.py — Hayot bajara oladigan barcha amallar (vositalar).

Ikki xil vosita bor:
- SERVERDA bajariladiganlar: xotira, eslatmalar, vaqt, ob-havo, valyuta.
- KOMPYUTERDA bajariladiganlar: ilova ochish, ovoz, skrinshot va h.k.
  Ular foydalanuvchining kompyuteridagi agent.py ga buyruq sifatida yuboriladi.
- Havolalar (sayt, YouTube, Google) foydalanuvchining o'z brauzerida ochiladi.
"""

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from django.utils import timezone

from .models import PERMISSION_LABEL, TOOL_PERMISSION, Command, Device, Fact, Person, Reminder, SharedFile


def parse_client(raw):
    """Brauzer yuborgan qurilma ma'lumoti: turi, tizimi, batareyasi. Ishonchsiz — tozalaymiz."""
    info = {"type": "desktop", "os": "other", "battery": None, "charging": None}
    try:
        data = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        return info
    if data.get("type") in ("phone", "tablet", "desktop"):
        info["type"] = data["type"]
    if data.get("os") in ("android", "ios", "windows", "mac", "linux", "other"):
        info["os"] = data["os"]
    bat = data.get("battery")
    if isinstance(bat, (int, float)) and 0 <= bat <= 100:
        info["battery"] = int(bat)
        info["charging"] = bool(data.get("charging"))
    return info


class Ctx:
    """Vositalarga joriy so'rov, akkaunt va odamni yetkazadi."""

    def __init__(self, request):
        self.request = request
        self.user = request.user
        self.links = []      # brauzerda ochiladigan havolalar: [{"title", "url", "app"}]
        self._device = None
        self.client = parse_client(request.GET.get("qurilma") if request.method == "GET" else None)

    @property
    def on_phone(self):
        return self.client["type"] in ("phone", "tablet")

    @property
    def person(self):
        pid = self.request.session.get("person_id")
        if not pid:
            return None
        return Person.objects.filter(id=pid, owner=self.user).first()

    @property
    def device(self):
        """Foydalanuvchining hozir ulangan (eng oxirgi faol) kompyuteri."""
        if self._device is None:
            d = (Device.objects.filter(owner=self.user, last_seen__isnull=False)
                 .order_by("-last_seen").first())
            self._device = d if d and d.online else False
        return self._device or None


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Hayot/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


# ======================= 1. KOMPYUTERDA BAJARILADIGANLAR =======================
REMOTE_TOOLS = {"open_app", "close_app", "volume", "media", "brightness",
                "screenshot", "battery", "power_action"}
REMOTE_TIMEOUT = 20  # soniya: kompyuter shu vaqt ichida javob bermasa — xato


def run_remote(ctx, tool, args, timeout=None):
    """Buyruqni foydalanuvchi kompyuteriga yuboradi va natijani kutadi."""
    device = ctx.device
    if not device:
        return ("Foydalanuvchining kompyuteri ulanmagan: Hayot yordamchi dasturi (agent.py) "
                "ishlamayapti. Unga saytdagi 'Qurilmalar' sahifasini ko'rsat.")
    if not device.allows(tool):
        label = PERMISSION_LABEL.get(TOOL_PERMISSION.get(tool), tool)
        return (f"Foydalanuvchi bu kompyuterda '{label}' ruxsatini o'chirib qo'ygan, shuning uchun "
                f"bajarmadim. Uni saytdagi 'Qurilmalar' sahifasida yoqishi mumkin.")
    cmd = Command.objects.create(device=device, tool=tool, args=args)
    deadline = time.time() + (timeout or REMOTE_TIMEOUT)
    while time.time() < deadline:
        time.sleep(0.4)
        cmd.refresh_from_db(fields=["status", "result"])
        if cmd.status in (Command.DONE, Command.FAILED):
            if tool == "battery" and cmd.status == Command.DONE:
                # Natija qaysi qurilmaniki ekanini aniq bildiramiz (telefon bilan adashmasin)
                return f"KOMPYUTER ({device.name}) batareyasi: {cmd.result}. Bu telefon batareyasi EMAS."
            return cmd.result
    cmd.status = Command.FAILED
    cmd.result = "Kompyuter javob bermadi."
    cmd.finished_at = timezone.now()
    cmd.save(update_fields=["status", "result", "finished_at"])
    return "Kompyuter belgilangan vaqtda javob bermadi."


# ======================= 2. HAVOLALAR (foydalanuvchi brauzerida) =======================
def _link(ctx, title, url, app=False):
    ctx.links.append({"title": title, "url": url, "app": app})
    if app:
        return (f"'{title}' telefonda ochilmoqda. Agar o'zi ochilmasa, ekrandagi tugmani bosish kerak "
                f"bo'ladi — buni qisqa ayt.")
    return f"Havola foydalanuvchi ekranida ochildi: {title}."


# ======================= 2b. TELEFONDA (brauzer orqali, alohida dastur kerak emas) =======================
# Android'da Chrome "intent:" havolasi ilovani o'zi ochadi (ilova bo'lmasa — Play Market).
# iPhone'da ilovaning o'z sxemasi, boshqa joyda sayt versiyasi ochiladi.
PHONE_APPS = {
    # kalit: (nomi, sxema, android paketi, intent ichidagi manzil, sayt versiyasi)
    "telegram": ("Telegram", "tg", "org.telegram.messenger", "", "https://web.telegram.org"),
    "whatsapp": ("WhatsApp", "whatsapp", "com.whatsapp", "send", "https://web.whatsapp.com"),
    "instagram": ("Instagram", "instagram", "com.instagram.android", "app", "https://www.instagram.com"),
    "youtube": ("YouTube", "https", "com.google.android.youtube", "www.youtube.com", "https://www.youtube.com"),
    "spotify": ("Spotify", "spotify", "com.spotify.music", "home", "https://open.spotify.com"),
    "facebook": ("Facebook", "fb", "com.facebook.katana", "feed", "https://www.facebook.com"),
    "tiktok": ("TikTok", "https", "com.zhiliaoapp.musically", "www.tiktok.com", "https://www.tiktok.com"),
    "gmail": ("Gmail", "googlegmail", "com.google.android.gm", "", "https://mail.google.com"),
    "google_maps": ("Google Xaritalar", "https", "com.google.android.apps.maps", "maps.google.com",
                    "https://maps.google.com"),
    "yandex_maps": ("Yandex Xaritalar", "yandexmaps", "ru.yandex.yandexmaps", "maps.yandex.ru",
                    "https://yandex.uz/maps"),
    "yandex_go": ("Yandex Go", "yandextaxi", "ru.yandex.taxi", "route", "https://go.yandex"),
}


def _app_url(ctx, key):
    name, scheme, package, path, web = PHONE_APPS[key]
    if ctx.client["os"] == "android":
        # Fallback sayt qo'ymaymiz: aks holda ilova yo'q bo'lsa Hayot sahifasi o'sha saytga
        # almashib ketadi. Ilova o'rnatilmagan bo'lsa, Android Play Market'ni o'zi ochadi.
        return f"intent://{path}#Intent;scheme={scheme};package={package};end"
    if ctx.client["os"] == "ios" and scheme != "https":
        return f"{scheme}://{path}"
    return web


def _clean_number(number):
    num = "".join(ch for ch in str(number) if ch.isdigit() or ch == "+")
    if num and not num.startswith("+") and len(num) == 9:   # 90 123 45 67 -> +998901234567
        num = "+998" + num
    return num


def phone_open_app(ctx, app):
    if app not in PHONE_APPS:
        return f"'{app}' ilovasini ochishni bilmayman. Bilganlarim: {', '.join(v[0] for v in PHONE_APPS.values())}."
    return _link(ctx, PHONE_APPS[app][0], _app_url(ctx, app), app=True)


def phone_play_music(ctx, query, service="youtube_music"):
    """Telefonda musiqa ilovasini qidiruv natijasi bilan ochadi (qo'shiqni o'zi tanlab bosish kerak)."""
    q = urllib.parse.quote(query.strip())
    if not q:
        return "Nimani qo'yishni so'ra."
    android = ctx.client["os"] == "android"
    ios = ctx.client["os"] == "ios"
    if service == "spotify":
        title, web = "Spotify", f"https://open.spotify.com/search/{q}"
        url = (f"intent://search/{q}#Intent;scheme=spotify;package=com.spotify.music;end" if android
               else f"spotify:search:{q}" if ios else web)
    elif service == "youtube":
        title, web = "YouTube", f"https://www.youtube.com/results?search_query={q}"
        url = (f"intent://www.youtube.com/results?search_query={q}#Intent;scheme=https;"
               f"package=com.google.android.youtube;end" if android else web)
    else:
        title, web = "YouTube Music", f"https://music.youtube.com/search?q={q}"
        url = (f"intent://music.youtube.com/search?q={q}#Intent;scheme=https;"
               f"package=com.google.android.apps.youtube.music;end" if android else web)
    return _link(ctx, f"{title}: {query}", url, app=True)


def phone_call(ctx, number):
    num = _clean_number(number)
    if len(num) < 3:
        return "Telefon raqami noto'g'ri. Raqamni qayta so'ra."
    return _link(ctx, f"Qo'ng'iroq: {num}", f"tel:{num}", app=True)


def phone_sms(ctx, number, text=""):
    num = _clean_number(number)
    if len(num) < 3:
        return "Telefon raqami noto'g'ri. Raqamni qayta so'ra."
    sep = "&" if ctx.client["os"] == "ios" else "?"
    url = f"sms:{num}" + (f"{sep}body={urllib.parse.quote(text)}" if text else "")
    return _link(ctx, f"SMS: {num}", url, app=True)


def phone_navigate(ctx, destination):
    url = "https://www.google.com/maps/dir/?api=1&destination=" + urllib.parse.quote(destination)
    return _link(ctx, f"Yo'nalish: {destination}", url, app=True)


def open_website(ctx, url):
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return _link(ctx, url.split("//", 1)[1].split("/")[0], url)


def youtube_search(ctx, query):
    return _link(ctx, f"YouTube: {query}",
                 "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))


def google_search(ctx, query):
    return _link(ctx, f"Google: {query}", "https://www.google.com/search?q=" + urllib.parse.quote(query))


# ======================= 3. TANISHUV, XOTIRA, ESLATMALAR =======================
def set_user_name(ctx, name):
    name = name.strip()
    name = name[:1].upper() + name[1:]
    person = Person.objects.filter(owner=ctx.user, name__iexact=name).first()
    if person is None:
        person = Person.objects.create(owner=ctx.user, name=name)
        ctx.request.session["person_id"] = person.id
        return f"Yangi odam ro'yxatga olindi: {name}."
    ctx.request.session["person_id"] = person.id
    facts = "; ".join(person.facts.values_list("text", flat=True)[:20]) or "hali yo'q"
    return f"{name} qaytib keldi (avval tanishgansizlar). U haqida ma'lumotlar: {facts}"


def remember_fact(ctx, fact):
    if not ctx.person:
        return "Avval odam bilan tanishish kerak."
    Fact.objects.create(person=ctx.person, text=fact)
    return "Eslab qolindi."


def list_facts(ctx):
    if not ctx.person:
        return "Odam tanishtirilmagan."
    items = list(ctx.person.facts.values_list("text", flat=True))
    return "; ".join(items) if items else "Hali hech narsa eslab qolinmagan."


def forget_fact(ctx, keyword):
    if not ctx.person:
        return "Odam tanishtirilmagan."
    deleted, _ = Fact.objects.filter(person=ctx.person, text__icontains=keyword).delete()
    return f"{deleted} ta ma'lumot o'chirildi." if deleted else "Bunday ma'lumot topilmadi."


_REPEAT_LABEL = {"daily": "har kuni", "weekdays": "ish kunlari", "weekly": "har hafta"}


def add_reminder(ctx, text, minutes=None, at=None, repeat=""):
    repeat = repeat if repeat in _REPEAT_LABEL else ""
    now = timezone.localtime()
    if minutes is not None:
        due = now + timedelta(minutes=float(minutes))
    elif at:
        try:
            due = timezone.make_aware(datetime.strptime(at, "%Y-%m-%d %H:%M"))
        except ValueError:
            return "Vaqt formati noto'g'ri, YYYY-MM-DD HH:MM bo'lishi kerak."
    else:
        return "Eslatma vaqti ko'rsatilmadi."
    if due <= now:
        return "Bu vaqt allaqachon o'tib ketgan."
    r = Reminder.objects.create(owner=ctx.user, person=ctx.person, text=text, due_at=due, repeat=repeat)
    extra = f", {_REPEAT_LABEL[repeat]} takrorlanadi" if repeat else ""
    return f"Eslatma #{r.id} saqlandi: {timezone.localtime(due):%Y-%m-%d %H:%M}{extra}."


def list_reminders(ctx):
    items = Reminder.objects.filter(owner=ctx.user, done=False)[:15]
    if not items:
        return "Kutilayotgan eslatmalar yo'q."
    return "\n".join(
        f"#{r.id}: {timezone.localtime(r.due_at):%d-%m %H:%M} — {r.text}"
        + (f" ({_REPEAT_LABEL[r.repeat]})" if r.repeat in _REPEAT_LABEL else " (har kuni, namoz vaqtiga qarab)" if r.repeat.startswith("pr:") else "")
        for r in items)


def cancel_reminder(ctx, reminder_id):
    deleted, _ = Reminder.objects.filter(id=reminder_id, owner=ctx.user, done=False).delete()
    return "Eslatma bekor qilindi." if deleted else "Bunday eslatma topilmadi."


def get_time(ctx):
    return timezone.localtime().strftime("Hozir %Y-%m-%d, soat %H:%M.")


# ======================= 4. REAL VAQT MA'LUMOTLARI =======================
def _weather_text(code):
    if code == 0: return "ochiq osmon"
    if code in (1, 2): return "qisman bulutli"
    if code == 3: return "bulutli"
    if code in (45, 48): return "tuman"
    if 51 <= code <= 57: return "mayda yomg'ir"
    if 61 <= code <= 67: return "yomg'ir"
    if 71 <= code <= 77: return "qor"
    if 80 <= code <= 82: return "jala"
    if code in (85, 86): return "qor yog'ishi"
    if code >= 95: return "momaqaldiroq"
    return "noma'lum"


def get_weather(ctx, city="Tashkent"):
    geo = _get_json("https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                    + urllib.parse.quote(city))
    if not geo.get("results"):
        return f"'{city}' shahri topilmadi."
    g = geo["results"][0]
    w = _get_json(
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={g['latitude']}&longitude={g['longitude']}"
        "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
        "&timezone=auto&forecast_days=2"
    )
    c, d = w["current"], w["daily"]
    return (f"{g['name']}: hozir {c['temperature_2m']}°C (his qilinishi {c['apparent_temperature']}°C), "
            f"{_weather_text(c['weather_code'])}, shamol {c['wind_speed_10m']} km/soat. "
            f"Bugun {d['temperature_2m_min'][0]}…{d['temperature_2m_max'][0]}°C, "
            f"yog'ingarchilik ehtimoli {d['precipitation_probability_max'][0]}%. "
            f"Ertaga {d['temperature_2m_min'][1]}…{d['temperature_2m_max'][1]}°C.")


_NEWS_EDITIONS = {
    "uz": "hl=uz&gl=UZ&ceid=UZ:uz",
    "ru": "hl=ru&gl=UZ&ceid=UZ:ru",
    "en": "hl=en&gl=UZ&ceid=UZ:en",
}


def parse_news(xml_text, limit=5):
    """Google News RSS dan sarlavhalar ro'yxati: [(sarlavha, manba)]."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        source = (item.findtext("source") or "").strip()
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].strip()
        if title:
            out.append((title, source))
        if len(out) >= limit:
            break
    return out


def get_news(ctx, topic="", lang="uz", count=5):
    """Yangiliklar. topic bo'sh bo'lsa — asosiy yangiliklar."""
    count = max(1, min(int(count or 5), 8))
    ed = _NEWS_EDITIONS.get(lang, _NEWS_EDITIONS["uz"])
    if topic.strip():
        url = f"https://news.google.com/rss/search?q={urllib.parse.quote(topic.strip())}&{ed}"
    else:
        url = f"https://news.google.com/rss?{ed}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Hayot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            items = parse_news(r.read().decode("utf-8"), count)
    except Exception:
        return "Yangiliklarni hozir olib bo'lmadi."
    if not items:
        return "Bu mavzu bo'yicha yangilik topilmadi."
    return "Yangiliklar:\n" + "\n".join(f"{i}. {t}" + (f" ({s})" if s else "") for i, (t, s) in enumerate(items, 1))


def _prayer_name(key):
    from .prayer import PRAYERS
    return PRAYERS[key][0]


def get_prayer_times(ctx, city="Tashkent", day=""):
    from .prayer import PRAYERS, day_times
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date() if day else timezone.localdate()
        t = day_times(city, d)
    except Exception:
        return "Namoz vaqtlarini hozir olib bo'lmadi."
    return f"{city}, {d:%d-%m-%Y}: " + ", ".join(f"{PRAYERS[k][0]} {v}" for k, v in t.items()) + "."


def prayer_reminder(ctx, prayer, city="Tashkent", minutes_before=0):
    """Har kuni namoz vaqtida (yoki oldin) eslatadi."""
    from .prayer import PRAYERS, next_prayer_due
    if prayer not in PRAYERS:
        return "Noma'lum namoz."
    minutes_before = max(0, min(int(minutes_before or 0), 120))
    try:
        due = next_prayer_due(prayer, city, minutes_before)
    except Exception:
        return "Namoz vaqtini hozir olib bo'lmadi."
    name = _prayer_name(prayer)
    text = (f"{name} namoziga {minutes_before} daqiqa qoldi" if minutes_before else f"{name} namozi vaqti kirdi")
    Reminder.objects.create(owner=ctx.user, person=ctx.person, text=text, due_at=due,
                            repeat=f"pr:{prayer}:{city}:{minutes_before}")
    return f"Har kuni eslataman: {text}. Birinchisi {timezone.localtime(due):%d-%m %H:%M} da."


class ImageResult(str):
    """Vosita natijasi: matn + AI ko'rishi kerak bo'lgan rasm (SharedFile id)."""
    file_id = None


def look_at_screen(ctx):
    """Kompyuter ekranining hozirgi holatini oladi; Hayot uni ko'rib tahlil qiladi."""
    r = run_remote(ctx, "look_screen", {}, timeout=40)
    if isinstance(r, str) and r.startswith("FILE:"):
        file_id = r[5:].partition("|")[0]
        out = ImageResult("Kompyuter ekranining hozirgi surati ilova qilindi. Uni ko'rib, foydalanuvchi so'raganiga javob ber.")
        out.file_id = int(file_id)
        return out
    return r


def send_file_to_pc(ctx, file_id=None):
    """Foydalanuvchi chatga biriktirgan faylni kompyuteriga (Yuklamalar\\Hayot) jo'natadi."""
    qs = SharedFile.objects.filter(owner=ctx.user, source="chat")
    sf = qs.filter(id=file_id).first() if file_id else qs.first()
    if not sf or not sf.path.exists():
        return "Yuborilgan fayl topilmadi (u 48 soatdan keyin o'chadi)."
    return run_remote(ctx, "receive_file", {"file_id": sf.id, "name": sf.name, "path": f"/agent/file/{sf.id}/"},
                      timeout=45)


def send_file_from_pc(ctx, query):
    """Kompyuterdan faylni topib, serverga yuklatadi va yuklab olish havolasini beradi."""
    r = run_remote(ctx, "upload_file", {"query": query}, timeout=70)
    if isinstance(r, str) and r.startswith("FILE:"):
        file_id, _, name = r[5:].partition("|")
        return _link(ctx, name, f"/files/{file_id}/")
    return r


def get_currency(ctx, codes=None):
    wanted = {c.upper() for c in (codes or ["USD", "EUR", "RUB"])}
    data = _get_json("https://cbu.uz/uz/arkhiv-kursov-valyut/json/")
    rows = [f"{x['Nominal']} {x['Ccy']} = {x['Rate']} so'm" for x in data if x["Ccy"] in wanted]
    if not rows:
        return "Bu valyutalar topilmadi."
    return f"Markaziy bank kursi ({data[0]['Date']}): " + "; ".join(rows)


# ======================= AI uchun ro'yxat =======================
LOCAL_FUNCS = {
    "open_website": open_website, "youtube_search": youtube_search, "google_search": google_search,
    "phone_open_app": phone_open_app, "phone_call": phone_call, "phone_play_music": phone_play_music, "phone_sms": phone_sms,
    "phone_navigate": phone_navigate,
    "set_user_name": set_user_name, "remember_fact": remember_fact, "forget_fact": forget_fact, "list_facts": list_facts,
    "add_reminder": add_reminder, "list_reminders": list_reminders,
    "cancel_reminder": cancel_reminder, "get_time": get_time,
    "get_weather": get_weather, "get_news": get_news, "send_file_from_pc": send_file_from_pc,
    "send_file_to_pc": send_file_to_pc, "look_at_screen": look_at_screen,
    "get_prayer_times": get_prayer_times, "prayer_reminder": prayer_reminder, "get_currency": get_currency,
}


def call_tool(ctx, name, args):
    """AI chaqirgan vositani bajaradi: serverda yoki foydalanuvchi kompyuterida."""
    if name in REMOTE_TOOLS:
        return run_remote(ctx, name, args)
    func = LOCAL_FUNCS.get(name)
    if not func:
        return "Noma'lum vosita."
    return func(ctx, **args)


def _tool(name, description, properties=None, required=None):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties or {},
                             "required": required or []}}


_str = {"type": "string"}


def build_tools(ctx):
    """AI ga beriladigan vositalar. Ilovalar ro'yxati foydalanuvchi kompyuteridan olinadi."""
    device = ctx.device
    apps = (device.apps if device else None) or []
    app_desc = ("Kompyuterdagi ilova nomi. Mavjudlari: " + ", ".join(apps)) if apps else \
        "Kompyuterdagi ilova nomi (kompyuter hozir ulanmagan)."
    _app = {"type": "string", "description": app_desc}

    return [
        _tool("open_app", "Foydalanuvchi kompyuteridagi ilovani ochadi.", {"name": _app}, ["name"]),
        _tool("close_app", "Foydalanuvchi kompyuteridagi ilovani yopadi.", {"name": _app}, ["name"]),
        _tool("open_website", "Saytni foydalanuvchining brauzerida ochadi.", {"url": _str}, ["url"]),
        _tool("youtube_search", "YouTube'da video qidiradi va foydalanuvchi brauzerida ochadi.",
              {"query": _str}, ["query"]),
        _tool("google_search", "Google qidiruv sahifasini foydalanuvchi brauzerida ochadi.",
              {"query": _str}, ["query"]),
        _tool("volume", "Kompyuter ovozini boshqaradi.",
              {"action": {"type": "string", "enum": ["up", "down", "mute", "set"]},
               "level": {"type": "integer", "description": "0-100, faqat action=set uchun"}}, ["action"]),
        _tool("media",
              "Kompyuterda ijro etilayotgan musiqa yoki videoni boshqaradi (YouTube, Spotify, pleyer). "
              "play_pause: 'to'xtat', 'pauza', 'davom ettir', 'qo'y', 'yoq'. next: 'keyingisi', "
              "'boshqa qo'shiq', 'o'tkaz', 'almashtir'. prev: 'oldingisi', 'orqaga qaytar'. "
              "Gap musiqa haqida bo'lsa, so'z noto'g'ri tanilgan bo'lsa ham shu vositani tanla.",
              {"action": {"type": "string", "enum": ["play_pause", "next", "prev"]}}, ["action"]),
        _tool("brightness", "Kompyuter ekrani yorug'ligini o'rnatadi (0-100).",
              {"level": {"type": "integer"}}, ["level"]),
        _tool("screenshot", "Kompyuter ekranining rasmini oladi va o'sha kompyuterda saqlaydi."),
        _tool("battery", "KOMPYUTER batareyasi holatini aytadi (telefon batareyasi tizim ko'rsatmasida berilgan)."),
        _tool("power_action",
              "Kompyuterni qulflash, uxlatish, o'chirish, qayta yoqish yoki o'chirishni bekor qilish. "
              "sleep, shutdown, restart uchun AVVAL foydalanuvchidan so'rab, u aniq 'ha' deganidan keyingina chaqir.",
              {"action": {"type": "string",
                          "enum": ["lock", "sleep", "shutdown", "restart", "cancel_shutdown"]}}, ["action"]),
        _tool("set_user_name", "Odam ismini aytganda yoki boshqa odam ekanini aytganda chaqir.",
              {"name": _str}, ["name"]),
        _tool("remember_fact", "Odam haqida muhim ma'lumotni doimiy xotiraga yozadi "
              "(yoshi, kasbi, qiziqishlari, iltimoslari va h.k.).", {"fact": _str}, ["fact"]),
        _tool("list_facts", "Foydalanuvchi haqida eslab qolingan hamma ma'lumotni ko'rsatadi ('meni nima eslaysan?')."),
        _tool("forget_fact", "Xotiradan kalit so'z bo'yicha ma'lumotni o'chiradi.", {"keyword": _str}, ["keyword"]),
        _tool("add_reminder", "Eslatma qo'yadi. Yoki minutes (hozirdan necha daqiqa keyin), "
              "yoki at ('YYYY-MM-DD HH:MM', Toshkent vaqti) ber. Takrorlanuvchi bo'lsa repeat ber: "
              "daily (har kuni), weekdays (dushanbadan jumagacha), weekly (har hafta; at — birinchi marta).",
              {"text": _str, "minutes": {"type": "number"}, "at": _str,
               "repeat": {"type": "string", "enum": ["daily", "weekdays", "weekly"]}}, ["text"]),
        _tool("list_reminders", "Kutilayotgan eslatmalar ro'yxati."),
        _tool("cancel_reminder", "Eslatmani raqami bo'yicha bekor qiladi.",
              {"reminder_id": {"type": "integer"}}, ["reminder_id"]),
        _tool("get_time", "Hozirgi sana va vaqt."),
        _tool("get_weather", "Ob-havo: hozirgi va ertangi. Shahar nomini inglizcha ber (Tashkent, Samarkand).",
              {"city": _str}),
        _tool("get_news", "Yangiliklar (Google News). topic — mavzu (bo'sh bo'lsa asosiy yangiliklar), "
                          "lang — uz/ru/en. 3-5 ta sarlavhani qisqa, ovozda aytishga qulay qilib ayt; "
                          "ro'yxat belgilarisiz, jumlalar bilan.",
              {"topic": _str, "lang": {"type": "string", "enum": ["uz", "ru", "en"]},
               "count": {"type": "integer"}}),
        _tool("get_prayer_times", "Namoz vaqtlari (bomdod, peshin, asr, shom, xufton). Shahar nomi inglizcha "
                                  "(Tashkent, Samarkand, Bukhara...). day — YYYY-MM-DD, bo'sh bo'lsa bugun.",
              {"city": _str, "day": _str}),
        _tool("prayer_reminder", "Har kuni namoz vaqtida eslatadi (vaqt har kuni o'zgarib turadi). "
                                 "prayer: fajr/sunrise/dhuhr/asr/maghrib/isha; minutes_before — necha daqiqa oldin.",
              {"prayer": {"type": "string", "enum": ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]},
               "city": _str, "minutes_before": {"type": "integer"}}, ["prayer"]),
        _tool("look_at_screen", "KOMPYUTER ekraniga qaraydi va hozir nima ko'rinayotganini ko'radi ('ekranimda nima bor', "
                                "'mana bu xatoni tushuntir', 'shu jadvalni tekshir'). Telefon ekranini ko'ra olmaydi."),
        _tool("send_file_to_pc", "Foydalanuvchi chatga biriktirgan faylni uning KOMPYUTERIGA jo'natadi. Faqat "
                                 "'kompyuterga yubor/saqla' deganda chaqir. file_id — faylning id raqami "
                                 "(aytilmasa, eng oxirgisi).",
              {"file_id": {"type": "integer"}}),
        _tool("send_file_from_pc", "Foydalanuvchi kompyuteridagi faylni (Ish stoli, Hujjatlar, Yuklamalar, Rasmlar) "
                                   "topib, unga yuklab olish havolasi sifatida yuboradi. query — fayl nomidagi "
                                   "kalit so'zlar (masalan 'hisobot', 'skrinshot', 'pasport'). Eng yangisi tanlanadi. "
                                   "Natijada havola ekranda chiqadi — buni qisqa ayt.",
              {"query": _str}, ["query"]),
        _tool("get_currency", "O'zbekiston Markaziy banki valyuta kursi.",
              {"codes": {"type": "array", "items": _str, "description": "Masalan ['USD','EUR']"}}),
    ] + (phone_tools() if ctx.on_phone else [])


def phone_tools():
    """Foydalanuvchi telefondan yozayotganda qo'shiladigan vositalar."""
    return [
        _tool("phone_open_app", "Foydalanuvchi TELEFONIDAGI ilovani ochadi.",
              {"app": {"type": "string", "enum": list(PHONE_APPS),
                       "description": "; ".join(f"{k} = {v[0]}" for k, v in PHONE_APPS.items())}}, ["app"]),
        _tool("phone_play_music", "Telefonda musiqa ilovasida qo'shiq/ijrochi qidiradi va ochadi "
              "('Spotify'da Shahzoda qo'y'). Ilova qidiruv natijasini ochadi, qo'shiqni foydalanuvchi bosadi — buni ayt. "
              "Xizmat aytilmasa youtube_music.",
              {"query": _str, "service": {"type": "string", "enum": ["youtube_music", "spotify", "youtube"]}},
              ["query"]),
        _tool("phone_call", "Telefondan raqamga qo'ng'iroq qilishni tayyorlaydi (foydalanuvchi "
              "qo'ng'iroq tugmasini o'zi bosadi). Raqamni faqat foydalanuvchi aytsa ishlat, o'ylab topma.",
              {"number": {"type": "string", "description": "Masalan +998901234567"}}, ["number"]),
        _tool("phone_sms", "Telefonda SMS oynasini raqam va matn bilan ochadi (yuborishni foydalanuvchi o'zi bosadi).",
              {"number": _str, "text": _str}, ["number"]),
        _tool("phone_navigate", "Telefonda xaritani ochib, ko'rsatilgan joyga yo'nalish chizadi.",
              {"destination": {"type": "string", "description": "Manzil yoki joy nomi, masalan 'Chorsu bozori, Toshkent'"}},
              ["destination"]),
    ]
