from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    # Akkaunt
    path("login/", views.HayotLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(next_page="/login/"), name="logout"),
    path("register/", views.register, name="register"),

    # Asosiy sahifa va suhbat
    path("", views.index, name="index"),
    path("me/", views.me, name="me"),
    path("ask/", views.ask, name="ask"),
    path("reminders/due/", views.reminders_due, name="reminders_due"),
    path("new/", views.new_chat, name="new_chat"),
    path("phrases/", views.phrases, name="phrases"),
    path("reset/", views.reset, name="reset"),

    # Suhbatlar tarixi
    path("chats/", views.chats, name="chats"),
    path("chats/clear/", views.chats_clear, name="chats_clear"),
    path("chats/<int:pk>/", views.chat_open, name="chat_open"),
    path("chats/<int:pk>/delete/", views.chat_delete, name="chat_delete"),

    # Obuna va limit
    path("plans/", views.plans, name="plans"),
    path("plans/promo/", views.plans_promo, name="plans_promo"),
    path("plans/pay/", views.plans_pay, name="plans_pay"),
    path("plans/receipt/<int:pk>/", views.receipt_view, name="receipt_view"),

    # Fayl almashish
    path("files/upload/", views.file_upload, name="file_upload"),
    path("files/<int:pk>/", views.file_download, name="file_download"),
    path("files/<int:pk>/to-pc/", views.file_to_pc, name="file_to_pc"),
    path("agent/file/<int:pk>/", views.agent_file_get, name="agent_file_get"),
    path("agent/upload/", views.agent_upload, name="agent_upload"),

    # Namoz vaqtlari
    path("prayer/", views.prayer_page, name="prayer"),
    path("prayer/data/", views.prayer_data, name="prayer_data"),

    # Xotira
    path("memory/", views.memory, name="memory"),
    path("memory/add/", views.memory_add, name="memory_add"),
    path("memory/<int:pk>/delete/", views.memory_delete, name="memory_delete"),
    path("memory/person/<int:pk>/delete/", views.memory_person_delete, name="memory_person_delete"),

    # Qurilmalar
    path("devices/", views.devices, name="devices"),
    path("devices/add/", views.device_add, name="device_add"),
    path("devices/<int:pk>/delete/", views.device_delete, name="device_delete"),
    path("devices/<int:pk>/permissions/", views.device_permissions, name="device_permissions"),
    path("duck/", views.duck, name="duck"),
    path("devices/download/", views.agent_download, name="agent_download"),
    path("ulash/<str:code>/", views.pair_approve, name="pair_approve"),

    # Logotip va ikonkalar
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("offline/", views.offline, name="offline"),
    *[path(n, views.icon, {"name": n}) for n in views.ICON_FILES],

    # agent.py uchun
    path("agent/poll/", views.agent_poll, name="agent_poll"),
    path("agent/result/", views.agent_result, name="agent_result"),
    path("agent/pair/start/", views.agent_pair_start, name="agent_pair_start"),
    path("agent/pair/check/", views.agent_pair_check, name="agent_pair_check"),
]
