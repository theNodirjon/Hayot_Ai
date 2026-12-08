import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class Person(models.Model):
    """Hayot bilan tanishgan odam. Bitta akkauntda bir nechta odam bo'lishi mumkin (oila a'zolari)."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="persons", null=True, blank=True)
    name = models.CharField("Ism", max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "name"], name="unique_person_per_owner")]

    def __str__(self):
        return self.name


class Fact(models.Model):
    """Hayot odam haqida eslab qolgan ma'lumot."""
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="facts")
    text = models.CharField("Ma'lumot", max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.person}: {self.text}"


class Reminder(models.Model):
    """Belgilangan vaqtda ovoz bilan aytiladigan eslatma."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="reminders", null=True, blank=True)
    person = models.ForeignKey(Person, on_delete=models.CASCADE, null=True, blank=True,
                               related_name="reminders")
    text = models.CharField("Eslatma", max_length=300)
    due_at = models.DateTimeField("Vaqti")
    done = models.BooleanField("Aytildi", default=False)
    # Takrorlanish: "" (bir marta), "daily" (har kuni), "weekdays" (du-ju), "weekly" (har hafta)
    repeat = models.CharField("Takrorlanishi", max_length=60, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_at"]

    def next_due(self, now=None):
        """Takrorlanuvchi eslatmaning keyingi vaqti (hozirdan keyin bo'lgan eng yaqin)."""
        now = now or timezone.now()
        if self.repeat.startswith("pr:"):  # namoz vaqtiga bog'liq: "pr:fajr:Tashkent:10"
            from .prayer import next_prayer_due, parse_repeat
            info = parse_repeat(self.repeat)
            try:
                return next_prayer_due(info[0], info[1], info[2], after=now)
            except Exception:
                return now + timedelta(hours=6)  # internet yo'q bo'lsa, keyinroq qayta uriniladi
        step = timedelta(days=7 if self.repeat == "weekly" else 1)
        due = self.due_at
        while due <= now:
            due += step
            if self.repeat == "weekdays":
                while timezone.localtime(due).weekday() >= 5:
                    due += timedelta(days=1)
        return due

    def __str__(self):
        return f"{self.due_at:%Y-%m-%d %H:%M} — {self.text}"


def _new_token():
    return secrets.token_urlsafe(24)


# Foydalanuvchi har bir kompyuter uchun alohida yoqib-o'chira oladigan ruxsatlar:
# (kalit, nomi, shu ruxsatga kiruvchi buyruqlar, yangi ulashda oldindan yoqilganmi)
PERMISSIONS = [
    ("apps", "Ilovalarni ochish va yopish", ["open_app", "close_app"], True),
    ("media", "Ovoz va musiqani boshqarish", ["volume", "media", "duck"], True),
    ("brightness", "Ekran yorqinligini o'zgartirish", ["brightness"], True),
    ("screenshot", "Skrinshot olish", ["screenshot"], True),
    ("battery", "Batareya holatini ko'rish", ["battery"], True),
    ("files", "Fayl qabul qilish va yuborish", ["receive_file", "upload_file"], False),
    ("screen_view", "Ekranni Hayot'ga ko'rsatish (Hayot ekranda nima borligini ko'rib tushuntiradi)", ["look_screen"], False),
    ("power", "Qulflash, uxlatish, o'chirish va qayta yoqish", ["power_action"], False),
]
PERMISSION_KEYS = [p[0] for p in PERMISSIONS]
TOOL_PERMISSION = {tool: key for key, _, tools, _ in PERMISSIONS for tool in tools}
PERMISSION_LABEL = {key: label for key, label, _, _ in PERMISSIONS}


def default_permissions():
    return list(PERMISSION_KEYS)


def clean_permissions(values):
    """Formadan kelgan ro'yxatdan faqat ma'lum ruxsatlarni qoldiradi."""
    return [k for k in PERMISSION_KEYS if k in set(values or [])]


class Device(models.Model):
    """Foydalanuvchining Hayot boshqaradigan kompyuteri (unda agent.py ishlaydi)."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devices")
    name = models.CharField("Nomi", max_length=100, default="Kompyuter")
    token = models.CharField(max_length=64, unique=True, default=_new_token)
    apps = models.JSONField("Ilovalar ro'yxati", default=list, blank=True)
    permissions = models.JSONField("Ruxsatlar", default=default_permissions, blank=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    ONLINE_SECONDS = 15

    @property
    def online(self):
        return bool(self.last_seen and
                    timezone.now() - self.last_seen < timedelta(seconds=self.ONLINE_SECONDS))

    def allows(self, tool):
        key = TOOL_PERMISSION.get(tool)
        return key is None or key in (self.permissions or [])

    def allowed_tools(self):
        return [t for t, key in TOOL_PERMISSION.items() if key in (self.permissions or [])]

    def permission_rows(self):
        """Sahifada ko'rsatish uchun: [(kalit, nomi, yoqilganmi), ...]"""
        on = set(self.permissions or [])
        return [(key, label, key in on) for key, label, _, _ in PERMISSIONS]

    def __str__(self):
        return f"{self.owner} — {self.name}"


class Command(models.Model):
    """Server kompyuterga yuborgan buyruq (masalan, Telegramni ochish)."""
    PENDING, SENT, DONE, FAILED = "pending", "sent", "done", "failed"
    STATUSES = [(PENDING, "Kutilmoqda"), (SENT, "Yuborildi"), (DONE, "Bajarildi"), (FAILED, "Xato")]

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="commands")
    tool = models.CharField(max_length=50)
    args = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)
    result = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.tool} ({self.status})"


class UsageDay(models.Model):
    """Foydalanuvchining shu kundagi so'rovlari soni (API xarajatini nazorat qilish uchun)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="usage_days")
    day = models.DateField(db_index=True)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [("user", "day")]
        ordering = ["-day"]

    def __str__(self):
        return f"{self.user} {self.day}: {self.count}"


class UserQuota(models.Model):
    """Foydalanuvchi uchun alohida limit (admin panelida). Bo'sh bo'lsa — umumiy limit amal qiladi."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quota")
    daily_limit = models.PositiveIntegerField("Kunlik limit", null=True, blank=True,
                                              help_text="Bo'sh = umumiy limit. 0 = cheklanmagan emas, so'rov mumkin emas.")
    blocked = models.BooleanField("Bloklangan", default=False)
    note = models.CharField("Izoh", max_length=200, blank=True)
    unlimited = models.BooleanField(default=False)                 # promokod orqali kirgan: limit yo'q
    plus_until = models.DateTimeField(null=True, blank=True)       # obuna shu vaqtgacha amal qiladi

    def __str__(self):
        return f"{self.user}: {'bloklangan' if self.blocked else self.daily_limit}"

    @property
    def plus_active(self):
        return bool(self.plus_until and self.plus_until > timezone.now())


class PaymentRequest(models.Model):
    """Obuna uchun to'lov arizasi: foydalanuvchi karta orqali to'laydi, chekni yuboradi, admin tasdiqlaydi."""
    PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_requests")
    days = models.PositiveIntegerField(default=30)
    amount = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, default="pending", db_index=True)
    note = models.CharField(max_length=200, blank=True)
    receipt = models.ForeignKey("SharedFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} — {self.amount} ({self.status})"


class SharedFile(models.Model):
    """Telefon va kompyuter orasida o'tadigan fayl. Serverda vaqtincha (48 soat) saqlanadi."""
    MAX_BYTES = 25 * 1024 * 1024
    KEEP_HOURS = 48

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shared_files")
    name = models.CharField("Fayl nomi", max_length=200)
    stored = models.CharField(max_length=64)          # diskdagi nomi (tasodifiy)
    size = models.BigIntegerField(default=0)
    source = models.CharField(max_length=10, default="phone")   # phone | pc
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @staticmethod
    def folder():
        d = settings.BASE_DIR / "shared"      # /media/ dan tashqarida: ochiq berilmaydi
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def path(self):
        return self.folder() / self.stored

    def delete_file(self):
        try:
            self.path.unlink()
        except OSError:
            pass

    def __str__(self):
        return f"{self.name} ({self.source})"


def _pair_code():
    # Adashtirmaslik uchun 0/O, 1/I/L kabi harflar yo'q
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


class PairRequest(models.Model):
    """Yangi kompyuterning ulanish so'rovi. Foydalanuvchi saytda "Ruxsat berish" ni bosadi."""
    PENDING, APPROVED, DENIED = "pending", "approved", "denied"
    STATUSES = [(PENDING, "Kutilmoqda"), (APPROVED, "Ruxsat berildi"), (DENIED, "Rad etildi")]
    EXPIRE_MINUTES = 10

    code = models.CharField(max_length=12, unique=True, default=_pair_code)
    secret = models.CharField(max_length=64, unique=True, default=_new_token)
    name = models.CharField("Kompyuter nomi", max_length=100, default="Kompyuter")
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)
    device = models.ForeignKey(Device, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def expired(self):
        return timezone.now() - self.created_at > timedelta(minutes=self.EXPIRE_MINUTES)

    def __str__(self):
        return f"{self.code} — {self.name} ({self.status})"


class Conversation(models.Model):
    """Saqlangan suhbat. Har safar sahifa ochilganda yangi suhbat boshlanadi, eskilari tarixda qoladi."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="conversations")
    title = models.CharField("Sarlavha", max_length=80, default="Yangi suhbat")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.owner}: {self.title}"


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10)  # "user" yoki "assistant"
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.role}: {self.text[:40]}"
