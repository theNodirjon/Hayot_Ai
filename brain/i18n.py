"""Tillar: o'zbek, rus, ingliz. Foydalanuvchi tanlagan til cookie ('hayot_lang') va so'rov
parametri ('til') orqali keladi. Hayotning javobi, ovozi va eslatmalari shu tilda bo'ladi."""

DEFAULT_LANG = "uz"
COOKIE = "hayot_lang"

LANGS = {
    "uz": {
        "name": "O'zbekcha",
        "prompt": "o'zbek tilida (lotin yozuvida)",
        "voice": "uz-UZ-SardorNeural",   # ayol ovozi: uz-UZ-MadinaNeural
        "fallback": [],
        "speech": "uz-UZ",
    },
    "ru": {
        "name": "Русский",
        "prompt": "rus tilida (на русском языке)",
        "voice": "ru-RU-DmitryNeural",   # ayol ovozi: ru-RU-SvetlanaNeural
        # Dmitriy serverdan "No audio was received" bersa: ko'p tilli erkak ovozlari rus tilida ham gapiradi
        "fallback": ["en-US-AndrewMultilingualNeural", "en-US-BrianMultilingualNeural"],
        "speech": "ru-RU",
    },
    "en": {
        "name": "English",
        "prompt": "ingliz tilida (in English)",
        "voice": "en-US-GuyNeural",      # ayol ovozi: en-US-JennyNeural
        "fallback": ["en-US-ChristopherNeural", "en-US-EricNeural"],
        "speech": "en-US",
    },
}


# ---- Admin paneli uchun: matn joriy tilga qarab (uz / ru / en) tanlanadi ----
from django.utils import translation as _translation
from django.utils.functional import lazy as _lazy


def _pick(uz, ru, en):
    code = (_translation.get_language() or DEFAULT_LANG)[:2]
    return {"ru": ru, "en": en}.get(code, uz)


L = _lazy(_pick, str)   # L("Kunlik limit", "Дневной лимит", "Daily limit")


def get_lang(request) -> str:
    code = (request.GET.get("til") or request.COOKIES.get(COOKIE) or DEFAULT_LANG).strip().lower()
    return code if code in LANGS else DEFAULT_LANG


# Hayot tinglash paytida aytadigan qisqa iboralar (har safar tasodifiy bittasi tanlanadi).
# Matnni o'zgartirsangiz, yangi ovoz fayli o'zi yaratiladi.
PHRASES = {
    "uz": {
        "wake": ["Labbay, eshitaman.", "Ha, sizni eshityapman.", "Labbay, xizmatingizdaman."],
        "still": ["Men hali ham sizni tinglayapman.", "Eshityapman, gapiravering."],
        "bye": ["Mayli, kerak bo'lsam chaqiring.", "Yaxshi, kerak bo'lsam, Hayot deng."],
    },
    "ru": {
        "wake": ["Слушаю вас.", "Да, я слушаю.", "К вашим услугам."],
        "still": ["Я всё ещё вас слушаю.", "Слушаю, говорите."],
        "bye": ["Хорошо, позовите, если понадоблюсь.", "Ладно, скажите «Хаят», когда понадоблюсь."],
    },
    "en": {
        "wake": ["Yes, I'm listening.", "I'm here, go ahead.", "At your service."],
        "still": ["I'm still listening.", "Go ahead, I'm listening."],
        "bye": ["Alright, call me if you need me.", "Okay, just say Hayot when you need me."],
    },
}

# Eslatma ovozi: {name} — murojaat, {text} — eslatma matni
REMINDER = {
    "uz": "{name}, eslatma: {text}.",
    "ru": "{name}, напоминание: {text}.",
    "en": "{name}, reminder: {text}.",
}
ADDRESS = {"uz": "Hurmatli foydalanuvchi", "ru": "Уважаемый пользователь", "en": "Dear user"}
NO_ANSWER = {
    "uz": "Kechirasiz, javob tayyorlay olmadim.",
    "ru": "Извините, я не смог подготовить ответ.",
    "en": "Sorry, I couldn't come up with an answer.",
}
