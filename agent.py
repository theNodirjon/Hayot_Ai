"""
HAYOT yordamchi dasturi — har bir foydalanuvchi kompyuterida ishlaydi.

Serverdan buyruqlarni oladi ("Telegramni och", "ovozni pasaytir" va h.k.),
ularni SHU kompyuterda bajaradi va natijani serverga qaytaradi.

Oddiy foydalanuvchi uchun: faylni ikki marta bosing. Brauzerda "Ruxsat berasizmi?"
sahifasi ochiladi, "Ruxsat berish" ni bosasiz — tamom. Dastur kompyuter yonganda
o'zi ishga tushadigan bo'lib sozlanadi.

Qo'shimcha imkoniyatlar:
    python agent.py --server https://hayot.sizning-domen.uz   (boshqa serverga ulash)
    python agent.py --token KALIT                              (qo'lda kalit bilan ulash)
    python agent.py --no-autostart                             (avtomatik ishga tushishni o'chirish)
    python agent.py --unlink                                   (kompyuterni Hayot'dan uzish)

Faqat Python'ning o'zi kerak. Skrinshot uchun ixtiyoriy: pip install pillow
"""

import argparse
import ctypes
import json
import logging
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

# Sayt bu qatorni yuklab berishda o'z manziliga almashtiradi (build_agent.py ham).
DEFAULT_SERVER = "https://hayot-ai.uz"

IS_WINDOWS = platform.system() == "Windows"
FROZEN = getattr(sys, "frozen", False)          # PyInstaller bilan .exe qilinganmi
HERE = Path(sys.executable if FROZEN else __file__).resolve().parent
# Sozlamalar, jurnal va dasturning o'zi Windows'ning maxsus papkasida turadi:
# %LOCALAPPDATA%\Hayot. Yuklanmalar yoki loyiha papkasi toza qoladi va u yerdan
# faylni o'chirib yuborsangiz ham Hayot ishlashda davom etadi.
DATA_DIR = (Path(os.environ["LOCALAPPDATA"]) / "Hayot") if os.environ.get("LOCALAPPDATA") else HERE
CONFIG_FILE = DATA_DIR / "agent_config.json"
LOG_FILE = DATA_DIR / "agent.log"
LOG_MAX_BYTES = 256 * 1024   # jurnal shundan oshsa, eskisi o'chiriladi (hajm cheksiz o'smaydi)

POLL_EVERY = 1.0      # soniya: serverdan buyruq so'rash oralig'i
APPS_EVERY = 60       # soniya: ilovalar ro'yxatini serverga yuborish oralig'i

log = logging.getLogger("hayot")


# ======================= Ruxsat etilgan ilovalar =======================
# Xavfsizlik uchun Hayot faqat shu ro'yxatdagi ilovalarni ocha/yopa oladi.
# O'zingiznikini qo'shing: "nomi": (ochish_buyrug'i_yoki_yo'li, yopish_uchun_jarayon_nomi)
#
# Ochish yo'li bitta qator yoki bir nechta variantli ro'yxat bo'lishi mumkin.
# Hech biri topilmasa, Hayot Windows reyestri va Pusk menyusidagi yorliqlardan qidiradi.
APPS = {
    "yandex": ([
        r"%LOCALAPPDATA%\Yandex\YandexBrowser\Application\browser.exe",
        r"%PROGRAMFILES%\Yandex\YandexBrowser\Application\browser.exe",
        r"%PROGRAMFILES(X86)%\Yandex\YandexBrowser\Application\browser.exe",
        "lnk:Yandex",
    ], "browser.exe"),
    "chrome": ("chrome", "chrome.exe"),
    "edge": ("msedge", "msedge.exe"),
    "telegram": ([
        r"%APPDATA%\Telegram Desktop\Telegram.exe",
        r"%LOCALAPPDATA%\Telegram Desktop\Telegram.exe",
        r"%PROGRAMFILES%\Telegram Desktop\Telegram.exe",
        "lnk:Telegram",
    ], "Telegram.exe"),
    "vscode": ("code", "Code.exe"),
    "bloknot": ("notepad", "notepad.exe"),
    "kalkulyator": ("calc", "CalculatorApp.exe"),
    "fayllar": ("explorer", None),
    "kamera": ("microsoft.windows.camera:", "WindowsCamera.exe"),
    "word": ("winword", "WINWORD.EXE"),
    "excel": ("excel", "EXCEL.EXE"),
    "sozlamalar": ("ms-settings:", "SystemSettings.exe"),
}


# ======================= Buyruqlar =======================
def open_app(name):
    name = str(name).lower().strip()
    if name not in APPS:
        return False, f"'{name}' ruxsat etilgan ro'yxatda yo'q. Mavjudlari: {', '.join(APPS)}."
    target = _resolve_app(APPS[name][0], APPS[name][1])
    if not target:
        return False, (f"{name} shu kompyuterda topilmadi. agent.py ichidagi APPS ro'yxatiga "
                       f"uning to'liq yo'lini yozing.")
    try:
        if os.path.exists(target):
            os.startfile(target)
        else:  # buyruq (notepad, chrome) yoki URI (ms-settings:)
            subprocess.Popen(f'start "" "{target}"', shell=True)
    except OSError as e:
        return False, f"{name}ni ochib bo'lmadi: {e}"
    return True, f"{name} ochildi."


def _start_menu_dirs():
    for env in ("APPDATA", "PROGRAMDATA"):
        base = os.environ.get(env)
        if base:
            yield Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    yield Path(os.environ.get("USERPROFILE", "")) / "Desktop"
    yield Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"


def _find_shortcut(keyword):
    """Pusk menyusi va ish stolidagi yorliqlardan nomida keyword bor .lnk ni qidiradi."""
    kw = keyword.lower()
    for d in _start_menu_dirs():
        if not d.is_dir():
            continue
        for lnk in d.rglob("*.lnk"):
            n = lnk.stem.lower()
            if kw in n and "uninstall" not in n and "o'chirish" not in n:
                return str(lnk)
    return None


def _from_registry(exe):
    """Windows reyestridagi App Paths bo'limidan dastur yo'lini topadi."""
    if not IS_WINDOWS or not exe:
        return None
    import winreg
    key_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, key_path) as k:
                val = os.path.expandvars(winreg.QueryValue(k, None)).strip('"')
                if val and os.path.exists(val):
                    return val
        except OSError:
            pass
    return None


def _resolve_app(spec, exe):
    """Ilovaning haqiqatan mavjud ochish yo'lini qaytaradi, topilmasa None."""
    candidates = spec if isinstance(spec, list) else [spec]
    commands = []
    for c in candidates:
        if c.startswith("lnk:"):
            continue
        p = os.path.expandvars(c)
        if "\\" in p or "/" in p:      # to'liq yo'l: faqat mavjud bo'lsa olamiz
            if os.path.exists(p):
                return p
        else:                           # buyruq yoki URI
            commands.append(p)
    found = _from_registry(exe)
    if found:
        return found
    for c in candidates:
        if c.startswith("lnk:"):
            found = _find_shortcut(c[4:])
            if found:
                return found
    return commands[0] if commands else None


def close_app(name):
    name = str(name).lower().strip()
    if name not in APPS or not APPS[name][1]:
        return False, f"'{name}'ni yopib bo'lmaydi."
    r = subprocess.run(["taskkill", "/IM", APPS[name][1], "/F"], capture_output=True, text=True)
    if r.returncode == 0:
        return True, f"{name} yopildi."
    return False, f"{name} ochiq emas edi yoki yopilmadi."


VK_VOLUME_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP = 0xAD, 0xAE, 0xAF
VK_NEXT, VK_PREV, VK_PLAY_PAUSE = 0xB0, 0xB1, 0xB3


def _press(vk, times=1):
    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


# ---- Windows ovoz tizimi (Core Audio) orqali aniq ovoz darajasi ----
class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        import uuid
        u = uuid.UUID(text)
        super().__init__(u.fields[0], u.fields[1], u.fields[2])
        self.Data4[:] = list(u.bytes[8:])


def _com(obj, index, *argtypes):
    """COM obyektining vtable dagi index-metodini chaqiriladigan funksiyaga aylantiradi."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    fn = proto(vtbl[index])
    return lambda *args: fn(obj, *args)


class _EndpointVolume:
    """Asosiy karnay ovozi (IAudioEndpointVolume). with bilan ishlatiladi."""

    def __enter__(self):
        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)
        self._objs = []
        enum = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(_GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 1,
                                    ctypes.byref(_GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")),
                                    ctypes.byref(enum))
        if hr != 0:
            raise OSError(f"CoCreateInstance xatosi {hr}")
        self._objs.append(enum)
        dev = ctypes.c_void_p()
        _com(enum, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(0, 1, ctypes.byref(dev))
        self._objs.append(dev)
        vol = ctypes.c_void_p()
        _com(dev, 3, ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p,
             ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(_GUID("5CDF2C82-841E-4546-9722-0CF74078229A")),
                                              1, None, ctypes.byref(vol))
        self._objs.append(vol)
        self.vol = vol
        return self

    def get(self):
        v = ctypes.c_float()
        _com(self.vol, 9, ctypes.POINTER(ctypes.c_float))(ctypes.byref(v))
        return v.value

    def set(self, value):
        _com(self.vol, 7, ctypes.c_float, ctypes.c_void_p)(max(0.0, min(1.0, value)), None)

    def set_mute(self, mute):
        _com(self.vol, 14, ctypes.c_int, ctypes.c_void_p)(1 if mute else 0, None)

    def __exit__(self, *exc):
        for o in reversed(self._objs):
            if o:
                _com(o, 2)()   # Release
        return False


def get_volume():
    with _EndpointVolume() as v:
        return v.get()


def set_volume(value):
    with _EndpointVolume() as v:
        v.set(value)
        if value > 0:
            v.set_mute(False)


def volume(action, level=None):
    _duck["saved"] = None   # foydalanuvchi ovozni o'zi o'zgartirdi — eski darajani qaytarmaymiz
    if action == "set":
        level = max(0, min(100, int(level if level is not None else 50)))
    try:
        cur = get_volume()
        if action == "set":
            set_volume(level / 100)
            return True, f"Ovoz {level}% ga qo'yildi."
        if action == "up":
            set_volume(cur + 0.1)
            return True, f"Ovoz {round(min(1, cur + 0.1) * 100)}% ga ko'tarildi."
        if action == "down":
            set_volume(cur - 0.1)
            return True, f"Ovoz {round(max(0, cur - 0.1) * 100)}% ga pasaytirildi."
    except Exception as e:  # Core Audio ishlamasa — eski usul (tugmalar)
        log.warning("Core Audio ishlamadi (%s), tugmalar bilan boshqaraman.", e)
        if action == "set":
            _press(VK_VOLUME_DOWN, 50)
            _press(VK_VOLUME_UP, round(level / 2))
            return True, f"Ovoz {level}% ga qo'yildi."
        if action == "up":
            _press(VK_VOLUME_UP, 5)
            return True, "Ovoz ~10% ko'tarildi."
        if action == "down":
            _press(VK_VOLUME_DOWN, 5)
            return True, "Ovoz ~10% pasaytirildi."
    if action == "mute":
        _press(VK_VOLUME_MUTE)
        return True, "Ovoz o'chirildi/yoqildi."
    return False, "Noma'lum amal."


# ---- Hayot tinglayotganda musiqa ovozini vaqtincha pasaytirish ----
DUCK_TO = 0.25        # joriy ovozning shu qismigacha pasayadi
DUCK_MIN = 0.12       # ovoz shundan past bo'lsa, tegmaymiz
DUCK_MAX_SECONDS = 45  # brauzer "qaytar" demay qolsa, shuncha vaqtdan keyin o'zi qaytaradi
_duck = {"saved": None, "until": 0.0}


def duck(on=True):
    if on:
        _duck["until"] = time.time() + DUCK_MAX_SECONDS
        if _duck["saved"] is not None:
            return True, "Ovoz allaqachon pasaytirilgan."
        cur = get_volume()
        if cur <= DUCK_MIN:
            return True, "Ovoz baribir past."
        _duck["saved"] = cur
        set_volume(max(DUCK_MIN / 2, cur * DUCK_TO))
        return True, "Tinglash uchun ovoz pasaytirildi."
    return unduck()


def unduck():
    saved = _duck["saved"]
    if saved is None:
        return True, "Ovoz o'zgartirilmagan edi."
    _duck["saved"] = None
    set_volume(saved)
    return True, "Ovoz avvalgi holiga qaytdi."


def media(action):
    keys = {"play_pause": VK_PLAY_PAUSE, "next": VK_NEXT, "prev": VK_PREV}
    if action not in keys:
        return False, "Noma'lum amal."
    _press(keys[action])
    return True, {"play_pause": "Pauza/davom.", "next": "Keyingisi.", "prev": "Oldingisi."}[action]


def brightness(level):
    level = max(0, min(100, int(level)))
    cmd = ("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods)"
           f".WmiSetBrightness(1,{level})")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True)
    if r.returncode != 0:
        return False, "Yorug'likni o'zgartirib bo'lmadi (odatda bu faqat noutbuk ekranida ishlaydi)."
    return True, f"Ekran yorug'ligi {level}% ga qo'yildi."


def screenshot():
    try:
        from PIL import ImageGrab
    except ImportError:
        return False, "Skrinshot uchun kompyuterda Pillow o'rnatilmagan (pip install pillow)."
    folder = Path.home() / "Pictures" / "Hayot"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"skrinshot_{datetime.now():%Y%m%d_%H%M%S}.png"
    ImageGrab.grab().save(path)
    os.startfile(path)
    return True, f"Skrinshot saqlandi: Rasmlar\\Hayot\\{path.name}"


# ======================= Fayl almashish =======================
SHARE = {"server": "", "token": ""}      # run() to'ldiradi
MAX_FILE = 25 * 1024 * 1024
SKIP_DIRS = {"node_modules", "appdata", "venv", ".venv", "__pycache__", "site-packages", "$recycle.bin"}


def _unique(path):
    if not path.exists():
        return path
    for i in range(2, 1000):
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
    return path


def receive_file(file_id, name, path):
    """Telefondan yuborilgan faylni Yuklamalar\\Hayot papkasiga saqlaydi."""
    folder = Path.home() / "Downloads" / "Hayot"
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c not in '<>:"/\\|?*' else "_" for c in str(name))[:150] or "fayl"
    target = _unique(folder / safe)
    req = urllib.request.Request(SHARE["server"].rstrip("/") + path,
                                 headers={"Authorization": f"Token {SHARE['token']}", "User-Agent": "HayotAgent/1.2"})
    with urllib.request.urlopen(req, timeout=60) as r, open(target, "wb") as out:
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
    log.info("Telefondan fayl keldi: %s", target)
    return True, f"Fayl saqlandi: Yuklamalar\\Hayot\\{target.name}"


def _search_roots():
    home = Path.home()
    roots = []
    for base in (home, home / "OneDrive"):
        for sub in ("Desktop", "Documents", "Downloads", "Pictures"):
            p = base / sub
            if p.is_dir() and p not in roots:
                roots.append(p)
    return roots


def find_file(query):
    """Nomida barcha so'zlar bor eng yangi fayl (Ish stoli, Hujjatlar, Yuklamalar, Rasmlar ichida)."""
    words = [w for w in str(query).lower().split() if w]
    if not words:
        return None
    best, best_time, seen = None, 0, 0
    for root in _search_roots():
        base_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in SKIP_DIRS
                           and len(Path(dirpath).parts) - base_depth < 4]
            for fn in filenames:
                seen += 1
                if seen > 30000:
                    return best
                low = fn.lower()
                if all(w in low for w in words):
                    p = Path(dirpath) / fn
                    try:
                        m = p.stat().st_mtime
                    except OSError:
                        continue
                    if m > best_time:
                        best, best_time = p, m
    return best


def look_screen():
    """Ekranning hozirgi suratini (diskka yozmasdan) serverga yuboradi; Hayot uni ko'radi."""
    try:
        from PIL import ImageGrab
    except ImportError:
        return False, "Ekranni olish uchun kompyuterda Pillow o'rnatilmagan."
    import io
    try:
        img = ImageGrab.grab(all_screens=True).convert("RGB")
    except Exception as e:
        return False, f"Ekranni olib bo'lmadi: {e}"
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    req = urllib.request.Request(
        SHARE["server"].rstrip("/") + "/agent/upload/", data=buf.getvalue(), method="POST",
        headers={"Authorization": f"Token {SHARE['token']}", "User-Agent": "HayotAgent/1.3",
                 "Content-Type": "application/octet-stream", "X-Filename": "ekran.jpg", "X-Kind": "screen"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode("utf-8"))
    return True, f"FILE:{data['id']}|{data['name']}"


def upload_file(query):
    """Kompyuterdan faylni topib, serverga yuboradi (telefon yuklab olishi uchun)."""
    p = find_file(query)
    if not p:
        return False, f"'{query}' bo'yicha fayl topilmadi (Ish stoli, Hujjatlar, Yuklamalar, Rasmlar)."
    size = p.stat().st_size
    if size > MAX_FILE:
        return False, f"'{p.name}' juda katta ({size // (1024 * 1024)} MB). Eng ko'pi 25 MB."
    req = urllib.request.Request(
        SHARE["server"].rstrip("/") + "/agent/upload/", data=p.read_bytes(), method="POST",
        headers={"Authorization": f"Token {SHARE['token']}", "User-Agent": "HayotAgent/1.2",
                 "Content-Type": "application/octet-stream", "X-Filename": urllib.parse.quote(p.name)})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode("utf-8"))
    return True, f"FILE:{data['id']}|{data['name']}"


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


def battery():
    s = _PowerStatus()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))
    if s.BatteryLifePercent == 255:
        return True, "Batareya topilmadi (stol kompyuteri bo'lishi mumkin)."
    zaryad = "quvvatlanmoqda" if s.ACLineStatus == 1 else "quvvatlanmayapti"
    return True, f"Batareya {s.BatteryLifePercent}%, {zaryad}."


def power_action(action):
    if action == "lock":
        subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
        return True, "Kompyuter qulflandi."
    if action == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return True, "Kompyuter uyqu rejimiga o'tmoqda."
    if action == "shutdown":
        subprocess.run(["shutdown", "/s", "/t", "60"])
        return True, "Kompyuter 60 soniyadan keyin o'chadi. Bekor qilish uchun 'bekor qil' deng."
    if action == "restart":
        subprocess.run(["shutdown", "/r", "/t", "60"])
        return True, "Kompyuter 60 soniyadan keyin qayta yonadi. Bekor qilish uchun 'bekor qil' deng."
    if action == "cancel_shutdown":
        r = subprocess.run(["shutdown", "/a"], capture_output=True, text=True)
        if r.returncode == 0:
            return True, "O'chirish bekor qilindi."
        return False, "Bekor qiladigan narsa yo'q edi."
    return False, "Noma'lum amal."


COMMANDS = {
    "open_app": open_app, "close_app": close_app, "volume": volume, "media": media,
    "brightness": brightness, "screenshot": screenshot, "battery": battery,
    "power_action": power_action, "duck": duck,
    "receive_file": receive_file, "upload_file": upload_file, "look_screen": look_screen,
}


def execute(tool, args, allowed=None):
    if allowed is not None and tool not in allowed:
        return False, "Bu amalga foydalanuvchi ruxsat bermagan."
    func = COMMANDS.get(tool)
    if not func:
        return False, f"Bu kompyuter '{tool}' buyrug'ini bilmaydi (agent.py ni yangilang)."
    if not IS_WINDOWS:
        return False, "Bu buyruq hozircha faqat Windows kompyuterlarida ishlaydi."
    try:
        return func(**(args or {}))
    except TypeError as e:
        return False, f"Buyruq parametrlari noto'g'ri: {e}"
    except Exception as e:
        return False, f"Xato: {e}"


def safe_unduck():
    try:
        unduck()
    except Exception as e:
        log.warning("Ovozni qaytarib bo'lmadi: %s", e)


# ======================= Server bilan aloqa =======================
class AuthError(Exception):
    pass


def request(server, token, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "HayotAgent/1.1"}
    if token:
        headers["Authorization"] = f"Token {token}"
    req = urllib.request.Request(
        server.rstrip("/") + path, data=data, method="POST" if data is not None else "GET",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise AuthError() from e
        raise


def run(server, token):
    log.info("Hayot yordamchi dasturi ishga tushdi. Server: %s", server)
    SHARE["server"], SHARE["token"] = server, token
    last_apps = 0.0
    delay = POLL_EVERY
    connected = False

    while True:
        try:
            body = None
            if time.time() - last_apps > APPS_EVERY:
                body = {"apps": list(APPS)}
            data = request(server, token, "/agent/poll/", body)
            if body is not None:
                last_apps = time.time()
            if not connected:
                log.info("Serverga ulandi. Buyruqlarni kutyapman...")
                connected = True
            delay = POLL_EVERY

            allowed = data.get("allowed")   # saytda yoqilgan ruxsatlar
            for cmd in data.get("commands", []):
                log.info("Buyruq: %s %s", cmd.get("tool"), cmd.get("args"))
                ok, result = execute(cmd.get("tool"), cmd.get("args"), allowed)
                log.info("  -> %s", result)
                request(server, token, "/agent/result/", {"id": cmd["id"], "ok": ok, "result": result})

        except AuthError:
            log.error("Bu kompyuter saytdan o'chirilgan. Qayta ulash uchun dasturni yana ishga tushiring.")
            cfg = load_config()
            cfg.pop("token", None)
            save_config(cfg)
            set_autostart(False)    # har yoqilganda ruxsat so'rab bezovta qilmasin
            notify("Bu kompyuter Hayot'dan uzildi (saytda o'chirilgan).\n\n"
                   "Qayta ulash uchun Hayot dasturini yana ishga tushiring.", error=True)
            return 1
        except KeyboardInterrupt:
            safe_unduck()
            log.info("To'xtatildi.")
            return 0
        except Exception as e:
            if connected:
                log.warning("Server bilan aloqa uzildi: %s. Qayta urinyapman...", e)
                connected = False
            delay = min(delay * 2, 30)

        if _duck["saved"] is not None and time.time() > _duck["until"]:
            safe_unduck()
        time.sleep(delay)


# ======================= Sozlamalar va avtomatik ishga tushish =======================
def load_config():
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def notify(text, error=False):
    """Foydalanuvchiga xabar oynasi (konsol bo'lmasa ham ko'rinadi)."""
    log.info(text.replace("\n\n", " "))
    if IS_WINDOWS:
        flags = 0x10 if error else 0x40          # xato / ma'lumot belgisi
        ctypes.windll.user32.MessageBoxW(0, text, "Hayot", flags | 0x40000)  # eng ustida


def startup_file():
    return (Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu"
            / "Programs" / "Startup" / "HayotAgent.vbs")


def installed_exe():
    """.exe ni doimiy joyga ko'chiradi, avtomatik ishga tushish o'shandan bo'ladi."""
    target = DATA_DIR / "HayotAgent.exe"
    current = Path(sys.executable).resolve()
    if current != target.resolve():
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            import shutil
            shutil.copy2(current, target)
        except OSError as e:
            log.warning("Dasturni %s ga ko'chirib bo'lmadi: %s", target, e)
            return current
    return target


def installed_script():
    """.py ni doimiy joyga ko'chiradi (yangi versiyani ishga tushirganda yangilanadi)."""
    target = DATA_DIR / "HayotAgent.py"
    current = Path(__file__).resolve()
    if current != target.resolve():
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            target.write_bytes(current.read_bytes())
        except OSError as e:
            log.warning("Dasturni %s ga ko'chirib bo'lmadi: %s", target, e)
            return current
    return target


def set_autostart(enable):
    if not IS_WINDOWS:
        log.info("Avtomatik ishga tushirish faqat Windows'da sozlanadi.")
        return
    path = startup_file()
    if not enable:
        path.unlink(missing_ok=True)
        log.info("Avtomatik ishga tushirish o'chirildi.")
        return
    if FROZEN:
        exe = installed_exe()
        run_line = f'sh.Run """{exe}""", 0, False'
        workdir = exe.parent
    else:
        # pythonw — qora oyna ochmasdan, fonda ishlaydi
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            exe = pythonw
        script = installed_script()
        run_line = f'sh.Run """{exe}"" ""{script}""", 0, False'
        workdir = script.parent
    path.write_text(
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f'sh.CurrentDirectory = "{workdir}"\r\n'
        f'{run_line}\r\n',
        encoding="utf-8",
    )
    log.info("Hayot kompyuter yonganda o'zi ishga tushadi (%s).", path)


_mutex = None


def already_running():
    """Dastur ikki marta ishga tushmasligi uchun (masalan, avtomatik + qo'lda)."""
    global _mutex
    if not IS_WINDOWS:
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _mutex = k32.CreateMutexW(None, False, "Local\\HayotAgentMutex")
    return ctypes.get_last_error() == 183   # ERROR_ALREADY_EXISTS


def release_mutex():
    global _mutex
    if _mutex:
        ctypes.windll.kernel32.CloseHandle(_mutex)
        _mutex = None


def relaunch_hidden():
    """.py qora oynada ochilgan bo'lsa, ulangandan keyin fonga (pythonw) o'tadi."""
    if not IS_WINDOWS or FROZEN or sys.stdout is None:
        return False
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        return False
    script = installed_script()
    release_mutex()
    subprocess.Popen([str(pythonw), str(script)], cwd=str(script.parent),
                     creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    return True


def pair(server):
    """Ruxsat orqali ulanish: brauzerda sahifa ochiladi, foydalanuvchi "Ruxsat berish" ni bosadi."""
    name = (platform.node() or "Kompyuter")[:100]
    try:
        data = request(server, None, "/agent/pair/start/", {"name": name})
    except Exception as e:
        notify(f"Hayot serveriga ulanib bo'lmadi:\n{server}\n\n{e}\n\n"
               "Internetni tekshirib, qayta urinib ko'ring.", error=True)
        return None

    url, code, secret = data["url"], data["code"], data["secret"]
    log.info("Brauzerda ruxsat so'ralmoqda. Kod: %s\n  Sahifa ochilmasa, shu manzilni oching: %s", code, url)
    webbrowser.open(url)

    deadline = time.time() + int(data.get("expires_in", 600))
    while time.time() < deadline:
        time.sleep(2)
        try:
            r = request(server, None, "/agent/pair/check/", {"secret": secret})
        except Exception as e:
            log.warning("Tekshirib bo'lmadi: %s", e)
            continue
        status = r.get("status")
        if status == "approved":
            return r
        if status == "denied":
            notify("Ruxsat berilmadi. Kompyuter Hayot'ga ulanmadi.", error=True)
            return None
        if status == "expired":
            break
    notify("Ruxsat kutish vaqti tugadi. Hayot dasturini qayta ishga tushiring.", error=True)
    return None


def setup_logging():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    from logging.handlers import RotatingFileHandler
    handlers = [RotatingFileHandler(LOG_FILE, maxBytes=LOG_MAX_BYTES, backupCount=1, encoding="utf-8")]
    if sys.stdout is not None:      # pythonw va .exe da konsol yo'q
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s",
                        datefmt="%H:%M:%S", handlers=handlers)


def main():
    p = argparse.ArgumentParser(description="HAYOT yordamchi dasturi")
    p.add_argument("--server", help="Server manzili, masalan https://hayot.example.uz")
    p.add_argument("--token", help="Qo'lda ulash uchun saytdan olingan kalit")
    p.add_argument("--autostart", action="store_true", help="Kompyuter yonganda o'zi ishga tushsin")
    p.add_argument("--no-autostart", action="store_true", help="Avtomatik ishga tushishni o'chirish")
    p.add_argument("--unlink", action="store_true", help="Kompyuterni Hayot'dan uzish")
    a = p.parse_args()

    setup_logging()
    if a.autostart or a.no_autostart:
        set_autostart(a.autostart)
        return 0

    cfg = load_config()
    if not cfg:
        # Eski versiya sozlamalarni dastur yonida saqlardi — ularni yangi joyga ko'chiramiz
        old = HERE / "agent_config.json"
        if old.exists() and old.resolve() != CONFIG_FILE.resolve():
            try:
                cfg = json.loads(old.read_text(encoding="utf-8"))
                save_config(cfg)
                log.info("Sozlamalar %s ga ko'chirildi. Eski faylni o'chirsangiz bo'ladi.", CONFIG_FILE)
            except (OSError, ValueError):
                cfg = {}
    if a.unlink:
        cfg.pop("token", None)
        save_config(cfg)
        set_autostart(False)
        log.info("Kompyuter Hayot'dan uzildi.")
        return 0

    if a.server:
        new_server = a.server.strip().rstrip("/")
        if cfg.get("server") and cfg["server"] != new_server:
            cfg.pop("token", None)      # boshqa serverning kaliti bu yerda ishlamaydi
        cfg["server"] = new_server
    elif "127.0.0.1" in cfg.get("server", "") or "localhost" in cfg.get("server", "") \
            or "duckdns.org" in cfg.get("server", ""):
        # Eski sinov manzili saqlangan bo'lsa, asosiy serverga o'tamiz (qayta ruxsat so'raladi)
        log.info("Eski manzil %s o'rniga %s ishlatiladi.", cfg["server"], DEFAULT_SERVER)
        cfg.pop("token", None)
        cfg["server"] = DEFAULT_SERVER
    cfg.setdefault("server", DEFAULT_SERVER)
    if a.token:
        cfg["token"] = a.token.strip()
    save_config(cfg)

    if already_running():
        notify("Hayot shu kompyuterda allaqachon ishlayapti.")
        return 0

    # Yangi versiyani qo'lda ishga tushirdingiz — avtomatik ishga tushadigan nusxa ham yangilanadi
    if IS_WINDOWS and cfg.get("token") and startup_file().exists():
        set_autostart(True)

    if not cfg.get("token"):
        result = pair(cfg["server"])
        if not result:
            return 1
        cfg["token"] = result["token"]
        save_config(cfg)
        set_autostart(True)
        who = result.get("user") or ""
        notify(f"Tayyor! Bu kompyuter {who + ' akkauntiga ' if who else ''}ulandi.\n\n"
               "Endi Hayot'ga \"Telegramni och\" deyishingiz mumkin. "
               "Kompyuter yonganda dastur o'zi ishga tushadi.")
        if relaunch_hidden():
            return 0    # endi fonda ishlaydi, bu oynani yopsa bo'ladi

    return run(cfg["server"], cfg["token"])


if __name__ == "__main__":
    sys.exit(main())
