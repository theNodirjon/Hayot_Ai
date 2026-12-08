import sys
from datetime import timedelta

from django.contrib import admin, messages
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from . import limits
from .i18n import L
from .models import (Command, Conversation, Device, Fact, Message, PairRequest, PaymentRequest, Person, Reminder,
                     SharedFile, UsageDay, UserQuota)

admin.site.site_header = L("Hayot — boshqaruv paneli", "Хаёт — панель управления", "Hayot — admin panel")
admin.site.site_title = L("Hayot AI boshqaruvi", "Управление Hayot AI", "Hayot AI admin")
admin.site.index_title = L("Boshqaruv", "Управление", "Dashboard")

# ---------- Modellar va maydonlar nomlari: (uz, ru, en) ----------
LOCALIZE = {
    Person: (("Odam", "Человек", "Person"), ("Odamlar", "Люди", "People"),
             {"name": ("Ismi", "Имя", "Name"), "owner": ("Egasi", "Владелец", "Owner"),
              "created_at": ("Yaratilgan", "Создан", "Created")}),
    Fact: (("Eslab qolingan ma'lumot", "Запомненный факт", "Remembered fact"),
           ("Eslab qolingan ma'lumotlar", "Запомненные факты", "Remembered facts"),
           {"person": ("Odam", "Человек", "Person"), "text": ("Matn", "Текст", "Text")}),
    Reminder: (("Eslatma", "Напоминание", "Reminder"), ("Eslatmalar", "Напоминания", "Reminders"),
               {"text": ("Matn", "Текст", "Text"), "owner": ("Egasi", "Владелец", "Owner"),
                "person": ("Odam", "Человек", "Person"), "due_at": ("Vaqti", "Время", "Due"),
                "done": ("Aytildi", "Озвучено", "Announced"),
                "repeat": ("Takrorlanishi", "Повтор", "Repeat")}),
    Device: (("Qurilma", "Устройство", "Device"), ("Qurilmalar", "Устройства", "Devices"),
             {"name": ("Nomi", "Название", "Name"), "owner": ("Egasi", "Владелец", "Owner"),
              "token": ("Kalit", "Ключ", "Token"), "last_seen": ("Oxirgi faollik", "Последняя активность", "Last seen"),
              "created_at": ("Qo'shilgan", "Добавлено", "Added"), "permissions": ("Ruxsatlar", "Разрешения", "Permissions")}),
    Command: (("Buyruq", "Команда", "Command"), ("Buyruqlar", "Команды", "Commands"),
              {"tool": ("Vosita", "Инструмент", "Tool"), "device": ("Qurilma", "Устройство", "Device"),
               "status": ("Holati", "Статус", "Status"), "created_at": ("Yaratilgan", "Создана", "Created"),
               "finished_at": ("Tugagan", "Завершена", "Finished"), "result": ("Natija", "Результат", "Result"),
               "args": ("Parametrlar", "Параметры", "Arguments")}),
    PairRequest: (("Ulash arizasi", "Заявка на подключение", "Pairing request"),
                  ("Ulash arizalari", "Заявки на подключение", "Pairing requests"),
                  {"code": ("Kod", "Код", "Code"), "name": ("Nomi", "Название", "Name"),
                   "status": ("Holati", "Статус", "Status"), "device": ("Qurilma", "Устройство", "Device"),
                   "created_at": ("Yaratilgan", "Создана", "Created")}),
    Conversation: (("Suhbat", "Разговор", "Conversation"), ("Suhbatlar", "Разговоры", "Conversations"),
                   {"title": ("Sarlavha", "Заголовок", "Title"), "owner": ("Egasi", "Владелец", "Owner"),
                    "created_at": ("Yaratilgan", "Создан", "Created"), "updated_at": ("Yangilangan", "Обновлён", "Updated")}),
    Message: (("Xabar", "Сообщение", "Message"), ("Xabarlar", "Сообщения", "Messages"),
              {"conversation": ("Suhbat", "Разговор", "Conversation"), "role": ("Kim", "Автор", "Role"),
               "text": ("Matn", "Текст", "Text"), "created_at": ("Vaqti", "Время", "Time")}),
    SharedFile: (("Yuborilgan fayl", "Отправленный файл", "Shared file"),
                 ("Yuborilgan fayllar", "Отправленные файлы", "Shared files"),
                 {"name": ("Fayl nomi", "Имя файла", "File name"), "owner": ("Egasi", "Владелец", "Owner"),
                  "source": ("Manba", "Источник", "Source"), "size": ("Hajmi (bayt)", "Размер (байт)", "Size (bytes)"),
                  "created_at": ("Yuklangan", "Загружен", "Uploaded")}),
    UsageDay: (("Kunlik foydalanish", "Использование за день", "Daily usage"),
               ("Kunlik foydalanish", "Использование по дням", "Daily usage"),
               {"user": ("Foydalanuvchi", "Пользователь", "User"), "day": ("Kun", "День", "Day"),
                "count": ("Xabarlar soni", "Количество сообщений", "Messages")}),
    UserQuota: (("Foydalanuvchi limiti", "Лимит пользователя", "User limit"),
                ("Foydalanuvchi limitlari", "Лимиты пользователей", "User limits"),
                {"user": ("Foydalanuvchi", "Пользователь", "User"),
                 "daily_limit": ("Kunlik limit", "Дневной лимит", "Daily limit"),
                 "blocked": ("Bloklangan", "Заблокирован", "Blocked"),
                 "note": ("Izoh", "Заметка", "Note"),
                 "unlimited": ("Cheklanmagan (promokod)", "Без лимита (промокод)", "Unlimited (promo code)"),
                 "plus_until": ("Obuna tugash vaqti", "Подписка действует до", "Subscription until")}),
    PaymentRequest: (("To'lov arizasi", "Заявка на оплату", "Payment request"),
                     ("To'lov arizalari", "Заявки на оплату", "Payment requests"),
                     {"user": ("Foydalanuvchi", "Пользователь", "User"), "days": ("Kunlar", "Дней", "Days"),
                      "amount": ("Summa (so'm)", "Сумма (сум)", "Amount (UZS)"),
                      "status": ("Holati", "Статус", "Status"), "note": ("Izoh", "Комментарий", "Note"),
                      "receipt": ("Chek", "Чек", "Receipt"), "created_at": ("Yuborilgan", "Отправлена", "Sent"),
                      "decided_at": ("Qaror vaqti", "Время решения", "Decided")}),
}


def _localize():
    # makemigrations paytida migratsiya fayllariga tarjima qo'shilib qolmasligi uchun
    if any(a in sys.argv for a in ("makemigrations", "migrate", "sqlmigrate")):
        return
    for model, (one, many, fields) in LOCALIZE.items():
        model._meta.verbose_name = L(*one)
        model._meta.verbose_name_plural = L(*many)
        for name, tr in fields.items():
            try:
                model._meta.get_field(name).verbose_name = L(*tr)
            except Exception:
                pass


_localize()


# ---------- Admin sahifalari ----------
class FactInline(admin.TabularInline):
    model = Fact
    extra = 0


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "created_at")
    list_filter = ("owner",)
    inlines = [FactInline]


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ("text", "owner", "person", "due_at", "done")
    list_filter = ("done", "owner")


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "last_seen", "created_at")
    readonly_fields = ("token",)


@admin.register(Command)
class CommandAdmin(admin.ModelAdmin):
    list_display = ("tool", "device", "status", "created_at", "finished_at")
    list_filter = ("status",)


@admin.register(PairRequest)
class PairRequestAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "status", "device", "created_at")
    readonly_fields = ("secret",)


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "updated_at")
    list_filter = ("owner",)


@admin.register(SharedFile)
class SharedFileAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "source", "size", "created_at")
    list_filter = ("source",)


@admin.register(UsageDay)
class UsageDayAdmin(admin.ModelAdmin):
    list_display = ("user", "day", "count")
    list_filter = ("day", "user")
    date_hierarchy = "day"


@admin.register(UserQuota)
class UserQuotaAdmin(admin.ModelAdmin):
    list_display = ("user", "plan_name", "daily_limit", "unlimited", "plus_until", "blocked", "note")
    list_filter = ("unlimited", "blocked")
    search_fields = ("user__username", "user__first_name", "note")
    fields = ("user", "daily_limit", "unlimited", "plus_until", "blocked", "note")

    @admin.display(description=L("Tarif", "Тариф", "Plan"))
    def plan_name(self, obj):
        names = {"unlimited": L("Cheklanmagan", "Без лимита", "Unlimited"), "plus": "Plus",
                 "free": L("Bepul", "Бесплатный", "Free"), "blocked": L("Bloklangan", "Заблокирован", "Blocked")}
        return names[limits.plan_of(obj.user, obj)]


@admin.register(PaymentRequest)
class PaymentRequestAdmin(admin.ModelAdmin):
    list_display = ("user", "amount", "days", "status", "created_at", "receipt_link", "note")
    list_filter = ("status",)
    readonly_fields = ("receipt_link", "created_at", "decided_at")
    fields = ("user", "amount", "days", "status", "note", "receipt_link", "created_at", "decided_at")
    actions = ["approve", "reject"]

    @admin.display(description=L("Chek", "Чек", "Receipt"))
    def receipt_link(self, obj):
        if not obj.receipt_id:
            return "—"
        return format_html('<a href="{}" target="_blank">{}</a>',
                           reverse("receipt_view", args=[obj.receipt_id]), L("Chekni ochish", "Открыть чек", "Open receipt"))

    @admin.action(description=L("Tanlanganlarni tasdiqlash (obunani yoqish)", "Подтвердить выбранные (включить подписку)",
                                "Approve selected (enable subscription)"))
    def approve(self, request, queryset):
        done = 0
        for p in queryset.filter(status=PaymentRequest.PENDING):
            quota, _ = UserQuota.objects.get_or_create(user=p.user)
            base = quota.plus_until if quota.plus_active else timezone.now()
            quota.plus_until = base + timedelta(days=p.days)
            quota.save(update_fields=["plus_until"])
            p.status = PaymentRequest.APPROVED
            p.decided_at = timezone.now()
            p.save(update_fields=["status", "decided_at"])
            done += 1
        self.message_user(request, f"{done} ✔", messages.SUCCESS)

    @admin.action(description=L("Tanlanganlarni rad etish", "Отклонить выбранные", "Reject selected"))
    def reject(self, request, queryset):
        n = queryset.filter(status=PaymentRequest.PENDING).update(status=PaymentRequest.REJECTED,
                                                                  decided_at=timezone.now())
        self.message_user(request, f"{n} ✖", messages.WARNING)
