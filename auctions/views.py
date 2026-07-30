import asyncio
import calendar
import datetime
import re
from shlex import quote
import time
from urllib.parse import urlencode
from venv import logger
from django.contrib.auth import views as auth_views
from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import login
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError
from django.utils.timezone import now
from django.http import HttpResponse, JsonResponse
from django.urls import reverse, reverse_lazy
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from icalendar import Calendar, Event
import requests
from yarl import Query
from .models import Auction, Bookmark, CustomUser, Lot, Bid, LotPayment, SubmissionImage, UserProfile, Deposit
from .forms import ArtworkSubmissionForm, LotSearchForm, PlaceBidForm
from .utils import get_epay_token, process_absentee_bids, send_applepay_payment, send_googlepay_payment, send_whatsapp_message, send_telegram_message, update_deposit_after_payment
from .signals import notify_winner,notify_user_outbid
from django.views.decorators.csrf import csrf_exempt
import json
from cloudipsp import Api, Checkout
from django.core.paginator import Paginator
import hashlib
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.html import escape
from auctions.signals import bid_outbid
from django.db.models import Q
from django.views.decorators.http import require_POST
from django.utils.timezone import now as timezone_now
from django.db.models import Max
from django.contrib.auth.tokens import default_token_generator
from django.core.mail          import send_mail
from django.template.loader    import render_to_string
from django.urls               import reverse
from django.utils.encoding     import force_bytes, force_str
from django.utils.http         import urlsafe_base64_encode, urlsafe_base64_decode
from django.views.decorators.csrf import ensure_csrf_cookie
from django.db.models import Count
from django.db.models import Q, Max, Subquery
from django.core.mail import EmailMultiAlternatives
from django.urls import reverse
from django.conf import settings
from django.core.mail import send_mail
from django.contrib.auth import get_user_model
import logging
from .utils import send_transactional_email
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.views import PasswordResetView
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.template.loader import render_to_string
from django.urls import reverse_lazy
from .utils import send_transactional_email
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.contrib.auth import get_user_model
from django.shortcuts import render, redirect
from django.template.loader import render_to_string
from .utils import send_transactional_email
from .services.planfix import create_planfix_task

logger = logging.getLogger(__name__)

User = get_user_model()


def custom_404(request, exception):
    return render(request, 'auctions/404.html', status=404)

def auction_rules(request):
    """Страница с правилами аукциона"""
    return render(request, 'auctions/auction_rules.html')

def catalog(request):
    return render(request, "auctions/catalog.html")

def admin_analytics(request):
    total_auctions = Auction.objects.count()
    total_bids = Bid.objects.count()
    total_lots = Lot.objects.count()
    return render(request, 'admin/analytics.html', {
        'total_auctions': total_auctions,
        'total_bids': total_bids,
        'total_lots': total_lots,
    })

def privacy_policy(request):
    return render(request, 'auctions/privacy_policy.html')

def payment_policy(request):
    return render(request, 'auctions/payment_policy.html')

def offer_contract(request):
    return render(request, 'auctions/offer_contract.html')

@login_required
def payment_success(request):

    return render(request, 'auctions/payment_success.html')

@login_required
def connect_telegram(request):
    if request.method == 'POST':
        chat_id = request.POST.get('chat_id')
        if chat_id:
            user_profile = request.user.userprofile
            user_profile.telegram_chat_id = chat_id
            user_profile.save()
            messages.success(request, 'Telegram успешно подключён.')
            return redirect('profile')
        else:
            messages.error(request, 'Введите действительный chat_id.')
    return render(request, 'auctions/connect_telegram.html')

def get_google_calendar_url(auction):
    start_utc = auction.start_time.strftime("%Y%m%dT%H%M%SZ")
    end_utc = auction.end_time.strftime("%Y%m%dT%H%M%SZ")
    params = {
        "action": "TEMPLATE",
        "text": auction.title,
        "dates": f"{start_utc}/{end_utc}",
        "details": auction.description,
        "location": "BonArt Auction",
    }
    return "https://calendar.google.com/calendar/render?" + urlencode(params)

def home(request):
    today = now().date()
    year = today.year
    month = today.month

    cal = calendar.Calendar(firstweekday=0)
    month_days = cal.monthdatescalendar(year, month)

    calendar_data = []
    for week in month_days:
        row = []
        for day in week:
            row.append({
                'day': day.day,
                'today': day == today,
            })
        calendar_data.append(row)

    auctions = Auction.objects.all().order_by('-start_time')
    for auction in auctions:
        auction.google_calendar_url = get_google_calendar_url(auction)

    gallery_images = [
    'images/t3.jpg',
    'images/t2.jpg',
    'images/t4.jpg',
    'images/mat.jpg',
    'images/11.jpg',
    'images/t5.jpg',
    'images/t0.jpg',
    'images/t9.jpg',
   
  
]

    context = {
        'today': today,
        'calendar': calendar_data,
        'weekday_names': ['ПН', 'ВТ', 'СР', 'ЧТ', 'ПТ', 'СБ', 'ВС'],
        'all_auctions': auctions,
        'now': now(),   
        'gallery_images': gallery_images, 
    }
    return render(request, 'auctions/home.html', context)

def generate_ical(request, auction_id):
    auction = get_object_or_404(Auction, id=auction_id)

    event = Event()
    event.name = auction.title
    event.begin = auction.start_time
    event.end = auction.end_time
    event.description = auction.description
    event.location = "BonArt Auction"
    event.url = request.build_absolute_uri(reverse('lots_by_auction', args=[auction.id]))

    cal = Calendar()
    cal.events.add(event)

    response = HttpResponse(str(cal), content_type='text/calendar')
    response['Content-Disposition'] = f'attachment; filename=auction_{auction.id}.ics'
    return response

def lots_by_auction(request, auction_id):
    auction    = get_object_or_404(Auction, id=auction_id)
    # 1) берём все лоты и аннотируем их максимальной ставкой
    qs = auction.lots.all().annotate(max_bid=Max('bids__bid_amount')) \
                      .order_by('lot_number')

    # 2) пагинируем
    paginator   = Paginator(qs, 10)
    page_number = request.GET.get('page')
    page_obj    = paginator.get_page(page_number)

    return render(request, 'auctions/lots_by_auction.html', {
        'auction': auction,
        'lots':    page_obj,
    })

from django.db import IntegrityError


def register(request):
    context = {"RECAPTCHA_SITE_KEY": settings.RECAPTCHA_SITE_KEY}

    if request.method == "POST":
        # 1. Проверка reCAPTCHA
        recaptcha_response = request.POST.get("g-recaptcha-response")
        recaptcha_data = {
            "secret": settings.RECAPTCHA_SECRET_KEY,
            "response": recaptcha_response,
            "remoteip": request.META.get("REMOTE_ADDR"),
        }

        recaptcha_result = requests.post(
            "https://www.google.com/recaptcha/api/siteverify",
            data=recaptcha_data
        ).json()

        if not recaptcha_result.get("success"):
            messages.error(request, "Пожалуйста, подтвердите, что вы не робот.")
            return render(request, "auctions/register.html", context)

        # 2. Получаем данные формы
        email = request.POST.get("email", "").strip().lower()
        username = request.POST.get("username", "").strip()
        phone_number = request.POST.get("phone_number", "").strip()
        password1 = request.POST.get("password1", "")
        password2 = request.POST.get("password2", "")

        # 3. Проверка паролей
        if password1 != password2:
            messages.error(request, "Пароли не совпадают.")
            return render(request, "auctions/register.html", context)

        # 4. Проверка телефона
        if not re.match(r"^\+7\(\d{3}\)\d{3}-\d{2}-\d{2}$", phone_number):
            messages.error(request, "Введите номер в формате +7(XXX)XXX-XX-XX")
            return render(request, "auctions/register.html", context)

        # 5. Проверка уникальности
        if CustomUser.objects.filter(email=email).exists():
            messages.error(request, "Этот email уже зарегистрирован.")
            return render(request, "auctions/register.html", context)

        if CustomUser.objects.filter(username=username).exists():
            messages.error(request, "Это имя пользователя уже занято.")
            return render(request, "auctions/register.html", context)

        if CustomUser.objects.filter(phone_number=phone_number).exists():
            messages.error(request, "Этот номер телефона уже используется.")
            return render(request, "auctions/register.html", context)

        try:
            # 6. Создаём пользователя, но пока не активного
            user = CustomUser.objects.create_user(
                username=username,
                email=email,
                phone_number=phone_number,
                password=password1,
                is_active=False,
            )

            UserProfile.objects.get_or_create(user=user)

            # 7. Генерируем ссылку активации
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)

            activate_link = request.build_absolute_uri(
                reverse("activate", kwargs={"uidb64": uid, "token": token})
            )

            subject = "Подтвердите ваш e-mail на BonArt Auction"

            html_message = render_to_string("auctions/activation_email.html", {
                "user": user,
                "activate_link": activate_link,
            })

            text_message = (
                f"Здравствуйте, {user.username}!\n\n"
                f"Для подтверждения регистрации перейдите по ссылке:\n"
                f"{activate_link}\n\n"
                f"BonArt Auction"
            )

            # 8. Отправляем письмо через Brevo API
            email_result = send_transactional_email(
                to_email=user.email,
                subject=subject,
                html_content=html_message,
                text_content=text_message,
            )

            if email_result:
                messages.success(
                    request,
                    "Регистрация почти завершена. Проверьте почту и перейдите по ссылке активации."
                )
            else:
                messages.warning(
                    request,
                    "Аккаунт создан, но письмо активации временно не отправлено. Свяжитесь с администрацией."
                )

            return redirect("home")

        except IntegrityError:
            messages.error(request, "Ошибка регистрации. Пользователь с такими данными уже существует.")
            return render(request, "auctions/register.html", context)

        except Exception as e:
            print(f"❌ Ошибка регистрации: {e}")
            messages.error(request, "Произошла ошибка при регистрации. Попробуйте позже.")
            return render(request, "auctions/register.html", context)

    return render(request, "auctions/register.html", context)

def activate(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = CustomUser.objects.get(pk=uid)
    except Exception:
        user = None

    if user and default_token_generator.check_token(user, token):
        user.is_active = True
        user.save(update_fields=["is_active"])
        login(request, user)
        messages.success(request, "E-mail подтверждён. Добро пожаловать.")
        return redirect("home")

    messages.error(request, "Ссылка активации недействительна или устарела.")
    return redirect("register")
def send_activation_email(user, activate_link):
    ctx = {"user": user, "activate_link": activate_link, "site_name": "BonArt Auction"}
    html = render_to_string("emails/account_activation.html", ctx)
    text = render_to_string("emails/account_activation.txt", ctx)
    msg = EmailMultiAlternatives(
        subject="Подтверждение e-mail — BonArt Auction",
        body=text,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        to=[user.email],
    )
    msg.attach_alternative(html, "text/html")
    msg.send(fail_silently=False)

def auctions_list(request):
    t = now()

    # считаем количество лотов у каждого аукциона
    qs = (Auction.objects
          .annotate(lots_count=Count('lots', distinct=True))
          .order_by('-start_time'))

    live     = qs.filter(is_active=True, start_time__lte=t, end_time__gt=t)
    upcoming = qs.filter(start_time__gt=t, is_active=True)
    ended    = qs.exclude(id__in=live.values('id')).exclude(id__in=upcoming.values('id'))

    return render(request, 'auctions/auction_list.html', {
        'live_auctions': live,
        'upcoming_auctions': upcoming,
        'ended_auctions': ended,
    })

def lot_list(request):
    lot_type = request.GET.get('lot_type')
    qs = Lot.objects.all().order_by('lot_number')
    if lot_type == 'top':
        qs = qs.filter(lot_type='top')
    # Аннотируем максимальную ставку (None, если ставок нет)
    qs = qs.annotate(max_bid=Max('bids__bid_amount'))

    paginator = Paginator(qs, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(request, 'auctions/lot_list.html', {
        'page_obj': page_obj,
        'lot_type': lot_type,
    })

from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Max

FIRST_LIVE_BID = Decimal("50000")
LOT_DURATION = 40


# views.py
from decimal import Decimal, ROUND_HALF_UP
def process_absentee_autobid(lot) -> None:
    """
    Если есть активная заочная с max_amount > текущей live-цены,
    автоматически создаём LIVE-ставку от этого пользователя на (current + шаг),
    но не выше его max_amount.
    """
    inc = lot.auction.min_bid_increment or Decimal('0')
    current = lot.current_price or lot.start_price

    # Текущий live-лидер (если есть)
    top_live = (
        lot.bids.filter(bid_type=Bid.BID_TYPE_LIVE, status='active')
           .order_by('-bid_amount', '-bid_time')
           .first()
    )
    live_user_id = top_live.user_id if top_live else None

    # Топовая заочная (мы поддерживаем одну active)
    abs_top = (
        lot.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE, status='active')
           .order_by('-max_amount', 'bid_time')
           .first()
    )
    if not abs_top:
        return

    # Если live-лидер — тот же пользователь, ничего не делаем
    if live_user_id == abs_top.user_id:
        return

    needed = (current + inc).quantize(Decimal('1'))
    if abs_top.max_amount is None or abs_top.max_amount < needed:
        return  # не может перебить текущую цену

    counter = min(abs_top.max_amount, needed).quantize(Decimal('1'))

    # Создаём авто-LIVE ставку от заочного лидера
    new_bid = Bid.objects.create(
        lot=lot,
        user=abs_top.user,
        bid_amount=counter,
        bid_type=Bid.BID_TYPE_LIVE,
        status='active',
        max_amount=None,
    )

    # Предыдущий live-лидер (если был) помечаем outbid
    if top_live and top_live.status == 'active':
        top_live.status = 'outbid'
        top_live.save(update_fields=['status'])

    # Фиксируем новую текущую цену
    if lot.current_price != counter:
        Lot.objects.filter(pk=lot.pk).update(current_price=counter)
        lot.current_price = counter

    # Все заочные, чей максимум уже не дотягивает до текущей, — outbid
    Bid.objects.filter(
        lot=lot,
        bid_type=Bid.BID_TYPE_ABSENTEE,
        status='active',
        max_amount__lte=lot.current_price
    ).update(status='outbid')
def _relabel_absentee_statuses(lot) -> None:
    """
    Оставляем active только у ТОП заочной (макс max_amount; при равенстве — более ранняя по времени),
    все остальные заочные помечаем как outbid. Работает и если часть уже была outbid.
    """
    abs_bids = list(
        lot.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE, status__in=["active", "outbid"])
        .order_by("-max_amount", "bid_time")
    )
    if not abs_bids:
        return

    top = abs_bids[0]
    rest_ids = [b.id for b in abs_bids[1:]]

    # все, кроме топовой, становятся outbid
    if rest_ids:
        Bid.objects.filter(id__in=rest_ids).exclude(status="outbid").update(status="outbid")

    # топ — active
    if top.status != "active":
        top.status = "active"
        top.save(update_fields=["status"])


def _calc_proxy_price(lot) -> Decimal:
    """
    Виртуальная текущая цена ДО старта:
    runner + шаг, но не выше max лидера и не ниже старта.
    ВАЖНО: используем и active, и outbid, чтобы видеть «runner».
    """
    inc   = lot.auction.min_bid_increment or Decimal("0")
    start = lot.start_price

    bids = list(
        lot.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE, status__in=["active", "outbid"])
        .order_by("-max_amount", "bid_time")
    )
    if not bids:
        price = start
    else:
        top = bids[0]
        runner_max = bids[1].max_amount if len(bids) >= 2 else (start - inc)
        price = max(start, min(top.max_amount, runner_max + inc))

    return Decimal(price).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _pre_live_proxy_state(lot):
    """
    Для шаблона: (price, price_with_commission, leader_user_id) до старта торгов.
    Берём ВСЕ заочные (active+outbid), чтобы корректно посчитать runner+шаг.
    """
    inc   = lot.auction.min_bid_increment or Decimal("0")
    start = lot.start_price

    bids = list(
        lot.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE, status__in=["active", "outbid"])
           .order_by("-max_amount", "bid_time")
    )

    if not bids:
        price = start
        leader_user_id = None
    else:
        top = bids[0]
        leader_user_id = top.user_id
        runner_max = bids[1].max_amount if len(bids) >= 2 else (start - inc)
        price = max(start, min(top.max_amount, runner_max + inc))

    price = price.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    pct   = lot.auction.commission_percent / Decimal("100")
    total = (price * (Decimal("1") + pct)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return price, total, leader_user_id


# ---------------- ЛЕСТНИЧНЫЙ ШАГ ----------------
def dynamic_increment_for(amount: Decimal) -> Decimal:
    a = Decimal(amount or 0)
    if a < Decimal("100000"):
        return Decimal("5000")
    elif a < Decimal("200000"):
        return Decimal("10000")
    elif a < Decimal("500000"):
        return Decimal("20000")
    elif a < Decimal("1000000"):
        return Decimal("50000")
    elif a < Decimal("2000000"):
        return Decimal("100000")
    else:
        return Decimal("200000")

def build_steps(first_price: Decimal, count: int = 20) -> list[Decimal]:
    steps: list[Decimal] = []
    price = Decimal(first_price or 0)
    for _ in range(count):
        steps.append(price.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        price += dynamic_increment_for(price)
    return steps
# ============================


def lot_detail(request, lot_slug):
    lot = get_object_or_404(Lot, slug=lot_slug)

    # последняя заочная пользователя (даже если перебита)
    user_absentee = None
    user_absentee_is_outbid = False
    if request.user.is_authenticated:
        user_absentee = (
            Bid.objects.filter(
                lot=lot, user=request.user, bid_type=Bid.BID_TYPE_ABSENTEE
            ).order_by("-bid_time").first()
        )
        user_absentee_is_outbid = bool(user_absentee and user_absentee.status == "outbid")

    # агрегаты
    active_bids_max = lot.bids.filter(status="active").aggregate(Max("bid_amount"))["bid_amount__max"]

    # навигация
    previous_lot = Lot.objects.filter(id__lt=lot.id).order_by("-id").first()
    next_lot     = Lot.objects.filter(id__gt=lot.id).order_by("id").first()

    # депозит
    user_deposit = (
        Deposit.objects.filter(user=request.user, status__in=["completed", "manual"]).first()
        if request.user.is_authenticated else None
    )

    # режимы
    auction      = lot.auction
    current_time = now()
    allow_remote = current_time < auction.start_time
    allow_online = (current_time >= auction.start_time) and (not auction.is_closed())

    # прокси (для отображения)
    pre_leader_price = pre_leader_total = pre_leader_user_id = None
    if allow_remote:
        pre_leader_price, pre_leader_total, pre_leader_user_id = _pre_live_proxy_state(lot)

    # есть ли вообще заочные по лоту (важно!)
    any_absentee_exists = lot.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE).exists()

    # ===== считаем bid_steps правильно =====
    if allow_remote:
        if not any_absentee_exists:
            # вообще НЕТ заочных → первая = СТАРТ (будет 50 000)
            first = Decimal(lot.start_price)
        else:
            # есть заочные → от виртуальной текущей + ДИНАМИЧЕСКИЙ шаг
            base  = Decimal(pre_leader_price or lot.start_price)
            first = base + dynamic_increment_for(base)

        # если у пользователя уже есть заочная — не ниже (его max + шаг от max)
        if user_absentee:
            ua_max  = Decimal(user_absentee.max_amount)
            ua_bump = ua_max + dynamic_increment_for(ua_max)
            if first < ua_bump:
                first = ua_bump
    else:
        # live: пока нет current_price → первая = старт;
        # как только есть current → первая = current + ДИНАМИЧЕСКИЙ шаг
        if lot.current_price is None:
            first = Decimal(lot.start_price)
        else:
            base  = Decimal(lot.current_price)
            first = base + dynamic_increment_for(base)

    first = first.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    bid_steps = build_steps(first, count=20)
    # ======================================

    # избранное
    bookmarked_lot_ids = (
        list(Bookmark.objects.filter(user=request.user).values_list("lot_id", flat=True))
        if request.user.is_authenticated else []
    )

    return render(request, "auctions/lot_detail.html", {
        "lot": lot,
        "user_absentee": user_absentee,
        "user_absentee_is_outbid": user_absentee_is_outbid,
        "max_bid": active_bids_max,
        "allow_remote": allow_remote,
        "allow_online": allow_online,
        "bid_steps": bid_steps,
        "user_deposit": user_deposit,
        "bookmarked_lot_ids": bookmarked_lot_ids,
        "previous_lot": previous_lot,
        "next_lot": next_lot,
        "pre_leader_price": pre_leader_price,
        "pre_leader_total": pre_leader_total,
        "pre_leader_user_id": pre_leader_user_id,
    })

@csrf_exempt
def googlepay_deposit(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)  # Загружаем JSON-данные
            logger.info(f"📥 Полученные данные: {data}")  # Логируем данные

            # Проверяем, есть ли ключи в запросе
            required_fields = ["lotId", "amount", "googlePayToken"]
            for field in required_fields:
                if field not in data:
                    return JsonResponse({"success": False, "message": f"Отсутствует поле {field}"}, status=400)

            lot_id = data["lotId"]
            amount = data["amount"]
            google_pay_token = data["googlePayToken"]

            # Отправляем платеж
            response = send_googlepay_payment(lot_id, amount, google_pay_token)
            logger.info(f"✅ Ответ от ePay: {response}")

            if response.get("resultCode") == "100":  # 100 = Успех
                return JsonResponse({"success": True, "message": "Платеж успешен"})
            else:
                return JsonResponse({"success": False, "message": response.get("resultMessage", "Ошибка платежа")}, status=400)

        except json.JSONDecodeError:
            return JsonResponse({"success": False, "message": "Ошибка парсинга JSON"}, status=400)
        except Exception as e:
            logger.error(f"❌ Ошибка обработки запроса: {e}")
            return JsonResponse({"success": False, "message": "Внутренняя ошибка сервера"}, status=500)

    return JsonResponse({"success": False, "message": "Метод не разрешен"}, status=405)
def applepay_deposit(request):
    """Оплата депозита через Apple Pay"""
    if request.method == "POST":
        data = request.POST
        lot_id = data.get("lotId")
        amount = float(data.get("amount"))
        user_email = data.get("email")
        apple_token = data.get("appleToken")
        exp_date = data.get("expDate")

        if not all([lot_id, amount, user_email, apple_token, exp_date]):
            return JsonResponse({"error": "Некорректные данные"}, status=400)

        payment_response = send_applepay_payment(lot_id, amount, user_email, apple_token, exp_date)

        if "id" in payment_response:
            # Создаём запись о депозите
            lot = Lot.objects.get(id=lot_id)
            Deposit.objects.create(user=request.user, lot=lot, amount=amount)
            return JsonResponse(payment_response)

        return JsonResponse({"error": "Ошибка платежа"}, status=400)

    return JsonResponse({"error": "Метод не поддерживается"}, status=405)
@csrf_exempt
def get_access_token(request):
    url = "https://epay-oauth.homebank.kz/oauth2/token"

    # Генерируем secret_hash
    invoice_id = "000088"  # Пример инвойса, генерируй динамически
    amount = 10  # В тиынах
    currency = "KZT"
    terminal = settings.EPAY_TERMINAL_ID

    secret_string = f"{invoice_id}{settings.EPAY_CLIENT_SECRET}"
    secret_hash = hashlib.sha256(secret_string.encode()).hexdigest()

    data = {
        "grant_type": "client_credentials",
        "scope": "webapi usermanagement email_send verification statement statistics payment",
        "client_id": settings.EPAY_CLIENT_ID,
        "client_secret": settings.EPAY_CLIENT_SECRET,
        "invoiceID": invoice_id,
        "amount": amount,
        "currency": currency,
        "terminal": terminal,
        "secret_hash": secret_hash
    }

    response = requests.post(url, data=data)

    if response.status_code == 200:
        return JsonResponse(response.json())

    return JsonResponse({"error": "Ошибка получения токена", "details": response.json()}, status=400)

@require_POST
def bulk_auto_pay_from_deposit(request):
    selected_ids = request.POST.getlist("selected_lots")
    user = request.user
    lots = Lot.objects.filter(id__in=selected_ids, winner=user, is_sold=False)

    deposit = Deposit.objects.filter(user=user, status__in=['completed', 'manual']).first()
    if not deposit:
        messages.error(request, "❌ У вас нет активного депозита.")
        return redirect("profile")

    deposit_balance = deposit.amount
    paid_lots = []
    total_cost = Decimal("0.00")

    for lot in lots:
        final_price = _price_with_commission(lot)

        if deposit_balance >= final_price:
            lot.is_sold = True
            lot.save()

            deposit_balance -= final_price
            total_cost += final_price

            LotPayment.objects.create(
                lot=lot,
                user=user,
                amount=Decimal("0.00"),
                invoice_id=f"bulk-{lot.id}-{int(time.time())}",
                status="paid_from_deposit"
            )
            paid_lots.append(lot.title)

    if paid_lots:
        deposit.amount = deposit_balance
        deposit.status = "refunded" if deposit_balance > 0 else "used"
        deposit.save()
        messages.success(request, f"✅ Оплачены лоты: {', '.join(paid_lots)}. Остаток депозита: {deposit_balance} KZT")
    else:
        messages.warning(request, "❗ Недостаточно средств в депозите для оплаты выбранных лотов.")

    return redirect("profile")

@login_required
def auto_pay_from_deposit(request, lot_id):
    lot = get_object_or_404(Lot, id=lot_id, winner=request.user, is_sold=False)
    user = request.user

    final_price = _price_with_commission(lot)
    deposit = Deposit.objects.filter(user=user, status__in=['completed', 'manual']).first()

    if not deposit or deposit.amount < Decimal("0.00"):
        messages.error(request, "❌ Недостаточно депозита для оплаты.")
        return redirect('profile')

    if deposit.amount >= final_price:
        # ✅ Полностью покрываем цену
        lot.is_sold = True
        lot.save()

        # Списываем с депозита
        deposit.amount -= final_price
        deposit.save()

        # ✅ Записываем оплату
        LotPayment.objects.create(
            lot=lot,
            user=user,
            amount=Decimal("0.00"),
            invoice_id=f"depo-{int(time.time())}",
            status='paid_from_deposit'
        )

        # Проверяем, можно ли вернуть остаток или удалить депозит
        update_deposit_after_payment(user)

        messages.success(request, "✅ Лот успешно оплачен из депозита.")

    else:
        # ❗ Частично — надо доплатить
        messages.error(request, f"❌ Остаток депозита: {deposit.amount} KZT. Нужно доплатить: {final_price - deposit.amount} KZT.")
        return redirect('lot_payment', lot_id=lot.id)

    return redirect('profile')

# 🔹 Оплата депозита через ePay
@csrf_exempt
@login_required
def pay_deposit(request):
    """
    Оплата единого депозита через ePay.

    Важно:
    - Deposit у пользователя один (OneToOne/одна запись).
    - Если старый депозит был used/refunded/pending — разрешаем новую оплату.
    - Если депозит completed/manual и сумма больше 0 — новый депозит не создаём.
    - transaction_id должен совпадать с invoice_id, который уходит в ePay.
    """
    user = request.user
    invoice_id = str(int(time.time()))[-15:]

    deposit, created = Deposit.objects.get_or_create(
        user=user,
        defaults={
            "amount": Decimal("100000.00"),
            "status": "pending",
            "transaction_id": invoice_id,
        }
    )

    if not created:
        # Уже есть активный оплаченный/ручной депозит
        if deposit.status in ["completed", "manual"] and deposit.amount > Decimal("0.00"):
            return JsonResponse({
                "error": "У вас уже есть активный депозит"
            }, status=400)

        # Старый депозит был использован/возвращён/ожидает оплаты — переиспользуем запись
        deposit.amount = Decimal("100000.00")
        deposit.status = "pending"
        deposit.transaction_id = invoice_id
        deposit.save(update_fields=["amount", "status", "transaction_id"])

    secret_string = f"{invoice_id}{settings.EPAY_CLIENT_SECRET}"
    secret_hash = hashlib.sha256(secret_string.encode()).hexdigest()

    url = "https://epay-oauth.homebank.kz/oauth2/token"
    data = {
        "grant_type": "client_credentials",
        "scope": "payment",
        "client_id": settings.EPAY_CLIENT_ID,
        "client_secret": settings.EPAY_CLIENT_SECRET,
        "invoiceID": invoice_id,
        "amount": 100000,
        "currency": "KZT",
        "terminal": settings.EPAY_TERMINAL_ID,
        "secret_hash": secret_hash,
        "postLink": request.build_absolute_uri(reverse("epay_callback")),
        "failurePostLink": request.build_absolute_uri(reverse("epay_callback")),
    }

    response = requests.post(url, data=data)
    token_data = response.json()

    if response.status_code != 200 or "access_token" not in token_data:
        return JsonResponse({
            "error": "Ошибка получения платежного токена",
            "details": token_data
        }, status=400)

    return JsonResponse({
        "auth": {
            "access_token": token_data["access_token"],
            "expires_in": token_data["expires_in"],
            "token_type": "Bearer"
        },
        "invoice_id": invoice_id,
        "amount": 100000,
    })


@csrf_exempt
@login_required
def lot_payment(request, lot_id):
    lot = get_object_or_404(Lot, id=lot_id, winner=request.user, is_sold=False)
    user = request.user

    
    final_price      = _price_with_commission(lot)
    deposit = Deposit.objects.filter(user=user, status__in=['completed', 'manual']).first()
    deposit_amount = deposit.amount if deposit else Decimal('0.00')
    remaining_amount = final_price - deposit_amount

    if request.method == "GET":
        return render(request, 'auctions/lot_payment.html', {
            "lot": lot,
            "user": user,
            "final_price": final_price,
            "deposit_amount": deposit_amount,
            "remaining_amount": remaining_amount,
        })

    # ✅ Если депозит покрывает оплату
    if remaining_amount <= 0:
        lot.is_sold = True
        lot.save()

        # Обновляем депозит — вычитаем стоимость лота
        if deposit:
            deposit.status = 'completed'
            deposit.amount = deposit_amount - final_price  # остаток на возврат
            deposit.save()

        LotPayment.objects.create(
            lot=lot,
            user=user,
            amount=Decimal('0.00'),
            invoice_id=f"depo-{int(time.time())}",
            status='paid_from_deposit'
        )

        messages.success(request, f"✅ Лот оплачен за счёт депозита. К возврату: {deposit.amount} KZT.")
        return redirect('profile')

    invoice_id = str(int(time.time()))[-15:]
    secret_string = f"{invoice_id}{settings.EPAY_CLIENT_SECRET}"
    secret_hash = hashlib.sha256(secret_string.encode()).hexdigest()

    url = "https://epay-oauth.homebank.kz/oauth2/token"
    data = {
        "grant_type": "client_credentials",
        "scope": "webapi usermanagement email_send verification statement statistics payment",
        "client_id": settings.EPAY_CLIENT_ID,
        "client_secret": settings.EPAY_CLIENT_SECRET,
        "invoiceID": invoice_id,
        "amount": int(remaining_amount),
        "currency": "KZT",
        "terminal": "c578ece4-6916-4f5b-9702-a12ae223c473",
        "secret_hash": secret_hash,
        "postLink": request.build_absolute_uri(reverse("epay_callback")),
        "failurePostLink": request.build_absolute_uri(reverse("epay_callback")),
    }

    response = requests.post(url, data=data)
    token_data = response.json()

    if response.status_code != 200 or "access_token" not in token_data:
        return JsonResponse({"error": "Ошибка получения токена", "details": token_data}, status=400)

    # ✅ Создаём запись об оплате лота
    LotPayment.objects.create(
        lot=lot,
        user=user,
        amount=Decimal(remaining_amount),
        invoice_id=invoice_id,
        status='pending'
    )

    return JsonResponse({
        "token": token_data["access_token"],
        "invoice_id": invoice_id,
        "amount": int(remaining_amount),
    })

@csrf_exempt
def epay_callback(request):
    print(f"✅ CALLBACK получен: method={request.method}, content_type={request.content_type}")
    data = {}

    try:
        if request.method == "POST":
            if request.content_type == "application/json":
                body = request.body.decode("utf-8")
                print(f"🧾 RAW BODY: {body}")
                data = json.loads(body)
            else:
                data = request.POST.dict()
                print(f"🧾 POST DATA: {data}")
        elif request.method == "GET":
            data = request.GET.dict()
            print(f"🧾 GET DATA: {data}")
        else:
            return JsonResponse({"error": "Метод не поддерживается"}, status=405)
    except Exception as e:
        print("❌ Ошибка при чтении данных:", e)
        return JsonResponse({"error": "Ошибка при чтении данных"}, status=400)

    print(f"📨 Полученные данные: {data}")

    invoice_id = data.get("invoiceId") or data.get("invoiceID") or data.get("order_id")
    status = data.get("code", "").lower()

    if not invoice_id:
        return JsonResponse({"error": "Не найден invoiceId"}, status=400)

    if status != "ok":
        print(f"⚠️ Платёж не подтверждён: {status}")
        return JsonResponse({"status": "не успешно"}, status=200)

    # 1. Попытка найти оплату депозита
    deposit = Deposit.objects.filter(transaction_id=invoice_id).first()
    if deposit:
        deposit.status = "completed"
        deposit.save()
        print(f"✅ Депозит пользователя {deposit.user} обновлён до 'completed'")
        return JsonResponse({"status": "успешно"})

    lot_payment = LotPayment.objects.filter(invoice_id=invoice_id).first()
    if lot_payment:
        if lot_payment.status != 'completed':
            lot_payment.status = "completed"
            lot_payment.save()

            lot = lot_payment.lot
            lot.is_sold = True
            lot.save()
            print(f"✅ Лот '{lot.title}' оплачен и помечен как проданный!")
        else:
            print(f"ℹ️ Платёж по лоту уже завершён ранее.")
            
        return JsonResponse({"status": "успешно"})

    print(f"❌ Не найдено ни Deposit, ни LotPayment по invoiceId {invoice_id}")
    return JsonResponse({"error": "Платёж не найден"}, status=404)

def payment_fail(request):
    """
    Отображает страницу, когда оплата не прошла.
    """
    return render(request, 'auctions/payment_fail.html')

@login_required
def profile(request):
    """
    Профиль только показывает данные.

    Важно:
    здесь нельзя автоматически менять статус депозита на used/refunded.
    Иначе вручную внесённый или заново оплаченный депозит может сбрасываться
    при обычном открытии профиля.
    """
    try:
        user_profile = request.user.userprofile
    except UserProfile.DoesNotExist:
        user_profile = None

    active_bids = Bid.objects.filter(
        user=request.user,
        status__in=['active', 'outbid']
    ).select_related('lot__auction')

    winning_bids = Bid.objects.filter(
        user=request.user,
        status='winner'
    ).select_related('lot__auction')

    losing_bids = Bid.objects.filter(
        user=request.user,
        status='lost'
    ).select_related('lot__auction')

    purchase_history = Lot.objects.filter(
        winner=request.user,
        is_sold=True
    ).select_related('auction')

    deposit = Deposit.objects.filter(user=request.user).first()
    refundable_amount = None

    if deposit and deposit.status in ['completed', 'manual', 'refunded']:
        refundable_amount = deposit.amount if deposit.amount > Decimal("0.00") else None

    bookmarked_lots = Lot.objects.filter(bookmarked_by__user=request.user)

    return render(request, 'auctions/profile.html', {
        'user_profile': user_profile,
        'active_bids': active_bids,
        'winning_bids': winning_bids,
        'losing_bids': losing_bids,
        'purchase_history': purchase_history,
        'deposits': Deposit.objects.filter(user=request.user),
        'refundable_amount': refundable_amount,
        'bookmarked_lots': bookmarked_lots,
    })


class CustomLoginView(auth_views.LoginView):
    template_name = 'auctions/login.html'
    redirect_authenticated_user = True

    def form_invalid(self, form):
        messages.error(self.request, "Неверные имя пользователя или пароль.")
        return super().form_invalid(form)

    def form_valid(self, form):
        messages.success(self.request, "Вы успешно вошли в систему.")
        return super().form_valid(form)

    def get_success_url(self):
        url = self.get_redirect_url()
        if url:
            return url
        return reverse_lazy('home')


@login_required
def my_bids(request):
    """Отображает все текущие ставки пользователя на активных аукционах."""
    active_bids = Bid.objects.filter(
        user=request.user,
        status='active',
        lot__auction__is_active=True
    ).select_related('lot__auction')

    deposit = Deposit.objects.filter(
        user=request.user,
        status__in=['completed', 'manual', 'pending']
    ).first()

    bids_with_deposits = [(bid, deposit) for bid in active_bids]

    return render(request, "auctions/my_bids.html", {
        "bids_with_deposits": bids_with_deposits
    })


@login_required
def my_bids_history(request):
    """Отображает исторические ставки пользователя на завершённых аукционах."""
    user_bids = Bid.objects.filter(
        user=request.user,
        lot__auction__is_active=False
    ).order_by("-bid_time").select_related('lot__auction')

    deposit = Deposit.objects.filter(
        user=request.user,
        status__in=['completed', 'manual', 'refunded', 'used']
    ).first()

    bids_with_deposits = [(bid, deposit) for bid in user_bids]

    return render(request, "auctions/my_bids_history.html", {
        "bids_with_deposits": bids_with_deposits
    })


@login_required
def send_telegram_notification(request):
    """Отправка уведомления в Telegram для всех пользователей с Telegram ID"""
    message = "Администратор отправил вам сообщение."

    # Находим всех пользователей, у которых есть Telegram ID
    user_profiles = UserProfile.objects.exclude(telegram_chat_id=None).exclude(telegram_chat_id="")

    if not user_profiles.exists():
        return JsonResponse({"error": "Нет пользователей с Telegram ID"}, status=400)

    # Отправляем сообщение всем пользователям
    for profile in user_profiles:
        send_telegram_message(profile.telegram_chat_id, message)

    return JsonResponse({"success": f"Сообщение отправлено {user_profiles.count()} пользователям."})


def turbo_rss_feed(request):
    """Генерация RSS-канала Яндекс Турбо с изображениями"""
    lots = Lot.objects.filter(is_sold=False).order_by("-created_at")[:20]

    # Начало RSS
    rss_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:turbo="http://turbo.yandex.ru">
<channel>
    <title>{escape("BonArt Auction - Турбо-страницы")}</title>
    <link>{settings.SITE_URL}/rss/</link>
    <description>{escape("Лоты на аукционах BonArt")}</description>
    <lastBuildDate>{now().strftime("%a, %d %b %Y %H:%M:%S +0000")}</lastBuildDate>
"""

    # Добавляем лоты в RSS
    for lot in lots:
        lot_link = f"{settings.SITE_URL}/lot/{lot.slug}/"
        lot_title = escape(lot.title.encode('utf-8').decode('utf-8'))
        lot_description = escape(lot.description.encode('utf-8').decode('utf-8'))
        
        # Получаем первую картинку, если есть
        image = lot.images.first()
        image_url = f"{settings.SITE_URL}{image.image.url}" if image else ""

        rss_content += f"""
    <item turbo="true">
        <title>{lot_title}</title>
        <link>{lot_link}</link>
        <description>{lot_description}</description>
        <guid>{lot_link}</guid>
        <turbo:content>
        <![CDATA[
        <header>
            <h1>{lot_title}</h1>
        </header>
        {f'<figure><img src="{image_url}" alt="{lot_title}" /></figure>' if image_url else ""}
        <p>{lot_description}</p>
        <p><a href="{lot_link}">Перейти к аукциону</a></p>
        ]]>
        </turbo:content>
    </item>
"""

    # Закрываем RSS
    rss_content += "</channel></rss>"

    return HttpResponse(rss_content, content_type="application/rss+xml; charset=utf-8")



@login_required
def toggle_bookmark(request, lot_id):
    lot = get_object_or_404(Lot, id=lot_id)
    bm, created = Bookmark.objects.get_or_create(user=request.user, lot=lot)
    if not created:
        bm.delete()
    # вернём пользователя туда, откуда пришёл, или на список лотов
    return redirect(request.GET.get('next', 'lot_list'))

@login_required
def bookmark_list(request):
    # Фильтрация: будущие/завершённые
    view = request.GET.get('view', 'future')
    now = timezone_now()
    bms = Bookmark.objects.filter(user=request.user)
    lots = Lot.objects.filter(id__in=bms.values_list('lot_id', flat=True))
    if view == 'future':
        lots = lots.filter(auction__start_time__gt=now)
    else:
        lots = lots.filter(auction__end_time__lt=now)

    # Поиск по названию лота
    q = request.GET.get('q')
    if q:
        lots = lots.filter(title__icontains=q)

    # По фильтру по дому аукциона
    house = request.GET.get('house')
    if house and house != 'all':
        lots = lots.filter(auction__house__slug=house)

    # Передаём в шаблон
    context = {
        'lots': lots,
        'count': lots.count(),
        'view': view,
        'q': q or '',
        'house': house or 'all',
        'houses': Lot.objects.values_list('auction__house__name', 'auction__house__slug').distinct(),
    }
    return render(request, 'auctions/bookmark_list.html', context)

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

FIRST_LIVE_BID = Decimal("50000")
LOT_DURATION   = 40  # секунд

# --- Динамический шаг по порогам ---
# Порог (верхний, не включая) -> шаг
STEP_TABLE = [
    (Decimal('100000'),      Decimal('5000')),     # < 100 000 → +5 000
    (Decimal('300000'),      Decimal('10000')),    # 100 000–299 999 → +10 000
    (Decimal('1000000'),     Decimal('20000')),    # 300 000–999 999 → +20 000
    (Decimal('3000000'),     Decimal('50000')),    # 1 000 000–2 999 999 → +50 000
    (Decimal('999999999999'),Decimal('100000')),   # ≥ 3 000 000 → +100 000
]

def calc_increment(amount: Decimal) -> Decimal:
    """Вернуть шаг ставки для указанной суммы по таблице порогов."""
    a = Decimal(amount or 0)
    for limit, step in STEP_TABLE:
        if a < limit:
            return step
    return Decimal('10000')


# --- Служебные хелперы (как были) ---

def _price_with_commission(lot: Lot):
    base = lot.current_price or lot.start_price
    pct  = (lot.auction.commission_percent or 0) / Decimal('100')
    total = base * (Decimal('1') + Decimal(pct))
    return total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def _price_with_commission_from(amount: Decimal, auction) -> Decimal:
    pct = (auction.commission_percent or Decimal('0')) / Decimal('100')
    return (amount * (Decimal('1') + pct)).quantize(Decimal('0.01'), ROUND_HALF_UP)

def _close_lot_inline(lot: Lot):
    # 1) победитель среди live
    top_live = (lot.bids
        .filter(bid_type=Bid.BID_TYPE_LIVE, status='active')
        .order_by('-bid_amount', '-bid_time')
        .first())

    if top_live:
        lot.winner = top_live.user
        lot.current_price = top_live.bid_amount
        lot.status = 'won'
        top_live.status = 'winner'
        top_live.save(update_fields=['status'])
    else:
        # 2) иначе — лучший заочник по стартовой цене
        abs_top = (lot.bids
            .filter(bid_type=Bid.BID_TYPE_ABSENTEE, status='active')
            .order_by('-max_amount', 'bid_time')
            .first())
        if abs_top:
            lot.winner = abs_top.user
            lot.current_price = lot.start_price
            lot.status = 'won'
            abs_top.bid_amount = lot.start_price
            abs_top.bid_type   = Bid.BID_TYPE_LIVE
            abs_top.status     = 'winner'
            abs_top.save(update_fields=['bid_amount', 'bid_type', 'status'])
        else:
            lot.status = 'unsold'

    lot.live_ends_at = None
    lot.save(update_fields=['winner', 'current_price', 'status', 'live_ends_at'])
    lot.bids.filter(bid_type=Bid.BID_TYPE_LIVE, status='active').exclude(
        status='winner'
    ).update(status='outbid')


# --- Приём ставок ---

@login_required
@require_POST
@transaction.atomic
def place_bid(request, lot_slug):
    logger = logging.getLogger(__name__)

    def _queue_outbid_emails(*, notify_user_ids, lot, current_price):
        """Отправляем письма только заочникам, которых 'сняло'."""
        if not notify_user_ids:
            return

        lot_url  = request.build_absolute_uri(reverse("lot_detail", args=[lot.slug]))
        live_url = request.build_absolute_uri(reverse("live_auction", args=[lot.auction_id]))
        User = get_user_model()

        def _notify_after_commit():
            sent = 0
            # Пытаемся использовать HTML-шаблон, если он есть
            try:
                from .utils import send_outbid_email as _html_outbid  # опционально
            except Exception:
                _html_outbid = None

            for u in User.objects.filter(id__in=notify_user_ids).only("id", "email", "username"):
                if not u.email:
                    continue
                try:
                    if _html_outbid:
                        _html_outbid(
                            user=u,
                            lot=lot,
                            current_price=int(current_price),
                            lot_url=lot_url,
                            live_url=live_url,
                        )
                    else:
                        # Текстовый фоллбек
                        send_mail(
                            subject=f"Вашу заочную ставку перебили — {lot.title}",
                            message=(
                                f"Ваша заочная ставка по лоту «{lot.title}» была перебита.\n"
                                f"Текущая цена: {int(current_price):,} KZT\n"
                                f"Лот: {lot_url}\n"
                            ).replace(",", " "),
                            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
                            recipient_list=[u.email],
                            fail_silently=True,  # на отладке можно False
                        )
                    sent += 1
                except Exception:
                    logger.exception("Outbid mail send failed user_id=%s lot=%s", u.id, lot.id)
            logger.info("Outbid: lot=%s notified=%s", lot.id, sent)

        transaction.on_commit(_notify_after_commit)

    try:
        lot     = Lot.objects.select_for_update().get(slug=lot_slug, is_sold=False)
        auction = lot.auction
        now_ts  = timezone_now()
        user    = request.user

        if auction.is_closed() or not auction.is_active:
            raise ValueError("❌ Торги завершены.")

        deposit = getattr(user, "deposit", None)
        if not deposit or deposit.status not in ["completed", "manual"]:
            raise ValueError("💳 Оплатите депозит в профиле.")

        bid_type   = request.POST.get("bid_type")
        raw_amount = request.POST.get("bid_amount")
        try:
            bid_amount = Decimal(raw_amount)
        except (TypeError, InvalidOperation):
            raise ValueError("❌ Неправильная сумма ставки.")

        if bid_type not in ("remote", "online"):
            raise ValueError("❌ Неверный тип ставки.")
        if bid_type == "remote" and now_ts >= auction.start_time:
            raise ValueError("❌ Заочная — только до старта.")
        if bid_type == "online" and now_ts < auction.start_time:
            raise ValueError("❌ Онлайн — только после старта.")

        # --- минимально допустимая с учётом динамического шага ---
        if bid_type == "online":
            has_live = Bid.objects.filter(lot=lot, bid_type=Bid.BID_TYPE_LIVE).exists()
            if not has_live:
                min_allowed = lot.start_price
            else:
                effective_cur = (lot.current_price or lot.start_price)
                step = calc_increment(effective_cur)
                min_allowed = (effective_cur + step).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        else:
            min_allowed = lot.start_price

        if bid_amount < min_allowed:
            raise ValueError(f"❌ Ставка должна быть не меньше {min_allowed} KZT.")

        # =================== ЗАОЧНАЯ ===================
        if bid_type == "remote":
            abs_before = set(
                Bid.objects.filter(
                    lot=lot, bid_type=Bid.BID_TYPE_ABSENTEE, status="active"
                ).values_list("user_id", flat=True)
            )

            existing = (
                Bid.objects
                .filter(lot=lot, user=user,
                        bid_type=Bid.BID_TYPE_ABSENTEE, status="active")
                .order_by("-id")
                .first()
            )

            if existing:
                if bid_amount <= existing.max_amount:
                    raise ValueError(
                        f"❌ Новая заочная должна быть больше вашей текущей {existing.max_amount} KZT."
                    )
                existing.max_amount = bid_amount
                existing.bid_amount = bid_amount
                existing.save(update_fields=["max_amount", "bid_amount"])
            else:
                Bid.objects.create(
                    lot=lot, user=user,
                    bid_amount=bid_amount,
                    bid_type=Bid.BID_TYPE_ABSENTEE,
                    status="active",
                    max_amount=bid_amount,
                )

            # перераздать статусы + прокси-цена до старта
            _relabel_absentee_statuses(lot)
            if now_ts < auction.start_time:
                new_proxy = _calc_proxy_price(lot)
                if lot.current_price != new_proxy:
                    Lot.objects.filter(pk=lot.pk).update(current_price=new_proxy)
                    lot.current_price = new_proxy

            abs_after = set(
                Bid.objects.filter(
                    lot=lot, bid_type=Bid.BID_TYPE_ABSENTEE, status="active"
                ).values_list("user_id", flat=True)
            )
            notify_ids = abs_before - abs_after
            notify_ids.discard(user.id)

            _queue_outbid_emails(
                notify_user_ids=notify_ids,
                lot=lot,
                current_price=(lot.current_price or bid_amount),
            )

            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse({"ok": True})
            return redirect("lot_detail", lot_slug=lot.slug)

        # =================== LIVE ===================
        abs_before = set(
            Bid.objects.filter(
                lot=lot, bid_type=Bid.BID_TYPE_ABSENTEE, status="active"
            ).values_list("user_id", flat=True)
        )

        bid = Bid.objects.create(
            lot=lot, user=user,
            bid_amount=bid_amount,
            bid_type=Bid.BID_TYPE_LIVE,
            status="active",
            max_amount=None,
        )

        lot.current_price = bid_amount
        lot.live_ends_at  = timezone_now() + datetime.timedelta(seconds=LOT_DURATION)
        lot.status        = "live"
        lot.save(update_fields=["current_price", "live_ends_at", "status"])

        # прежние live → outbid
        Bid.objects.filter(
            lot=lot, bid_type=Bid.BID_TYPE_LIVE, status="active"
        ).exclude(pk=bid.pk).update(status="outbid")

        # заочные, не перебивающие текущую live-цену → outbid
        Bid.objects.filter(
            lot=lot, bid_type=Bid.BID_TYPE_ABSENTEE, status="active",
            max_amount__lte=lot.current_price
        ).update(status="outbid")

        # авто-подъём заочных (как было)
        process_absentee_bids(lot)

        abs_after = set(
            Bid.objects.filter(
                lot=lot, bid_type=Bid.BID_TYPE_ABSENTEE, status="active"
            ).values_list("user_id", flat=True)
        )
        notify_ids = abs_before - abs_after
        notify_ids.discard(user.id)

        _queue_outbid_emails(
            notify_user_ids=notify_ids,
            lot=lot,
            current_price=(lot.current_price or bid_amount),
        )

        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": True})
        return redirect("lot_detail", lot_slug=lot.slug)

    except ValueError as e:
        msg = str(e)
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": msg}, status=400)
        messages.error(request, msg)
        return redirect("lot_detail", lot_slug=lot_slug)
    except Exception:
        messages.error(request, "Системная ошибка")
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": "Системная ошибка"}, status=500)
        return redirect("lot_detail", lot_slug=lot_slug)


def live_data(request, auction_id):
    auction = get_object_or_404(Auction, pk=auction_id)
    now_ts  = timezone_now()

    # До старта — обратный отсчёт
    if now_ts < auction.start_time:
        return JsonResponse({
            'started': False,
            'finished': False,
            'remaining_start': int((auction.start_time - now_ts).total_seconds()),
        })

    # Завершён или неактивен
    if (auction.end_time and now_ts >= auction.end_time) or not auction.is_active:
        return JsonResponse({'started': True, 'finished': True})

    with transaction.atomic():
        # Блокируем лоты этого аукциона на время вычислений
        lots = list(auction.lots.select_for_update().order_by('lot_number', 'id'))

        current = next((l for l in lots if l.status == 'live'), None)
        pending = [l for l in lots if l.status == 'pending']

        # Если live нет — запускаем первый pending (current_price НЕ трогаем)
        if current is None:
            if not pending:
                return JsonResponse({'started': True, 'finished': True})
            from datetime import timedelta
            current = pending[0]
            current.status = 'live'
            current.live_ends_at = now_ts + timedelta(seconds=LOT_DURATION)
            current.save(update_fields=['status', 'live_ends_at'])

        # Остаток времени
        remaining = (current.live_ends_at - now_ts).total_seconds() if current.live_ends_at else LOT_DURATION

        # Если время вышло — закрываем текущий и запускаем следующий
        if remaining <= 0:
            if hasattr(current, 'close_live') and callable(current.close_live):
                current.close_live()
            else:
                _close_lot_inline(current)

            nxt = auction.lots.filter(status='pending').order_by('lot_number', 'id').first()
            if not nxt:
                return JsonResponse({'started': True, 'finished': True})

            from datetime import timedelta
            nxt.status = 'live'
            nxt.live_ends_at = timezone_now() + timedelta(seconds=LOT_DURATION)
            nxt.save(update_fields=['status', 'live_ends_at'])

            current   = nxt
            remaining = LOT_DURATION

        # ----- вычисления состояния (БД не меняем) -----
        step           = auction.min_bid_increment or Decimal('0')
        db_has_current = current.current_price is not None
        effective_cur  = current.current_price or current.start_price
        
        
        step_dyn = calc_increment(effective_cur)

        # Кнопка "следующая ставка": если current ещё нет → старт; иначе current + шаг
        next_bid = (current.start_price if not db_has_current else (effective_cur + step_dyn))
        next_bid = next_bid.quantize(Decimal('1'), ROUND_HALF_UP)

        # Лента — только LIVE
        recent = list(
            current.bids.filter(bid_type=Bid.BID_TYPE_LIVE)
                        .order_by('-bid_time')
                        .values_list('bid_amount', flat=True)[:10]
        )
        recent.reverse()

        # Лидер среди LIVE
        top_live = (
            current.bids.filter(bid_type=Bid.BID_TYPE_LIVE, status='active')
                        .order_by('-bid_amount', '-bid_time')
                        .first()
        )
        top_user_id   = top_live.user_id if top_live else None
        top_user_name = top_live.user.username if top_live else ''

        # Лидер среди ЗАОЧНЫХ
        abs_top = (
            current.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE, status='active')
                        .order_by('-max_amount', 'bid_time')
                        .first()
        )

        # ЭФФЕКТИВНЫЙ лидер: live > absentee
        effective_top_user_id = top_user_id if top_user_id else (abs_top.user_id if abs_top else None)

        # Флаги для текущего пользователя (аккуратно для анонимов)
        is_top_user = bool(
            top_user_id and request.user.is_authenticated and top_user_id == request.user.id
        )
        is_effective_top_user = bool(
            effective_top_user_id and request.user.is_authenticated and effective_top_user_id == request.user.id
        )

        # Депозит обязателен; для анонимов считаем, что депозита нет
        needs_deposit = not (
            request.user.is_authenticated
            and hasattr(request.user, 'deposit')
            and request.user.deposit.status in ['completed', 'manual']
        )

        return JsonResponse({
            'started': True,
            'finished': False,

            'lot': {
                'slug':          current.slug,
                'title':         current.title,
                'description':   current.description,
                'image_url':     current.images.first().image.url if current.images.exists() else '',
                'start_price':   str(current.start_price),
                'lot_type':      current.lot_type,
                'needs_deposit': needs_deposit,
                'increment': str(step_dyn), 
            },

            'db_has_current':         db_has_current,
            'current_price':          str(effective_cur),
            'next_bid':               str(next_bid),
            'price_with_commission':  str(_price_with_commission_from(effective_cur, auction)),
            'remaining':              int(remaining),
            'total_bids':             current.bids.count(),

            'top_user_id':            top_user_id,
            'top_user_name':          top_user_name,
            'is_top_user':            is_top_user,
            'effective_top_user_id':  effective_top_user_id,
            'is_effective_top_user':  is_effective_top_user,

            'recent_bids':            [str(x) for x in recent],
        })

# --- Страница live (как просил — без лишнего) ---

@ensure_csrf_cookie
def live_auction(request, auction_id):
    auction = get_object_or_404(Auction, pk=auction_id)
    lots = auction.lots.order_by('lot_number', 'id')  # <-- порядок по номеру лота
    return render(request, 'auctions/live_auction.html', {
        'auction': auction,
        'lots': lots,
        'current_user_id': request.user.id,
        'show_sidebar': True,  # по умолчанию показываем
    })


@login_required
@require_POST
@transaction.atomic
def close_lot(request, auction_id, lot_slug):
    auction = get_object_or_404(Auction, pk=auction_id)
    lot     = get_object_or_404(Lot, auction=auction, slug=lot_slug)
    # закрываем
    lot.close_live()
    # ищем следующий pending
    nxt = auction.lots.filter(status='pending').order_by('id').first()
    if nxt:
        nxt.start_live()
        return JsonResponse({'next_slug': nxt.slug})
    return JsonResponse({'next_slug': None})


def lot_search(request):
    form = LotSearchForm(request.GET or None)
    query = request.GET.get('query', '')
    lots = Lot.objects.none()

    if query:
        lots = Lot.objects.filter(title__icontains=query) | Lot.objects.filter(description__icontains=query)

    context = {
        'form': form,
        'lots': lots,
        'query': query,
    }
    return render(request, 'auctions/search_results.html', context)


def csrf_failure(request, reason=""):
    """
    При ошибке CSRF — перелогиниваем пользователя и
    передаём ему параметр next, чтобы вернуться на ту же страницу.
    """
    next_url  = request.get_full_path()
    login_url = settings.LOGIN_URL
    return redirect(f"{login_url}?next={next_url}")


@sensitive_post_parameters()
@csrf_protect
def password_reset_brevo(request):
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()

        User = get_user_model()
        users = User.objects.filter(email__iexact=email, is_active=True)

        for user in users:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)

            reset_url = request.build_absolute_uri(
                f"/reset/{uid}/{token}/"
            )

            html_content = render_to_string(
                "auctions/password_reset_email.html",
                {
                    "user": user,
                    "reset_url": reset_url,
                    "protocol": "https",
                    "domain": request.get_host(),
                    "uid": uid,
                    "token": token,
                }
            )

            text_content = f"""
Здравствуйте!

Для восстановления пароля перейдите по ссылке:
{reset_url}

Если вы не запрашивали сброс пароля, просто проигнорируйте это письмо.
"""

            send_transactional_email(
                to_email=user.email,
                subject="Восстановление пароля BonArt Auction",
                html_content=html_content,
                text_content=text_content,
            )

            print(f"✅ Password reset sent to {user.email}")

        return redirect("password_reset_done")

    return render(request, "auctions/password_reset.html")
def password_reset_done(request):
    return render(
        request,
        'auctions/password_reset_done.html'
    )
    
from .services.planfix import create_planfix_task


def submit_artwork(request):
    if request.method == "POST":
        form = ArtworkSubmissionForm(request.POST)

        if form.is_valid():
            submission = form.save()

            # Фото произведения
            if request.FILES.get("painting"):
                SubmissionImage.objects.create(
                    submission=submission,
                    image=request.FILES["painting"],
                    image_type="painting"
                )

            # Фото оборота
            if request.FILES.get("back"):
                SubmissionImage.objects.create(
                    submission=submission,
                    image=request.FILES["back"],
                    image_type="back"
                )

            # Фото подписи
            if request.FILES.get("signature"):
                SubmissionImage.objects.create(
                    submission=submission,
                    image=request.FILES["signature"],
                    image_type="signature"
                )

            # Дополнительные фотографии
            for image in request.FILES.getlist("extra"):
                SubmissionImage.objects.create(
                    submission=submission,
                    image=image,
                    image_type="extra"
                )

            # Отправляем заявку в Planfix
            create_planfix_task(submission)

            return redirect("submit_success")

    else:
        form = ArtworkSubmissionForm()

    return render(
        request,
        "auctions/submit_artwork.html",
        {"form": form},
    )


def submit_success(request):
    return render(request, "auctions/submit_success.html")