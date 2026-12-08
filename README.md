# HAYOT AI

O'zbek tilida gaplashadigan, JARVIS uslubidagi ovozli sun'iy intellekt yordamchi.
Brauzerda ishlaydi (telefon va kompyuter), kerak bo'lsa kompyuteringizni ham boshqaradi.

Sayt: https://hayot-ai.uz

## Imkoniyatlari

- **Ovozli suhbat.** Mikrofon orqali gapirasiz, Hayot ovoz bilan javob beradi. Tillar: o'zbek, rus, ingliz (erkak ovozlar). Raqamlar o'zbekcha so'z bilan to'g'ri o'qiladi.
- **Xotira.** Siz haqingizdagi faktlar va tanishlaringiz eslab qolinadi; "Xotira" sahifasida ko'rish va o'chirish mumkin.
- **Eslatmalar.** Bir martalik va takrorlanuvchi (har kuni, haftada, namoz vaqti bo'yicha).
- **Namoz vaqtlari.** namoz-vaqti.uz dan olinadi, zaxira sifatida hisob-kitob ishlatiladi.
- **Yangiliklar, ob-havo, valyuta kursi.**
- **Musiqa.** Telefon va kompyuterda ijro (telefon brauzeri boshqa ilovalarni boshqara olmaydi).
- **Fayllar.** Chatga rasm, PDF va boshqa fayllarni biriktirib tahlil qildirish; kompyuter bilan fayl almashish.
- **Ekranni ko'rish.** Kompyuter ekranini agent orqali, telefonda skrinshot yoki kamera orqali.
- **Kompyuterni boshqarish (agent).** Ilova ochish, ovoz, skrinshot va boshqalar. Har bir ruxsat alohida yoqiladi.
- **Limit va obuna.** Kuniga 150 ta bepul xabar, Plus obunada ko'proq. Promokod bilan kirganlarga limit yo'q.
- **Uch tilli interfeys va admin panel** (uz / ru / en).

## Tuzilishi

```
core/            Django sozlamalari (prod_settings.py, serverda .env dan o'qiydi)
brain/           asosiy ilova
  assistant.py   Claude bilan suhbat, asboblar (tool-use) tsikli, TTS
  tools.py       Hayot ishlata oladigan asboblar (yangilik, eslatma, fayl, ekran...)
  limits.py      kunlik limit, obuna, promokod
  prayer.py      namoz vaqtlari
  speech.py      raqam va vaqtlarni ovozga tayyorlash
  files.py       fayllar (BASE_DIR/shared, faqat avtorizatsiya bilan beriladi)
  models.py, views.py, urls.py, admin.py, i18n.py, middleware.py
  templates/     sahifalar (chat, obuna, xotira, namoz, ...)
  migrations/
agent.py         kompyuterda ishlaydigan agent (serverdan buyruq oladi)
build_agent.py   agent.py dan HayotAgent.exe yig'adi
deploy/          Caddyfile, hayot.service, env.example
DEPLOY.md        serverga joylash qo'llanmasi
```

## Texnologiyalar

Python, Django 5, Anthropic Claude API, edge-tts, Web Speech API, SQLite, gunicorn, Caddy.

## Mahalliy ishga tushirish

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
set ANTHROPIC_API_KEY=...       # Linux/macOS: export ANTHROPIC_API_KEY=...
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Brauzerda http://127.0.0.1:8000 ni oching.

## Serverga joylash

To'liq qadamlar: [DEPLOY.md](DEPLOY.md). Yangilash:

```bash
cd /srv/hayot
sudo -u hayot git pull
sudo -u hayot .venv/bin/pip install -r requirements.txt   # kutubxona o'zgargan bo'lsa
sudo -u hayot .venv/bin/python manage.py migrate          # yangi migratsiya bo'lsa
systemctl restart hayot
```

## Sozlamalar (serverdagi `.env`)

`.env` faylini hech qachon GitHub'ga yubormang. Namuna: `deploy/env.example`.

| O'zgaruvchi | Vazifasi |
|---|---|
| `ANTHROPIC_API_KEY` | Claude API kaliti |
| `HAYOT_PROMO_CODES` | Promokodlar (vergul bilan). Shu kod bilan kirganlarga limit yo'q. Ixtiyoriy |
| `HAYOT_DAILY_LIMIT` | Bepul kunlik limit (standart 150) |
| `HAYOT_PLUS_DAILY_LIMIT` | Plus obuna kunlik limiti (standart 1000) |
| `HAYOT_PLAN_PRICE` | Obuna narxi (so'm) |
| `HAYOT_PLAN_DAYS` | Obuna muddati, kun (standart 30) |
| `HAYOT_PAY_CARD` | To'lov kartasi raqami |
| `HAYOT_PAY_HOLDER` | Karta egasi |

Eski `HAYOT_INVITE_CODE` ham promokod sifatida ishlaydi.

## Limit va to'lov tartibi

1. Bepul foydalanuvchi kuniga 150 ta xabar yuboradi; limit yarim tunda (Toshkent vaqti) yangilanadi.
2. Limit tugasa, Hayot keyingi limitgacha qolgan vaqtni va obuna taklifini ko'rsatadi.
3. Foydalanuvchi "Obuna va limit" sahifasida kartaga to'lab, chek rasmini yuboradi.
4. Admin panelida (`/admin/` → To'lov arizalari) arizani tasdiqlasangiz, Plus obuna yoqiladi.

To'lov avtomatik tekshirilmaydi. Avtomatlashtirish uchun Payme, Click yoki Uzum ulash kerak.

## Kompyuter agenti

1. Saytda "Qurilmalar" sahifasidan agentni yuklab oling va kompyuterda ishga tushiring.
2. Brauzerda ulanishni tasdiqlang.
3. Kerakli ruxsatlarni yoqing. Fayl, ekran ko'rish va quvvat (o'chirish) ruxsatlari sukut bo'yicha o'chiq.

`agent.py` o'zgarsa: `python build_agent.py`, so'ng `downloads/HayotAgent.exe` ni GitHub'ga yuborib, kompyuterdagi eski faylni almashtiring.

## Xavfsizlik

- `.env`, API kalit, `SECRET_KEY` va karta ma'lumotlari repoda bo'lmasligi kerak.
- Anthropic konsolida oylik sarflash chegarasini o'rnating.
- Ro'yxatdan o'tish soatiga IP boshiga 12 ta bilan cheklangan.
- Yuklangan fayllar `media` dan tashqarida saqlanadi; 48 soatdan keyin o'chiriladi (ekran suratlari 1 soat, to'lov cheklari 90 kun).

## Reja

- Telefonga o'rnatiladigan ilova (PWA)
- Kirill o'zbek va qoraqalpoq tillari
- Avtomatik to'lov (Payme / Click / Uzum)