# auctions/utils.py

import base64
import datetime
from email.message import EmailMessage
import json
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urljoin

import requests
import sib_api_v3_sdk
from asgiref.sync import async_to_sync
from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA
from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils.timezone import now as timezone_now
from sib_api_v3_sdk.models import SendSmtpEmail
from sib_api_v3_sdk.rest import ApiException
from telegram import Bot
from twilio.rest import Client

from auctions.models import Bid, Deposit, Lot


LOT_DURATION = 40


def send_transactional_email(to_email: str, subject: str, html_content: str, text_content: str | None = None):
    """
    Отправка письма через Brevo API.
    SMTP не используется.
    """
    configuration = sib_api_v3_sdk.Configuration()
    configuration.api_key["api-key"] = settings.BREVO_API_KEY

    api_instance = sib_api_v3_sdk.TransactionalEmailsApi(
        sib_api_v3_sdk.ApiClient(configuration)
    )

    sender_email = "no-reply@auction.bonart.kz" 
    sender_name = "BonArt Auction"

    email = SendSmtpEmail(
        to=[{"email": to_email}],
        sender={
            "name": sender_name,
            "email": sender_email,
        },
        subject=subject,
        html_content=html_content,
        text_content=text_content,
    )

    try:
        response = api_instance.send_transac_email(email)
        print(f"✅ Email отправлен через Brevo API: {response}")
        return response
    except ApiException as e:
        print(f"❌ Ошибка при отправке email через Brevo API: {e}")
        return None
    except Exception as e:
        print(f"❌ Неизвестная ошибка при отправке email: {e}")
        return None

def send_whatsapp_message(to, message):
    """
    Отправка сообщения WhatsApp через Twilio Sandbox.
    """
    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

    try:
        sent_message = client.messages.create(
            from_=settings.TWILIO_WHATSAPP_NUMBER,
            body=message,
            to=to,
        )
        print(f"✅ Сообщение WhatsApp отправлено: {to}")
        return sent_message.sid
    except Exception as e:
        print(f"❌ Ошибка при отправке WhatsApp сообщения: {e}")
        return None


def send_purchase_confirmation(user, lot):
    """
    Подтверждение покупки лота по email через Brevo API.
    """
    subject = f"Подтверждение покупки лота «{lot.title}»"

    html_content = f"""
    <h2>Здравствуйте, {user.username}!</h2>
    <p>Вы успешно оформили покупку лота <strong>{lot.title}</strong>.</p>
    <p>Сумма: <strong>{lot.current_price} KZT</strong></p>
    <p>Спасибо за участие в аукционе BonArt.</p>
    """

    text_content = (
        f"Здравствуйте, {user.username}!\n\n"
        f"Вы успешно оформили покупку лота «{lot.title}».\n"
        f"Сумма: {lot.current_price} KZT\n\n"
        f"Спасибо за участие в аукционе BonArt."
    )

    return send_transactional_email(
        to_email=user.email,
        subject=subject,
        html_content=html_content,
        text_content=text_content,
    )


def notify_winner_telegram(user, lot):
    """
    Уведомление победителя в Telegram.
    """
    if not user or not hasattr(user, "userprofile"):
        return

    chat_id = user.userprofile.telegram_chat_id
    if not chat_id:
        return

    profile_url = "https://auction.bonart.kz/profile/"
    message = (
        f"🎉 Поздравляем!\n\n"
        f"Вы выиграли лот: {lot.title}\n"
        f"Аукцион: {lot.auction.title}\n\n"
        f"Перейдите в личный кабинет для оплаты:\n{profile_url}"
    )

    send_telegram_message(chat_id, message)


def send_telegram_message(chat_id, message):
    print(f"🚀 Telegram: chat_id={chat_id}, message={message}")
    async_to_sync(send_async_telegram_message)(chat_id, message)


async def send_async_telegram_message(chat_id, message):
    bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
    await bot.send_message(chat_id=chat_id, text=message)


def get_epay_token():
    """
    Получаем access token для ePay.
    """
    data = {
        "grant_type": "client_credentials",
        "scope": "webapi usermanagement email_send verification statement statistics payment",
        "client_id": settings.EPAY_CLIENT_ID,
        "client_secret": settings.EPAY_CLIENT_SECRET,
    }

    response = requests.post(settings.EPAY_AUTH_URL, data=data, timeout=30)

    if response.status_code == 200:
        return response.json()["access_token"]

    raise Exception(f"Ошибка при получении токена ePay: {response.text}")


def encrypt_cryptogram(apple_token, exp_date):
    """
    Шифрование криптограммы для ePay.
    """
    rsa_response = requests.get(settings.EPAY_RSA_KEY_URL, timeout=30)
    rsa_key = RSA.import_key(rsa_response.text)

    cryptogram_data = json.dumps({
        "hpan": apple_token,
        "expDate": exp_date,
        "cvc": "",
        "terminalId": settings.EPAY_TERMINAL_ID,
    }).encode()

    cipher = PKCS1_v1_5.new(rsa_key)
    encrypted_data = cipher.encrypt(cryptogram_data)

    return base64.b64encode(encrypted_data).decode()


def send_applepay_payment(invoice_id, amount, user_email, apple_token, exp_date):
    """
    Отправка платежа через Apple Pay в ePay.
    """
    token = get_epay_token()
    cryptogram = encrypt_cryptogram(apple_token, exp_date)

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }

    data = {
        "amount": amount * 100,
        "currency": "KZT",
        "name": "Пользователь BonArt",
        "cryptogramApplePay": apple_token,
        "cryptogram": cryptogram,
        "invoiceId": invoice_id,
        "description": "Оплата через Apple Pay",
        "email": user_email,
        "phone": "",
        "paymentType": "applePay",
    }

    response = requests.post(
        settings.EPAY_PAYMENT_URL,
        json=data,
        headers=headers,
        timeout=30,
    )
    return response.json()


def send_googlepay_payment(lot_id, amount, google_pay_token):
    """
    Отправка платежа через Google Pay в ePay.
    """
    token = get_epay_token()

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }

    data = {
        "amount": amount * 100,
        "currency": "KZT",
        "cryptogram": google_pay_token,
        "invoiceId": lot_id,
        "description": "Оплата через Google Pay",
        "paymentType": "googlePay",
    }

    response = requests.post(
        settings.EPAY_PAYMENT_URL,
        json=data,
        headers=headers,
        timeout=30,
    )
    return response.json()


def update_deposit_after_payment(user):
    """
    Обновление депозита после оплаты.
    """
    deposit = Deposit.objects.filter(user=user, status="completed").first()
    if not deposit:
        return

    unpaid_lots = Lot.objects.filter(winner=user, is_sold=False)
    if unpaid_lots.exists():
        return

    if deposit.amount > Decimal("0.00"):
        deposit.status = "refunded"
        deposit.save(update_fields=["status"])
    else:
        deposit.delete()


def process_absentee_bids(lot):
    """
    Автоматическая перебивка live-ставки заочной ставкой.
    """
    auction = lot.auction
    step = auction.min_bid_increment or Decimal("0")
    if step <= 0:
        return

    top_abs = (
        lot.bids.filter(
            bid_type=Bid.BID_TYPE_ABSENTEE,
            status="active",
        )
        .order_by("-max_amount", "bid_time")
        .first()
    )

    if not top_abs:
        return

    live_leader = (
        lot.bids.filter(
            bid_type=Bid.BID_TYPE_LIVE,
            status="active",
        )
        .order_by("-bid_amount", "-bid_time")
        .first()
    )

    if live_leader and live_leader.user_id == top_abs.user_id:
        return

    base = lot.current_price or lot.start_price
    target = (base + step).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    if top_abs.max_amount is None or top_abs.max_amount < target:
        return

    if lot.bids.filter(
        bid_type=Bid.BID_TYPE_LIVE,
        user=top_abs.user,
        bid_amount=target,
        status="active",
    ).exists():
        return

    bid = Bid.objects.create(
        lot=lot,
        user=top_abs.user,
        bid_amount=target,
        bid_type=Bid.BID_TYPE_LIVE,
        status="active",
    )

    lot.current_price = target
    lot.live_ends_at = timezone_now() + datetime.timedelta(seconds=LOT_DURATION)
    lot.status = "live"
    lot.save(update_fields=["current_price", "live_ends_at", "status"])

    lot.bids.filter(
        bid_type=Bid.BID_TYPE_LIVE,
        status="active",
    ).exclude(pk=bid.pk).update(status="outbid")

    Bid.objects.filter(
        lot=lot,
        bid_type=Bid.BID_TYPE_ABSENTEE,
        status="active",
        max_amount__lte=lot.current_price,
    ).update(status="outbid")


def start_next_lot(auction):
    """
    Запускает следующий лот в аукционе.
    """
    next_lot = auction.lots.filter(status="pending").order_by("id").first()
    if next_lot:
        next_lot.start_live()


def _site_root(request=None):
    """
    Базовый URL сайта.
    """
    if request:
        return request.build_absolute_uri("/").rstrip("/")
    return getattr(settings, "SITE_BASE_URL", "").rstrip("/")


def send_outbid_email(*, user, lot, current_price, lot_url, live_url=None, request=None):
    """
    HTML-письмо «вас перебили».
    """
    site_root = _site_root(request)
    logo_url = urljoin(site_root, static("emails/bonart-logo-dark.png"))

    lot_img_url = None
    img_obj = getattr(getattr(lot, "images", None), "first", lambda: None)()
    if img_obj and getattr(img_obj, "image", None):
        lot_img_url = urljoin(site_root, img_obj.image.url)

    logo_src = logo_url
    lot_img_src = lot_img_url

    html_ctx = {
        "user": user,
        "lot": lot,
        "current_price": int(current_price),
        "lot_url": lot_url,
        "live_url": live_url,
        "year": timezone_now().year,
        "logo_src": logo_src,
        "lot_img_src": lot_img_src,
    }

    subject = f"Ваша заочная ставка больше не лидирует — {lot.title}"
    html = render_to_string("emails/outbid_email.html", html_ctx)
    text = render_to_string("emails/outbid_email.txt", html_ctx)

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "BonArt <no-reply@auction.bonart.kz>"),
        to=[user.email],
    )
    msg.attach_alternative(html, "text/html")

    if getattr(settings, "EMAIL_INLINE_IMAGES", False):
        from email.mime.image import MIMEImage

        logo_path = finders.find("emails/bonart-logo-dark.png")
        if logo_path:
            with open(logo_path, "rb") as f:
                part = MIMEImage(f.read())
            part.add_header("Content-ID", "<logo>")
            part.add_header("Content-Disposition", "inline")
            msg.attach(part)
            html = html.replace(logo_src, "cid:logo")

        try:
            lot_path = img_obj.image.path if img_obj and getattr(img_obj, "image", None) else None
        except Exception:
            lot_path = None

        if lot_path:
            try:
                with open(lot_path, "rb") as f:
                    part2 = MIMEImage(f.read())
                part2.add_header("Content-ID", "<lotimg>")
                part2.add_header("Content-Disposition", "inline")
                msg.attach(part2)
                html = html.replace(lot_img_src or "", "cid:lotimg")
            except Exception:
                pass

        msg.alternatives = []
        msg.attach_alternative(html, "text/html")

    msg.send(fail_silently=False)
    
    

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


from django.template.loader import render_to_string
import sib_api_v3_sdk
from sib_api_v3_sdk.models import SendSmtpEmail
from sib_api_v3_sdk.rest import ApiException


def send_submission_email(submission):

    html = render_to_string(
        "emails/submission_admin.html",
        {
            "submission": submission,
        },
    )

    configuration = sib_api_v3_sdk.Configuration()
    configuration.api_key["api-key"] = settings.BREVO_API_KEY

    api_instance = sib_api_v3_sdk.TransactionalEmailsApi(
        sib_api_v3_sdk.ApiClient(configuration)
    )

    sender = {
        "name": "BonArt Auction",
        "email": "no-reply@auction.bonart.kz",
    }

    email = SendSmtpEmail(
        sender=sender,
        to=[
            {
                "email": "bonart.kz@gmail.com",
                "name": "BonArt",
            }
        ],
        subject=f"🖼 Новая заявка: {submission.name}",
        html_content=html,
    )

    attachments = []

    for image in submission.images.all():
        try:
            with open(image.image.path, "rb") as f:
                attachments.append(
                    {
                        "name": image.image.name.split("/")[-1],
                        "content": base64.b64encode(f.read()).decode(),
                    }
                )
        except Exception as e:
            print(e)

    if attachments:
        email.attachment = attachments

    try:
        api_instance.send_transac_email(email)
        print("✅ Администратору отправлено")
    except ApiException as e:
        print(e)
    
from django.template.loader import render_to_string


def send_submission_confirmation(submission):
    html = render_to_string(
        "emails/submission_confirmation.html",
        {
            "submission": submission,
        },
    )

    send_transactional_email(
        to_email=submission.email,
        subject="Спасибо! Мы получили Вашу заявку",
        html_content=html,
        text_content="Спасибо! Мы получили Вашу заявку и свяжемся с Вами в ближайшее время.",
    )