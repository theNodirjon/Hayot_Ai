# Hayot'ni serverga joylash

Bu qo'llanma Hayot'ni internetdagi serverga qo'yish uchun. Shundan keyin boshqalar ham
o'z akkauntlari bilan kirib, undan foydalana oladi.

## Qanday ishlaydi

```
 Foydalanuvchi brauzeri  ──HTTPS──►  SERVER (Django)  ◄──── agent.py (har bir kompyuterda)
 (mikrofon, ovoz)                    suhbat, xotira,         "Telegramni och",
                                     ob-havo, eslatmalar     ovoz, skrinshot...
```

- **Server** suhbat, xotira, eslatmalar, ob-havo va valyuta bilan ishlaydi. Har bir odam o'z akkaunti bilan kiradi.
- **agent.py** har bir foydalanuvchi kompyuterida ishlaydi. Ilova ochish, ovoz, skrinshot kabi buyruqlarni serverdan olib, o'sha kompyuterda bajaradi.
- **Sayt va YouTube havolalari** foydalanuvchining o'z brauzerida ochiladi, shuning uchun telefonda ham ishlaydi.

---

## 0-qadam. Avval o'z kompyuteringizda sinab ko'ring

1. Yangi fayllarni loyihaga qo'ying (fayllar ro'yxati eng pastda).
2. Terminalda:
   ```
   python manage.py makemigrations brain
   python manage.py migrate
   python manage.py runserver
   ```
3. `http://127.0.0.1:8000` ni oching. Kirish sahifasi chiqadi, **Ro'yxatdan o'ting** ni bosing.
   (Kompyuteringizda taklif kodi so'ralmaydi.)
4. Yuqoridagi **"Kompyuter ulanmagan"** tugmasini bosing va **Qo'shish** ni bosing.
5. Chiqqan buyruqni **ikkinchi** terminal oynasida ishga tushiring:
   ```
   python agent.py --server http://127.0.0.1:8000 --token KALIT
   ```
6. Hayot'ga "Telegramni och" deng. Ishlasa, serverga o'tsangiz bo'ladi.

---

## 1-qadam. Server ijaraga oling

Istalgan **VPS** (virtual server) mos keladi. Talablari:
- **Ubuntu 24.04**
- kamida **1 GB RAM**, 1 ta protsessor, 20 GB disk

Masalan, xorijda Hetzner yoki DigitalOcean, O'zbekistonda mahalliy hosting kompaniyalarining
VPS tariflari. Bunday oddiy VPS odatda oyiga bir necha dollar turadi, aniq narxni o'zingiz
solishtirib ko'ring. Server ijaraga olingach, sizga **IP manzil** va **root paroli** (yoki SSH kaliti) beriladi.

## 2-qadam. Domen ulang

Mikrofon faqat **HTTPS** saytda ishlaydi, HTTPS uchun esa domen kerak.

- **Pullik domen** (masalan, `hayot.uz` yoki `.com`): domen sotuvchisining sozlamalarida
  **A yozuv** qo'shing: `hayot` (yoki `@`) → serveringiz IP manzili.
- **Bepul variant**: [duckdns.org](https://www.duckdns.org) da `sizningnom.duckdns.org`
  kabi manzil olib, uni server IP manziliga yo'naltiring.

Domen IP manzilga ulanishi 5 daqiqadan bir necha soatgacha vaqt olishi mumkin.

## 3-qadam. Serverga kiring

Windows'da **PowerShell** oching:
```
ssh root@SERVER_IP
```

## 4-qadam. Kerakli dasturlarni o'rnating

```bash
apt update && apt upgrade -y
apt install -y python3-venv python3-pip git caddy
adduser --system --group --home /srv/hayot hayot
chmod 755 /srv/hayot
```

(`caddy` topilmasa, [caddyserver.com/docs/install](https://caddyserver.com/docs/install) dagi Ubuntu yo'riqnomasidan foydalaning.)

## 5-qadam. Kodni serverga yuklang

**A usul — GitHub orqali (tavsiya etiladi).** Loyihani GitHub'dagi **yopiq (private)** repozitoriyga
yuklang. `.gitignore` fayli baza, `.env` va ovoz fayllarini yuklamaslikni ta'minlaydi. Serverda:
```bash
cd /srv/hayot
sudo -u hayot git clone https://github.com/SIZNING_LOGIN/Hayot_Ai.git .
```

**B usul — WinSCP orqali.** [WinSCP](https://winscp.net) bilan serverga ulanib, loyiha papkasini
`/srv/hayot` ga ko'chiring (`.venv`, `db.sqlite3`, `media` papkalarisiz). Keyin serverda:
```bash
chown -R hayot:hayot /srv/hayot
```

Natijada `/srv/hayot/manage.py` fayli turishi kerak.

## 6-qadam. Python muhitini tayyorlang

```bash
cd /srv/hayot
sudo -u hayot python3 -m venv .venv
sudo -u hayot .venv/bin/pip install -r requirements.txt
```

## 7-qadam. Maxfiy sozlamalar (.env)

```bash
cp deploy/env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
nano .env
```

`.env` ichida quyidagilarni to'ldiring:
- `DJANGO_SECRET_KEY`: yuqoridagi buyruq chiqargan uzun qator.
- `DJANGO_ALLOWED_HOSTS`: domeningiz, masalan `hayot.example.uz` (`https://` siz).
- `ANTHROPIC_API_KEY`: API kalitingiz.
- `HAYOT_INVITE_CODE`: o'zingiz o'ylagan kod. Uni faqat Hayot'dan foydalanishiga ruxsat bergan odamlaringizga berasiz.

Saqlash uchun `Ctrl+O`, `Enter`, keyin chiqish uchun `Ctrl+X` bosing. So'ng faylni himoyalang:
```bash
chown hayot:hayot .env && chmod 600 .env
```

## 8-qadam. Bazani tayyorlang

```bash
cd /srv/hayot
sudo -u hayot bash -c 'set -a; source .env; set +a;
  .venv/bin/python manage.py migrate &&
  .venv/bin/python manage.py collectstatic --noinput'
sudo -u hayot bash -c 'set -a; source .env; set +a; .venv/bin/python manage.py createsuperuser'
```

Oxirgi buyruq admin panel uchun login va parol so'raydi.

## 9-qadam. Hayot'ni fonda ishga tushiring

```bash
cp deploy/hayot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now hayot
systemctl status hayot          # "active (running)" chiqishi kerak
```

## 10-qadam. HTTPS va domen (Caddy)

```bash
cp deploy/Caddyfile /etc/caddy/Caddyfile
nano /etc/caddy/Caddyfile       # hayot.example.uz ni o'z domeningizga almashtiring
systemctl reload caddy
```

Caddy HTTPS sertifikatini bir daqiqa ichida o'zi oladi va keyin o'zi yangilab turadi.

## 11-qadam. Tekshiring

1. Brauzerda `https://sizning-domeningiz` ni oching va taklif kodi bilan ro'yxatdan o'ting.
2. **"Kompyuter ulanmagan"** → **Hayot dasturini yuklab olish** ni bosing, faylni ishga tushiring.
3. Brauzerda ochilgan sahifada **Ruxsat berish** ni bosing. Tamom: kompyuter ulandi va
   keyingi safar yonganda dastur o'zi ishga tushadi.

## 12-qadam. Boshqalar uchun tayyor .exe (Python shart emas)

`.exe` bo'lmasa, sayt `HayotAgent.py` ni beradi va u uchun kompyuterda Python kerak bo'ladi.
Oddiy foydalanuvchilarga qulay bo'lishi uchun o'z Windows kompyuteringizda bir marta:
```
pip install pyinstaller pillow
python build_agent.py https://sizning-domeningiz
```
Natijada `downloads/HayotAgent.exe` paydo bo'ladi. Uni serverdagi `/srv/hayot/downloads/`
papkasiga yuklang (GitHub yoki WinSCP orqali). Shundan keyin sayt shu faylni beradi.

Eslatma: exe raqamli imzoga ega emas, shuning uchun Windows birinchi marta "kompyuteringiz
himoyalandi" deb ogohlantiradi: **Batafsil** → **Baribir ishga tushirish**.

Boshqa foydalanuvchilarga faqat sayt manzili va taklif kodini berasiz, qolganini sayt o'zi ko'rsatadi.

---

## Kod o'zgarganda serverni yangilash

```bash
cd /srv/hayot
sudo -u hayot git pull          # (yoki WinSCP bilan yangi fayllarni yuklang)
sudo -u hayot .venv/bin/pip install -r requirements.txt
sudo -u hayot bash -c 'set -a; source .env; set +a;
  .venv/bin/python manage.py migrate &&
  .venv/bin/python manage.py collectstatic --noinput'
systemctl restart hayot
```

## Muammo bo'lsa

| Belgi | Nima qilish kerak |
|---|---|
| Sayt ochilmayapti | `systemctl status hayot` va `journalctl -u hayot -n 50` — xatoni o'qing |
| HTTPS ishlamayapti | Domen server IP'siga ulanganini tekshiring; `journalctl -u caddy -n 50` |
| "Bad Request (400)" | `.env` dagi `DJANGO_ALLOWED_HOSTS` domen bilan bir xil emas |
| Ovoz chiqmayapti | `journalctl -u hayot -n 50` da "TTS xatosi" ni qidiring |
| Kompyuter ulanmayapti | `agent.log` faylini o'qing (agent.py yonida); manzil `https://` bilan yozilganini tekshiring |
| Hayot "AI bilan bog'lanishda xato" deydi | `.env` dagi `ANTHROPIC_API_KEY` ni va API hisobingizdagi mablag'ni tekshiring |

## Muhim eslatmalar

- **Xarajat.** Barcha foydalanuvchilarning savollari **sizning** API kalitingiz hisobidan to'lanadi.
  Taklif kodini faqat ishongan odamlaringizga bering. Xarajatni Anthropic Console'da kuzatib boring.
- **Zaxira nusxa.** Hamma ma'lumot `/srv/hayot/db.sqlite3` faylida turadi. Vaqti-vaqti bilan
  uning nusxasini oling.
- **agent.py ga ruxsat.** U faqat `APPS` ro'yxatidagi ilovalarni ochadi. Lekin kompyuterni
  o'chirish yoki qulflash ham mumkin, shuning uchun kalitni boshqalarga bermang.
