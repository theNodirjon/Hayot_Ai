from django.contrib import admin

from .models import Command, Conversation, Device, Fact, PairRequest, Person, Reminder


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
