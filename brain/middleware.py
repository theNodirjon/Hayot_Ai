"""Sayt tilini (cookie 'hayot_lang' yoki ?til=ru) Django'ning o'ziga ham o'tkazadi — admin paneli
va Django'ning standart matnlari tanlangan tilda chiqadi."""
from django.utils import translation

from .i18n import COOKIE, LANGS, get_lang


class LangMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang = get_lang(request)
        translation.activate(lang)
        request.LANGUAGE_CODE = lang
        try:
            response = self.get_response(request)
        finally:
            translation.deactivate()
        if request.GET.get("til") in LANGS:     # ?til=ru — tilni eslab qoladi
            response.set_cookie(COOKIE, lang, max_age=60 * 60 * 24 * 365, samesite="Lax")
        return response
