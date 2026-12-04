"""Ovozga o'tkazishdan oldin matnni tayyorlash: raqamlarni so'zga aylantiradi,
shunda "12 350 000" ni ovoz "o'n ikki million uch yuz ellik ming" deb to'g'ri o'qiydi."""
import re

_ONES = ["", "bir", "ikki", "uch", "to'rt", "besh", "olti", "yetti", "sakkiz", "to'qqiz"]
_TENS = ["", "o'n", "yigirma", "o'ttiz", "qirq", "ellik", "oltmish", "yetmish", "sakson", "to'qson"]
_SCALES = [(10 ** 12, "trillion"), (10 ** 9, "milliard"), (10 ** 6, "million"), (1000, "ming")]
_SEP = "[   ]"


def _below_1000(n):
    parts = []
    h, r = divmod(n, 100)
    if h:
        parts.append(("" if h == 1 else _ONES[h] + " ") + "yuz")
    t, o = divmod(r, 10)
    if t:
        parts.append(_TENS[t])
    if o:
        parts.append(_ONES[o])
    return " ".join(parts)


def uz_number(n):
    """Butun son -> o'zbekcha so'z (lotin)."""
    if n == 0:
        return "nol"
    parts = []
    for size, name in _SCALES:
        q, n = divmod(n, size)
        if q:
            # "ming" oldiga "bir" qo'shilmaydi: 1000 -> "ming"; 1 000 000 -> "bir million"
            parts.append(("" if (size == 1000 and q == 1) else _below_1000(q) + " ") + name)
    if n:
        parts.append(_below_1000(n))
    return " ".join(p.strip() for p in parts)


def _digits_one_by_one(s):
    return " ".join("nol" if c == "0" else _ONES[int(c)] for c in s)


def _num_token(raw, uz=True):
    s = re.sub(_SEP, "", raw)
    if len(s) > 12 or (len(s) > 1 and s.startswith("0")):   # telefon, hisob raqami: raqamma-raqam
        return _digits_one_by_one(s)
    return uz_number(int(s))


def speakable(text, lang="uz"):
    """TTS uchun matn. uz: raqamlar so'zga; ru/en: faqat 12 350 000 -> 12350000."""
    group = rf"\d{{1,3}}(?:{_SEP}\d{{3}})+(?!\d)"
    if lang != "uz":
        return re.sub(group, lambda m: re.sub(_SEP, "", m.group(0)), text)

    # Telefon raqami (+998 90 123 45 67): raqamma-raqam
    text = re.sub(r"\+\d[\d \-()]{7,}\d", lambda m: "plyus " + _digits_one_by_one(re.sub(r"\D", "", m.group(0))), text)
    # Soat: 15:30 -> "o'n besh o'ttiz", 9:00 -> "to'qqiz"
    text = re.sub(r"(?<![\d:])(\d{1,2}):(\d{2})(?![\d:])",
                  lambda m: uz_number(int(m.group(1))) + ("" if m.group(2) == "00" else " " + uz_number(int(m.group(2)))), text)
    # Foiz: 12% / 12,5%
    def pct(m):
        return decimal(m.group(1), m.group(2)) + " foiz"

    def decimal(whole, frac):
        out = _num_token(whole)
        if frac:
            out += " butun " + (_digits_one_by_one(frac) if frac.startswith("0") else uz_number(int(frac)))
        return out

    num = rf"(\d{{1,3}}(?:{_SEP}\d{{3}})+|\d+)(?:[.,](\d+))?"
    text = re.sub(num + r"\s?%", pct, text)
    text = re.sub(r"(?<![\w.])" + num + r"(?![\w])", lambda m: decimal(m.group(1), m.group(2)), text)
    # Raqam+so'z yopishgan holatlar: 5-xona, 10ta
    text = re.sub(r"(?<![\w])(\d+)(?=[-a-zA-Z'’])", lambda m: _num_token(m.group(1)), text)
    return text
