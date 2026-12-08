import json
import os
import secrets
import time
import urllib.parse
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.views import LoginView
import re

from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone, translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .assistant import make_audio, make_phrase, run_agent
from .i18n import ADDRESS, LANGS, PHRASES, REMINDER, get_lang
import random

from .models import (PERMISSIONS, Command, Conversation, Device, Fact, PairRequest, PaymentRequest, Person,
                     Reminder, SharedFile, clean_permissions)
from .tools import Ctx

need_login = login_required(login_url="/login/")
MAX_LIST = 100            # ro'yxatda ko'rsatiladigan suhbatlar soni
MAX_HISTORY_REPLAY = 20   # eski suhbat ochilganda Hayot eslab qoladigan xabarlar soni

# ======================= Akkaunt =======================
def _attach_person(request):
    """Kirgandan keyin Hayot foydalanuvchini ismi bilan taniydi."""
    user = request.user
    name = (user.first_name or user.username).strip()
    person, _ = Person.objects.get_or_create(owner=user, name=name)
    request.session["person_id"] = person.id


class HayotLoginView(LoginView):
    template_name = "brain/login.html"
    next_page = "/"

    def form_valid(self, form):
        response = super().form_valid(form)
        _attach_person(self.request)
        return response


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(label="Ismingiz", max_length=100)
    promo = forms.CharField(label="Promokod", max_length=100, required=False)

    class Meta(UserCreationForm.Meta):
        fields = ("username", "first_name")

    def clean_promo(self):
        """Promokod ixtiyoriy: bo'sh qoldirilsa — oddiy (bepul limitli) akkaunt; yozilgan bo'lsa — to'g'ri bo'lishi kerak."""
        from . import limits
        value = (self.cleaned_data.get("promo") or "").strip()
        if value and not limits.promo_valid(value):
            raise forms.ValidationError("Promokod noto'g'ri.")
        return value


def _safe_next(request):
    """Ro'yxatdan o'tgach qaytiladigan sahifa (masalan, kompyuterni ulash sahifasi)."""
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return nxt
    return ""


def register(request):
    nxt = _safe_next(request)
    if request.user.is_authenticated:
        return redirect(nxt or "/")
    lang = get_lang(request)
    with translation.override(lang):  # Django'ning o'z xato xabarlari ham tanlangan tilda chiqadi
        from . import limits
        if request.method == "POST" and limits.register_blocked(request):
            return render(request, "brain/register.html", {
                "form": RegisterForm(), "next": nxt, "too_many": True}, status=429)
        form = RegisterForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            user = form.save()
            if form.cleaned_data.get("promo"):
                limits.apply_promo(user)       # promokod: limit belgilanmaydi
            login(request, user)
            _attach_person(request)
            return redirect(nxt or "/")
        return render(request, "brain/register.html", {
            "form": form, "next": nxt,
        })


# ======================= Asosiy sahifa va suhbat =======================
@need_login
def index(request):
    return render(request, "brain/index.html")


@need_login
def me(request):
    """Sahifa ochilganda: joriy odam ismi va kompyuter ulanganmi."""
    ctx = Ctx(request)
    person = ctx.person
    device = ctx.device
    return JsonResponse({
        "foydalanuvchi": person.name if person else None,
        "kompyuter": device.name if device else None,
    })


@need_login
def ask(request):
    lang = get_lang(request)
    savol = request.GET.get("savol", "").strip()[:1000]
    if not savol:
        return JsonResponse({"xato": "Savol bo'sh."})

    # Ovozdan tanishning muqobil variantlari (brauzer yuboradi)
    try:
        variantlar = json.loads(request.GET.get("variantlar", "[]"))
        variantlar = [str(v)[:300] for v in variantlar if v][:3]
    except (ValueError, TypeError):
        variantlar = []

    try:
        file_ids = [int(x) for x in request.GET.get("files", "").split(",") if x.strip().isdigit()][:4]
    except ValueError:
        file_ids = []

    from . import limits
    blocked = limits.check(request.user)
    if blocked:
        out = {"javob": limits.message(blocked, lang), "audio_url": None, "havolalar": [],
               "limit": blocked["code"]}
        if blocked["code"] == "daily":
            out["upgrade"] = "/plans/"      # brauzer "Obuna olish" tugmasini ko'rsatadi
        return JsonResponse(out)

    try:
        javob, havolalar = run_agent(request, savol, variantlar, lang, file_ids)
        limits.record(request.user)
    except Exception as e:
        print("AI xatosi:", e)
        return JsonResponse({"xato": "AI bilan bog'lanishda xato yuz berdi. Birozdan keyin qayta urinib ko'ring."})

    try:
        audio_url = make_audio(javob, lang)
    except Exception as e:
        print("TTS xatosi:", e)
        audio_url = None

    person = Ctx(request).person
    return JsonResponse({"javob": javob, "audio_url": audio_url, "havolalar": havolalar,
                         "foydalanuvchi": person.name if person else None})


@need_login
def reminders_due(request):
    """Sahifa har 20 soniyada so'raydi: shu akkauntning vaqti kelgan eslatmalari bormi?"""
    due = list(Reminder.objects.filter(owner=request.user, done=False, due_at__lte=timezone.now())
               .select_related("person"))
    if not due:
        return JsonResponse({"items": []})

    lang = get_lang(request)
    parts = []
    for r in due:
        murojaat = r.person.name if r.person else ADDRESS[lang]
        parts.append(REMINDER[lang].format(name=murojaat, text=r.text))
        if r.repeat:
            r.due_at = r.next_due()
            r.save(update_fields=["due_at"])
        else:
            r.done = True
            r.save(update_fields=["done"])
    javob = " ".join(parts)

    try:
        audio_url = make_audio(javob, lang)
    except Exception as e:
        print("TTS xatosi:", e)
        audio_url = None
    return JsonResponse({"items": [r.text for r in due], "javob": javob, "audio_url": audio_url})


@need_login
def phrases(request):
    """Tinglash iboralarining ovoz fayllari."""
    lang = get_lang(request)
    out = {}
    for key, texts in PHRASES[lang].items():
        urls = []
        for t in texts:
            try:
                urls.append(make_phrase(t, lang))
            except Exception as e:
                print("Ibora ovozi yaratilmadi:", t, e)
        out[key] = urls
    return JsonResponse(out)


@need_login
def new_chat(request):
    """Yangi suhbat: eskisi tarixda qoladi, Hayot esa uni unutadi. Odam o'zgarmaydi."""
    request.session.pop("history", None)
    request.session.pop("conv_id", None)
    return JsonResponse({"ok": True})


# ======================= Suhbatlar tarixi =======================
@need_login
def chats(request):
    """Saqlangan suhbatlar ro'yxati (eng yangisi birinchi)."""
    items = Conversation.objects.filter(owner=request.user)[:MAX_LIST]
    return JsonResponse({
        "current": request.session.get("conv_id"),
        "items": [{"id": c.id, "title": c.title, "updated": timezone.localtime(c.updated_at).isoformat()}
                  for c in items],
    })


@need_login
def chat_open(request, pk):
    """Eski suhbatni ochadi: xabarlar qaytadi va Hayot suhbatni shu joyidan davom ettira oladi."""
    conv = get_object_or_404(Conversation, pk=pk, owner=request.user)
    msgs = list(conv.messages.values("role", "text"))
    hist = [{"role": m["role"], "content": m["text"]} for m in msgs][-MAX_HISTORY_REPLAY:]
    while hist and hist[0]["role"] != "user":
        hist.pop(0)
    request.session["history"] = hist
    request.session["conv_id"] = conv.id
    request.session["last_at"] = time.time()
    return JsonResponse({"id": conv.id, "title": conv.title, "messages": msgs})


@need_login
@require_POST
def chat_delete(request, pk):
    conv = get_object_or_404(Conversation, pk=pk, owner=request.user)
    if request.session.get("conv_id") == conv.id:
        request.session.pop("conv_id", None)
        request.session.pop("history", None)
    conv.delete()
    return JsonResponse({"ok": True})


@need_login
@require_POST
def chats_clear(request):
    Conversation.objects.filter(owner=request.user).delete()
    request.session.pop("conv_id", None)
    request.session.pop("history", None)
    return JsonResponse({"ok": True})


@need_login
def reset(request):
    """Odamni almashtirish (masalan, oila a'zosi): suhbat va joriy odam tozalanadi."""
    request.session.pop("history", None)
    request.session.pop("conv_id", None)
    request.session.pop("person_id", None)
    return JsonResponse({"ok": True})


# ======================= Kompyuterni ulash =======================
# ======================= Obuna va limit =======================
def _plan_settings():
    price = int(getattr(settings, "HAYOT_PLAN_PRICE", 0) or 0)
    return {
        "price": price,
        "price_text": f"{price:,}".replace(",", " "),
        "days": int(getattr(settings, "HAYOT_PLAN_DAYS", 30) or 30),
        "card": getattr(settings, "HAYOT_PAY_CARD", "") or "",
        "holder": getattr(settings, "HAYOT_PAY_HOLDER", "") or "",
        "plus_limit": limits_module().plus_limit(),
        "free_limit": limits_module().free_limit(),
    }


def limits_module():
    from . import limits
    return limits


@need_login
def plans(request):
    from . import limits
    st = limits.status(request.user)
    reset_h = limits.human_time(limits.seconds_to_reset(), get_lang(request))
    pending = request.user.payment_requests.filter(status="pending").first()
    history = request.user.payment_requests.exclude(status="pending")[:5]
    ps = _plan_settings()
    card = ps["card"]
    ps["card_pretty"] = " ".join(card[i:i + 4] for i in range(0, len(card), 4)) if card else ""
    return render(request, "brain/plans.html", {
        "st": st, "reset_text": reset_h, "pending": pending, "history": history, "ps": ps,
        "configured": bool(ps["price"] and card), "flash": request.GET.get("m", ""),
    })


@need_login
@require_POST
def plans_promo(request):
    from . import limits
    if limits.promo_valid(request.POST.get("promo", "")):
        limits.apply_promo(request.user)
        return redirect("/plans/?m=promo_ok")
    return redirect("/plans/?m=promo_bad")


@need_login
@require_POST
def plans_pay(request):
    """To'lov arizasi: foydalanuvchi kartaga pul o'tkazgach, chekni yuboradi; admin tasdiqlaydi."""
    ps = _plan_settings()
    if not (ps["price"] and ps["card"]):
        return redirect("/plans/?m=not_ready")
    if request.user.payment_requests.filter(status="pending").exists():
        return redirect("/plans/?m=pending")
    receipt = None
    up = request.FILES.get("receipt")
    if up:
        if up.size > 8 * 1024 * 1024:
            return redirect("/plans/?m=big")
        receipt = SharedFile(owner=request.user, name=_clean_filename(up.name), stored=secrets.token_hex(16),
                             size=up.size, source="receipt")
        with open(receipt.path, "wb") as out:
            for chunk in up.chunks():
                out.write(chunk)
        receipt.save()
    PaymentRequest.objects.create(user=request.user, days=ps["days"], amount=ps["price"],
                                  note=(request.POST.get("note") or "").strip()[:200], receipt=receipt)
    return redirect("/plans/?m=sent")


@login_required
def receipt_view(request, pk):
    """To'lov chekini faqat administrator ko'ra oladi."""
    if not request.user.is_staff:
        raise Http404()
    sf = get_object_or_404(SharedFile, pk=pk, source="receipt")
    if not sf.path.exists():
        raise Http404()
    return FileResponse(open(sf.path, "rb"), filename=sf.name)


# ======================= Fayl almashish (telefon <-> kompyuter) =======================
def _clean_filename(name):
    name = os.path.basename(str(name or "").replace("\\", "/")).strip().strip(".")
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name)[:150]
    return name or "fayl"


def _purge_old_files():
    old = SharedFile.objects.filter(created_at__lt=timezone.now() - timedelta(hours=SharedFile.KEEP_HOURS)) \
        .exclude(source="receipt")
    # Ekran suratlari (maxfiy bo'lishi mumkin) 1 soatdan keyin o'chadi
    old = old | SharedFile.objects.filter(source="screen", created_at__lt=timezone.now() - timedelta(hours=1))
    # To'lov cheklari 90 kun saqlanadi
    old = old | SharedFile.objects.filter(source="receipt", created_at__lt=timezone.now() - timedelta(days=90))
    for f in old:
        f.delete_file()
    old.delete()


@need_login
@require_POST
def file_upload(request):
    """Chatga fayl biriktirish (telefon yoki kompyuterdan). Kompyuter ulangan bo'lishi shart emas."""
    from .files import kind_of
    up = request.FILES.get("file")
    if not up:
        return JsonResponse({"ok": False, "msg": "Faylni yuborib bo'lmadi."})
    if up.size > SharedFile.MAX_BYTES:
        return JsonResponse({"ok": False, "msg": "Fayl juda katta (eng ko'pi 25 MB)."})
    _purge_old_files()
    name = _clean_filename(up.name)
    sf = SharedFile(owner=request.user, name=name, stored=secrets.token_hex(16), size=up.size, source="chat")
    with open(sf.path, "wb") as out:
        for chunk in up.chunks():
            out.write(chunk)
    sf.save()
    return JsonResponse({"ok": True, "id": sf.id, "name": name, "kind": kind_of(name)})


@need_login
@require_POST
def file_to_pc(request, pk):
    """Biriktirilgan faylni ulangan kompyuterga (Yuklamalar\\Hayot) jo'natish."""
    sf = get_object_or_404(SharedFile, pk=pk, owner=request.user)
    device = Ctx(request).device
    if not device:
        return JsonResponse({"ok": False, "msg": "Kompyuter ulanmagan. Avval \"Qurilmalar\" bo'limida ulang."})
    if not device.allows("receive_file"):
        return JsonResponse({"ok": False, "msg": "Bu kompyuterda fayl qabul qilish ruxsati o'chirilgan. "
                                                 "\"Qurilmalar\" sahifasida yoqing."})
    Command.objects.create(device=device, tool="receive_file",
                           args={"file_id": sf.id, "name": sf.name, "path": f"/agent/file/{sf.id}/"})
    return JsonResponse({"ok": True, "msg": "Fayl kompyuterga yuborilmoqda: {name}", "name": sf.name})


@need_login
def file_download(request, pk):
    sf = get_object_or_404(SharedFile, pk=pk, owner=request.user)
    if not sf.path.exists():
        raise Http404()
    return FileResponse(open(sf.path, "rb"), as_attachment=True, filename=sf.name)


def agent_file_get(request, pk):
    """Kompyuter dasturi (agent) o'ziga yuborilgan faylni yuklab oladi."""
    device = _device_from_request(request)
    if not device:
        return JsonResponse({"xato": "Kalit noto'g'ri"}, status=401)
    sf = get_object_or_404(SharedFile, pk=pk, owner=device.owner)
    if not sf.path.exists():
        raise Http404()
    return FileResponse(open(sf.path, "rb"), as_attachment=True, filename=sf.name)


@csrf_exempt
@require_POST
def agent_upload(request):
    """Kompyuter dasturi fayl yuboradi (foydalanuvchi telefoni uchun). Fayl nomi X-Filename sarlavhasida."""
    device = _device_from_request(request)
    if not device:
        return JsonResponse({"xato": "Kalit noto'g'ri"}, status=401)
    screen = request.headers.get("X-Kind") == "screen"
    if not device.allows("look_screen" if screen else "upload_file"):
        return JsonResponse({"xato": "Ruxsat yo'q"}, status=403)
    name = _clean_filename(urllib.parse.unquote(request.headers.get("X-Filename", "")))
    _purge_old_files()
    sf = SharedFile(owner=device.owner, name=name, stored=secrets.token_hex(16), source="screen" if screen else "pc")
    total = 0
    with open(sf.path, "wb") as out:
        while True:
            chunk = request.read(1024 * 256)   # request.body o'rniga bo'laklab o'qiladi (xotirani tejaydi)
            if not chunk:
                break
            total += len(chunk)
            if total > SharedFile.MAX_BYTES:
                out.close()
                sf.delete_file()
                return JsonResponse({"xato": "Fayl juda katta"}, status=413)
            out.write(chunk)
    sf.size = total
    sf.save()
    return JsonResponse({"id": sf.id, "name": sf.name})


# ======================= Namoz vaqtlari =======================
PRAYER_CITIES = ["Tashkent", "Samarkand", "Bukhara", "Andijan", "Namangan", "Fergana", "Nukus",
                 "Qarshi", "Termez", "Urgench", "Navoi", "Jizzakh", "Gulistan"]


@need_login
def prayer_page(request):
    return render(request, "brain/prayer.html", {"cities": PRAYER_CITIES})


@need_login
def prayer_data(request):
    from django.core.cache import cache
    from .prayer import day_times
    city = request.GET.get("city", "Tashkent")
    if city not in PRAYER_CITIES:
        city = "Tashkent"
    out = {}
    today = timezone.localdate()
    try:
        for key, d in (("today", today), ("tomorrow", today + timedelta(days=1))):
            ck = f"prayer:{city}:{d.isoformat()}"
            times = cache.get(ck)
            if times is None:
                times = day_times(city, d)
                cache.set(ck, times, 60 * 60 * 24)
            out[key] = times
    except Exception as e:
        print("Namoz vaqti xatosi:", e)
        return JsonResponse({"error": True, "detail": str(e)[:300]}, status=502)
    out["city"] = city
    out["date"] = today.isoformat()
    return JsonResponse(out)


# ======================= Xotira =======================
@need_login
def memory(request):
    people = Person.objects.filter(owner=request.user).order_by("name").prefetch_related("facts")
    return render(request, "brain/memory.html", {"people": people})


@need_login
@require_POST
def memory_add(request):
    person = get_object_or_404(Person, pk=request.POST.get("person"), owner=request.user)
    text = (request.POST.get("text") or "").strip()[:500]
    if text:
        Fact.objects.create(person=person, text=text)
    return redirect("memory")


@need_login
@require_POST
def memory_delete(request, pk):
    Fact.objects.filter(pk=pk, person__owner=request.user).delete()
    return redirect("memory")


@need_login
@require_POST
def memory_person_delete(request, pk):
    Person.objects.filter(pk=pk, owner=request.user).delete()
    if request.session.get("person_id") == pk:
        request.session.pop("person_id", None)
    return redirect("memory")


@need_login
def devices(request):
    new_token = request.session.pop("new_device_token", None)
    return render(request, "brain/devices.html", {
        "devices": Device.objects.filter(owner=request.user).order_by("-created_at"),
        "new_token": new_token,
        "server_url": request.build_absolute_uri("/").rstrip("/"),
        "has_exe": AGENT_EXE.exists(),
    })


# Tayyor dastur (build_agent.py yaratadi). Bo'lmasa agent.py beriladi.
AGENT_EXE = settings.BASE_DIR / "downloads" / "HayotAgent.exe"
AGENT_PY = settings.BASE_DIR / "agent.py"


@need_login
def agent_download(request):
    """Yordamchi dasturni yuklab berish. Server manzili ichiga yozilgan bo'ladi."""
    if AGENT_EXE.exists():
        return FileResponse(open(AGENT_EXE, "rb"), as_attachment=True, filename="HayotAgent.exe")
    server = request.build_absolute_uri("/").rstrip("/")
    code = AGENT_PY.read_text(encoding="utf-8")
    code = re.sub(r'^DEFAULT_SERVER = .*$', f'DEFAULT_SERVER = "{server}"', code, count=1, flags=re.M)
    resp = HttpResponse(code, content_type="text/x-python; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="HayotAgent.py"'
    return resp


@need_login
def pair_approve(request, code):
    """Kompyuter ochgan sahifa: "Ruxsat berasizmi?" """
    pair = PairRequest.objects.filter(code=code.upper()).first()
    if not pair or pair.expired:
        return render(request, "brain/pair.html", {"state": "expired"})
    if request.method == "POST" and pair.status == PairRequest.PENDING:
        if request.POST.get("action") == "allow":
            pair.device = Device.objects.create(owner=request.user, name=pair.name,
                                                permissions=clean_permissions(request.POST.getlist("perm")))
            pair.status = PairRequest.APPROVED
        else:
            pair.status = PairRequest.DENIED
        pair.save(update_fields=["device", "status"])
        # Natijani darhol ko'rsatamiz: agent kalitni olgach so'rov o'chiriladi
        return render(request, "brain/pair.html", {"state": pair.status, "pair": pair})
    if pair.status == PairRequest.APPROVED and (not pair.device or pair.device.owner_id != request.user.id):
        return render(request, "brain/pair.html", {"state": "expired"})
    return render(request, "brain/pair.html", {
        "state": pair.status, "pair": pair,
        "permissions": [(key, label, default) for key, label, _, default in PERMISSIONS],
    })


@need_login
@require_POST
def device_permissions(request, pk):
    """Foydalanuvchi kompyuter ruxsatlarini qo'lda yoqadi/o'chiradi."""
    device = get_object_or_404(Device, pk=pk, owner=request.user)
    device.permissions = clean_permissions(request.POST.getlist("perm"))
    device.save(update_fields=["permissions"])
    return redirect(f"/devices/#d{device.pk}")


@need_login
@require_POST
def duck(request):
    """Tinglash paytida kompyuterdagi musiqa ovozini vaqtincha pasaytirish (on=1) va qaytarish (on=0)."""
    device = Ctx(request).device
    if not device or not device.allows("duck"):
        return JsonResponse({"ok": False})
    on = request.POST.get("on") == "1"
    if not on:
        # Pasaytirish buyrug'i hali yetib bormagan bo'lsa — ikkalasi ham kerak emas
        waiting = Command.objects.filter(device=device, tool="duck", status=Command.PENDING, args__on=True)
        if waiting.exists():
            waiting.delete()
            return JsonResponse({"ok": True})
    cmd = Command.objects.create(device=device, tool="duck", args={"on": on})
    if not on:
        return JsonResponse({"ok": True})
    # Ovoz haqiqatan pasayganini kutamiz (ko'pi bilan 3 soniya), shunda brauzer
    # undan oldin eshitilgan musiqani tashlab yuboradi
    deadline = time.time() + 3
    while time.time() < deadline:
        time.sleep(0.2)
        cmd.refresh_from_db(fields=["status", "result"])
        if cmd.status in (Command.DONE, Command.FAILED):
            return JsonResponse({"ok": True, "applied": cmd.status == Command.DONE
                                 and "pasaytirildi" in cmd.result})
    return JsonResponse({"ok": True, "applied": False})


@need_login
@require_POST
def device_add(request):
    name = request.POST.get("name", "").strip()[:100] or "Kompyuter"
    device = Device.objects.create(owner=request.user, name=name)
    # Kalit faqat bir marta ko'rsatiladi
    request.session["new_device_token"] = device.token
    return redirect("/devices/")


@need_login
@require_POST
def device_delete(request, pk):
    get_object_or_404(Device, pk=pk, owner=request.user).delete()
    return redirect("/devices/")


# ======================= agent.py uchun API =======================
def _device_from_request(request):
    auth = request.headers.get("Authorization", "")
    token = auth.removeprefix("Token ").strip()
    if not token:
        return None
    return Device.objects.filter(token=token).first()


@csrf_exempt
def agent_poll(request):
    """agent.py har ~1.5 soniyada so'raydi: men uchun buyruq bormi?"""
    device = _device_from_request(request)
    if not device:
        return JsonResponse({"xato": "Kalit noto'g'ri"}, status=401)

    fields = ["last_seen"]
    device.last_seen = timezone.now()
    if request.method == "POST":
        try:
            body = json.loads(request.body or "{}")
        except ValueError:
            body = {}
        apps = body.get("apps")
        if isinstance(apps, list):
            device.apps = [str(a)[:50] for a in apps][:50]
            fields.append("apps")
    device.save(update_fields=fields)

    # 30 soniyadan eski, olinmagan buyruqlarni bekor qilamiz
    Command.objects.filter(device=device, status=Command.PENDING,
                           created_at__lt=timezone.now() - timedelta(seconds=30)) \
        .update(status=Command.FAILED, result="Eskirgan buyruq.", finished_at=timezone.now())

    # Eski buyruqlar tarixini vaqti-vaqti bilan tozalaymiz
    if random.random() < 0.01:
        Command.objects.filter(device=device, created_at__lt=timezone.now() - timedelta(days=2)).delete()

    pending = list(Command.objects.filter(device=device, status=Command.PENDING)[:5])
    Command.objects.filter(id__in=[c.id for c in pending]).update(status=Command.SENT)
    return JsonResponse({
        "commands": [{"id": c.id, "tool": c.tool, "args": c.args} for c in pending],
        "allowed": device.allowed_tools(),
    })


@csrf_exempt
@require_POST
def agent_result(request):
    """agent.py buyruq natijasini yuboradi."""
    device = _device_from_request(request)
    if not device:
        return JsonResponse({"xato": "Kalit noto'g'ri"}, status=401)
    try:
        body = json.loads(request.body or "{}")
        cmd = Command.objects.get(id=int(body["id"]), device=device)
    except (ValueError, KeyError, TypeError, Command.DoesNotExist):
        return JsonResponse({"xato": "Buyruq topilmadi"}, status=404)
    cmd.status = Command.DONE if body.get("ok") else Command.FAILED
    cmd.result = str(body.get("result", ""))[:2000]
    cmd.finished_at = timezone.now()
    cmd.save(update_fields=["status", "result", "finished_at"])
    return JsonResponse({"ok": True})


# ======================= Kompyuterni ruxsat orqali ulash =======================
def _json_body(request):
    try:
        data = json.loads(request.body or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


@csrf_exempt
@require_POST
def agent_pair_start(request):
    """agent.py birinchi marta ishga tushganda: ulanish so'rovini yaratadi."""
    old = timezone.now() - timedelta(minutes=PairRequest.EXPIRE_MINUTES)
    PairRequest.objects.filter(created_at__lt=old).delete()
    if PairRequest.objects.filter(status=PairRequest.PENDING).count() > 300:
        return JsonResponse({"xato": "Juda ko'p so'rov, birozdan keyin urinib ko'ring."}, status=429)
    name = str(_json_body(request).get("name", "")).strip()[:100] or "Kompyuter"
    pair = PairRequest.objects.create(name=name)
    return JsonResponse({
        "code": pair.code,
        "secret": pair.secret,
        "url": request.build_absolute_uri(f"/ulash/{pair.code}/"),
        "expires_in": PairRequest.EXPIRE_MINUTES * 60,
    })


@csrf_exempt
@require_POST
def agent_pair_check(request):
    """agent.py har 2 soniyada so'raydi: foydalanuvchi ruxsat berdimi?"""
    secret = str(_json_body(request).get("secret", ""))
    pair = PairRequest.objects.filter(secret=secret).select_related("device").first() if secret else None
    if not pair or pair.expired:
        if pair:
            pair.delete()
        return JsonResponse({"status": "expired"})
    if pair.status == PairRequest.PENDING:
        return JsonResponse({"status": "pending"})
    if pair.status == PairRequest.DENIED or not pair.device:
        pair.delete()
        return JsonResponse({"status": "denied"})
    token, owner = pair.device.token, pair.device.owner
    pair.delete()   # kalit faqat bir marta beriladi
    return JsonResponse({"status": "approved", "token": token,
                         "user": owner.first_name or owner.username})


# ---------- Logotip va ikonkalar (brauzer tabi, telefon bosh ekrani) ----------
ICONS_DIR = settings.BASE_DIR / "brain" / "icons"
ICON_FILES = {
    "favicon.ico": "image/x-icon",
    "logo.svg": "image/svg+xml",
    "mark.svg": "image/svg+xml",
    "logo-light.svg": "image/svg+xml",
    "mark-light.svg": "image/svg+xml",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "icon-maskable-512.png": "image/png",
    "apple-touch-icon.png": "image/png",
}


def icon(request, name):
    if name not in ICON_FILES:
        return HttpResponse(status=404)
    resp = FileResponse(open(ICONS_DIR / name, "rb"), content_type=ICON_FILES[name])
    resp["Cache-Control"] = "public, max-age=604800"
    return resp


def manifest(request):
    """Telefonda "Bosh ekranga qo'shish" qilinganda Hayot ilova kabi ochiladi."""
    data = {
        "id": "/",
        "name": "HAYOT AI",
        "short_name": "Hayot",
        "description": "O'zbek tilida gaplashadigan ovozli sun'iy intellekt yordamchi",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "display_override": ["standalone", "minimal-ui"],
        "orientation": "any",
        "background_color": "#04070f",
        "theme_color": "#04070f",
        "lang": "uz",
        "categories": ["productivity", "utilities"],
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Namoz vaqtlari", "short_name": "Namoz", "url": "/prayer/",
             "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"}]},
            {"name": "Xotira", "short_name": "Xotira", "url": "/memory/",
             "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"}]},
            {"name": "Obuna va limit", "short_name": "Obuna", "url": "/plans/",
             "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"}]},
        ],
    }
    resp = JsonResponse(data, json_dumps_params={"ensure_ascii": False})
    resp["Content-Type"] = "application/manifest+json"
    return resp


SW_PATH = settings.BASE_DIR / "brain" / "pwa" / "sw.js"


def service_worker(request):
    """/sw.js — ildizda turishi kerak, shunda butun sayt ilova doirasiga kiradi."""
    code = SW_PATH.read_text(encoding="utf-8").replace("__VERSION__", str(int(SW_PATH.stat().st_mtime)))
    resp = HttpResponse(code, content_type="application/javascript; charset=utf-8")
    resp["Cache-Control"] = "no-cache"
    resp["Service-Worker-Allowed"] = "/"
    return resp


def offline(request):
    """Internet yo'q paytda ko'rsatiladigan sahifa (kirish talab qilinmaydi)."""
    return render(request, "brain/offline.html")
