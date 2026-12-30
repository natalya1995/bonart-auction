import requests
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError


def validate_submission(request):
    files = request.FILES
    if not files.get("painting"):
        raise ValidationError("Прикрепите основную фотографию произведения.")
    kinds = ("painting", "back", "signature", "extra")
    if set(files) - set(kinds) or any(
        len(files.getlist(kind)) > (5 if kind == "extra" else 1) for kind in kinds
    ):
        raise ValidationError("Проверьте количество фотографий в каждом поле.")
    uploads = [(kind, photo) for kind in kinds for photo in files.getlist(kind)]
    if any(photo.size > 5 * 1024 * 1024 for _, photo in uploads):
        raise ValidationError("Размер каждого фото не должен превышать 5 МБ.")

    token = request.POST.get("g-recaptcha-response")
    if not token:
        raise ValidationError("Пройдите проверку «Я не робот».")
    try:
        response = requests.post(
            "https://www.google.com/recaptcha/api/siteverify",
            data={"secret": settings.RECAPTCHA_SECRET_KEY, "response": token},
            timeout=5,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ValidationError("Проверка временно недоступна. Повторите позже.") from exc
    if (not isinstance(result, dict) or result.get("success") is not True
            or result.get("hostname") != "auction.bonart.kz"):
        raise ValidationError("Повторите проверку «Я не робот».")

    field = forms.ImageField()
    for _, photo in uploads:
        try:
            checked = field.clean(photo)
        except ValidationError as exc:
            raise ValidationError("Проверьте фотографии. Нужны файлы JPG или PNG.") from exc
        if checked.image.format not in ("JPEG", "PNG") or not photo.name.lower().endswith(
            (".jpg", ".jpeg", ".png")
        ):
            raise ValidationError("Допустимы только фотографии JPG и PNG.")
        photo.seek(0)
    return uploads
