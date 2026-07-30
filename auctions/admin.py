# auctions/admin.py

import datetime
import xml.etree.ElementTree as ET
from decimal import Decimal

import requests
from django import forms as dj_forms  # если нужно будет
from django.contrib import admin
from django.contrib.admin.sites import NotRegistered
from django.contrib.auth.admin import UserAdmin
from django.db.models import Count, Q
from django.urls import reverse
from django.utils.html import format_html
from django.utils.timezone import now as timezone_now
from django.utils.translation import gettext_lazy as _
from auctions.resources import BidResource
from auctions import forms  # если используешь формы — можно не трогать
from auctions.resources import CustomUserResource  # если используешь import-export ресурс
from auctions.signals import determine_winner
from .models import (
    Auction,
    Bid,
    CustomUser,
    Deposit,
    Lot,
    LotImage,
    LotPayment,
    UserProfile,
    EmailCampaign,
)
from import_export.admin import ImportExportModelAdmin


# ========== ACTIONS / HELPERS ==========

@admin.action(description='📣 Отправить уведомление в Telegram')
def send_telegram_notification(modeladmin, request, queryset):
    from .utils import send_telegram_message
    for auction in queryset:
        send_telegram_message(f'Новый аукцион: {auction.title}')
    modeladmin.message_user(request, "Telegram-уведомления отправлены.")

@admin.action(description='🔴 Завершить выбранные аукционы')
def close_selected_auctions(modeladmin, request, queryset):
    for auction in queryset:
        if auction.is_active and not auction.is_closed():
            auction.is_active = False
            auction.save(update_fields=["is_active"])
            determine_winner(auction)
    modeladmin.message_user(request, '✅ Выбранные аукционы завершены.')

def get_usd_to_kzt_from_nationalbank(default: Decimal = Decimal("460.00")) -> Decimal:
    try:
        resp = requests.get("https://nationalbank.kz/rss/rates_all.xml", timeout=10)
        resp.encoding = "utf-8"
        root = ET.fromstring(resp.text)
        for item in root.findall(".//item"):
            title = (item.find("title").text or "").strip()
            if title == "USD":
                description = (item.find("description").text or "").strip().replace(",", ".")
                return Decimal(description)
    except Exception:
        pass
    return default

@admin.action(description="💵 Обновить стартовую цену по курсу USD из НБ РК")
def update_price_and_deposit_by_nb_rate(modeladmin, request, queryset):
    usd_to_kzt = get_usd_to_kzt_from_nationalbank(Decimal("500"))
    base_usd = Decimal("100.00")
    updated = 0
    for lot in queryset:
        lot.start_price = (base_usd * usd_to_kzt).quantize(Decimal("0.01"))
        lot.deposit_amount = 100000
        lot.save(update_fields=["start_price", "deposit_amount"])
        updated += 1
    modeladmin.message_user(
        request,
        f"✅ Обновлено лотов: {updated}. Курс ≈ {usd_to_kzt} KZT за 1 USD."
    )


# ========== INLINES ==========

class LotImageInline(admin.TabularInline):
    model = LotImage
    extra = 1
    readonly_fields = ("preview",)

    def preview(self, obj):
        if getattr(obj, "image", None):
            return format_html('<img src="{}" width="100" height="100" style="border-radius:5px;"/>', obj.image.url)
        return "Нет изображения"


class UserBidInline(admin.TabularInline):
    """Все ставки пользователя (read-only)."""
    model = Bid
    fk_name = "user"
    extra = 0
    can_delete = False
    ordering = ("-bid_time",)
    fields = ("lot_link", "bid_amount", "status", "bid_type", "bid_time")
    readonly_fields = ("lot_link", "bid_amount", "status", "bid_type", "bid_time")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def lot_link(self, obj):
        if not obj or not obj.pk:
            return "—"
        url = reverse("admin:auctions_lot_change", args=[obj.lot_id])
        return format_html('<a href="{}">{}</a>', url, obj.lot.title)
    lot_link.short_description = "Лот"


class UserWinningBidInline(UserBidInline):
    """Только победившие ставки пользователя (read-only)."""
    verbose_name_plural = "Победившие ставки"

    def get_queryset(self, request):
        return super().get_queryset(request).filter(status="winner")


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    fields = ["telegram_chat_id"]
    extra = 0


# ========== LOT ADMIN ==========

@admin.register(Lot)
class LotAdmin(ImportExportModelAdmin):
    inlines = [LotImageInline]

    list_display = [
    "auction_badge",
    "lot_number",
    "title",
    "start_price",
    "current_price",
    "price_with_commission",
    "status",
    "is_sold",
    "category",
    "lot_type",
    "winner",
    "total_bids",
    "preview_image",
]
    ordering = ("auction", "lot_number", "id")
    list_filter = ["auction", "status", "is_sold", "category", "lot_type"]
    search_fields = ["title", "description", "auction__title"]
    list_display_links = ["title"]
    list_select_related = ("auction",)
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ("created_at", "preview_image")
    actions = [
        update_price_and_deposit_by_nb_rate,
        # при желании можно вернуть:
        # close_selected_auctions, send_telegram_notification
    ]

    def auction_badge(self, obj):
        return format_html('<span style="font-weight:600;">{}</span>', obj.auction.title)
    auction_badge.short_description = "Аукцион"

    def total_bids(self, obj):
        return obj.bids.count()
    total_bids.short_description = "Всего ставок"

    def preview_image(self, obj):
        first = obj.images.first()
        if first:
            return format_html('<img src="{}" width="75" height="75" style="border-radius:5px;" />', first.image.url)
        return "Нет изображения"
    preview_image.short_description = "Превью"
    
    from decimal import Decimal

def price_with_commission(self, obj):
    price = obj.current_price or obj.start_price or Decimal("0")

    commission = Decimal(
        str(obj.auction.commission_percent or 0)
    )

    total = price + (price * commission / Decimal("100"))

    return f"{total:,.0f} ₸"

price_with_commission.short_description = "С комиссией"
    
    


# ========== LOT PAYMENT ADMIN ==========

@admin.register(LotPayment)
class LotPaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "lot", "user", "invoice_id", "amount", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("invoice_id", "user__username", "lot__title")
    ordering = ("-created_at",)


# ========== AUCTION ADMIN ==========

@admin.register(Auction)
class AuctionAdmin(ImportExportModelAdmin):
    # Если есть форма — раскомментируй и поправь имя:
    # form = forms.AuctionAdminForm

    actions = [close_selected_auctions, send_telegram_notification]

    list_display = [
        "title", "preview_image", "start_time", "end_time", "is_active",
        "owner", "total_lots", "status_display",
        "increment_percent", "min_bid_increment", "commission_percent",
        "step_rule",
    ]
    list_filter = ["is_active", "owner"]
    search_fields = ["title", "description"]
    ordering = ("-start_time",)
    list_editable = ["is_active", "increment_percent", "min_bid_increment", "commission_percent"]

    fieldsets = (
        (None, {"fields": ("title", "description", "image", "owner")}),
        ("Сроки", {"fields": ("start_time", "end_time", "is_active")}),
        ("Финансы", {"fields": ("increment_percent", "min_bid_increment", "commission_percent")}),
    )

    def total_lots(self, obj):
        return obj.lots.count()
    total_lots.short_description = "Кол-во лотов"

    def status_display(self, obj):
        return format_html(
            '<span style="color:{};">● {}</span>',
            "green" if obj.is_active else "red",
            "Активен" if obj.is_active else "Завершён",
        )
    status_display.short_description = "Статус"

    def preview_image(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="80" style="border-radius:5px;">', obj.image.url)
        return "Нет изображения"
    preview_image.short_description = "Превью"

    def step_rule(self, obj):
        return format_html("Шаг = max(⌈Цена × {}%⌉, {} KZT)", obj.increment_percent, obj.min_bid_increment)
    step_rule.short_description = "Правило шага"


# ========== BID ADMIN ==========

@admin.action(description='🟢 Сделать тип LIVE (онлайн)')
def make_bid_type_live(modeladmin, request, queryset):
    updated = queryset.update(bid_type='live')
    modeladmin.message_user(request, f'Обновлено: {updated} ставок переведены в LIVE.')

@admin.action(description='🟡 Сделать тип Заочная (absentee)')
def make_bid_type_absentee(modeladmin, request, queryset):
    updated = queryset.update(bid_type='absentee')
    modeladmin.message_user(request, f'Обновлено: {updated} ставок переведены в ABSENTEE.')

class AuctionFilter(admin.SimpleListFilter):
    title = 'Аукцион'
    parameter_name = 'auction'

    def lookups(self, request, model_admin):
        return [
            (auction.id, auction.title)
            for auction in Auction.objects.all()
        ]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(
                lot__auction_id=self.value()
            )

        return queryset
    
@admin.register(Bid)
class BidAdmin(ImportExportModelAdmin):
    resource_class = BidResource
    list_display = [
    "lot_link",
    "user",
    "bid_amount",
    "amount_with_commission",
    "bid_time",
    "status",
    "bid_type",
]
    list_display_links = ["lot_link"]
    list_filter  = ["status", "bid_type", "bid_time"]
    search_fields = ["user__username", "user__email", "lot__title"]
    ordering = ("-bid_time",)
    list_editable = ["status", "bid_type"]
    fields = ("lot", "user", "bid_amount", "bid_time", "status", "bid_type")
    actions = [make_bid_type_live, make_bid_type_absentee]

    def lot_link(self, obj):
        url = reverse("admin:auctions_lot_change", args=[obj.lot_id])
        return format_html('<a href="{}">{}</a>', url, obj.lot.title)
    lot_link.short_description = "Лот"

    def amount_with_commission(self, obj):
        try:
            return f"{obj.amount_with_commission:,.0f} ₸"
        except Exception:
            return "—"
    amount_with_commission.short_description = "С комиссией"
    amount_with_commission.admin_order_field = "bid_amount"

    list_display = ["lot_link", "user", "bid_amount", "bid_time", "status", "bid_type"]
    list_display_links = ["lot_link"]
    list_filter  = ["status", "bid_type", "bid_time"]
    search_fields = ["user__username", "user__email", "lot__title"]
    ordering = ("-bid_time",)

    # Разрешаем менять статус/тип прямо из списка
    list_editable = ["status", "bid_type"]

    # Поля формы (БЕЗ дублей!)
    fields = ("lot", "user", "bid_amount", "bid_time", "status", "bid_type")

    actions = [make_bid_type_live, make_bid_type_absentee]

    def lot_link(self, obj):
        url = reverse("admin:auctions_lot_change", args=[obj.lot_id])
        return format_html('<a href="{}">{}</a>', url, obj.lot.title)
    lot_link.short_description = "Лот"
    
    def amount_with_commission(self, obj):
        commission = Decimal(
        str(obj.lot.auction.commission_percent or 0))
        total = obj.bid_amount + (
        obj.bid_amount * commission / Decimal("100"))
        return f"{total:,.0f} ₸"
    amount_with_commission.short_description = "С комиссией"


# ========== DEPOSIT ADMIN ==========

@admin.register(Deposit)
class DepositAdmin(ImportExportModelAdmin):
    list_display = ["user", "email", "amount", "status", "paid_at"]
    list_filter = ["status", "paid_at"]
    search_fields = ["user__username", "user__email"]
    ordering = ("-paid_at",)
    list_editable = ["status", "amount"]

    def email(self, obj):
        return obj.user.email if obj.user else "—"

    @admin.action(description='✅ Установить статус "Оплачен"')
    def mark_deposits_completed(self, request, queryset):
        queryset.update(status='completed')
        self.message_user(request, "Выбранные депозиты помечены как оплаченные.")

    @admin.action(description='🔄 Вернуть депозиты')
    def refund_deposits(self, request, queryset):
        queryset.update(status='refunded')
        self.message_user(request, "Выбранные депозиты возвращены.")

    actions = ["mark_deposits_completed", "refund_deposits"]


# ========== CUSTOM USER ADMIN ==========
class CustomUserAdmin(UserAdmin, ImportExportModelAdmin):
    inlines = (UserProfileInline, UserWinningBidInline, UserBidInline)

    list_display = (
        "username",
        "email",
        "phone_number",
        "date_joined",
        "is_active",
        "is_staff",
        "bids_cnt",
        "wins_cnt",
        "get_telegram_chat_id",
    )

    list_filter = ("is_active", "is_staff", "date_joined")
    ordering = ("-date_joined",)
    search_fields = ("username", "email", "phone_number")
    list_editable = ["phone_number"]


    # Если нужно показать phone_number на форме редактирования пользователя:
    # fieldsets = UserAdmin.fieldsets + (("Дополнительно", {"fields": ("phone_number",)}),)

    def _bids_rel(self, obj):
        return getattr(obj, "bids", None) or getattr(obj, "bid_set", None)

    def bids_cnt(self, obj):
        rel = self._bids_rel(obj)
        return rel.count() if rel is not None else 0
    bids_cnt.short_description = "Ставок"

    def wins_cnt(self, obj):
        rel = self._bids_rel(obj)
        return rel.filter(status="winner").count() if rel is not None else 0
    wins_cnt.short_description = "Побед"

    def get_telegram_chat_id(self, obj):
        return getattr(getattr(obj, "userprofile", None), "telegram_chat_id", "—")
    get_telegram_chat_id.short_description = "Telegram ID"


# Снимаем возможную прошлую регистрацию, затем регистрируем ОДИН раз
try:
    admin.site.unregister(CustomUser)
except NotRegistered:
    pass
admin.site.register(CustomUser, CustomUserAdmin)


# ========== LOT IMAGE ADMIN (отдельная таблица) ==========

@admin.register(LotImage)
class LotImageAdmin(ImportExportModelAdmin):
    list_display = ["lot", "preview"]
    readonly_fields = ("preview",)

    def preview(self, obj):
        if getattr(obj, "image", None):
            return format_html('<img src="{}" width="100" height="100" style="border-radius:5px;"/>', obj.image.url)
        return "Нет изображения"


from django.utils.timezone import now
from django.template.loader import render_to_string
from auctions.utils import send_transactional_email


@admin.action(description="📧 Отправить выбранную рассылку")
def send_email_campaign(modeladmin, request, queryset):
    users = CustomUser.objects.filter(
        is_active=True,
        email__isnull=False
    ).exclude(email="")

    for campaign in queryset:
        sent_count = 0

        for user in users:
            html_content = render_to_string(
                "emails/campaign_email.html",
                {
                    "campaign": campaign,
                    "user": user,
                }
            )

            text_content = campaign.body

            result = send_transactional_email(
                to_email=user.email,
                subject=campaign.subject,
                html_content=html_content,
                text_content=text_content,
            )

            if result:
                sent_count += 1

        campaign.status = "sent"
        campaign.sent_at = now()
        campaign.save(update_fields=["status", "sent_at"])

        modeladmin.message_user(
            request,
            f"Рассылка «{campaign.title}» отправлена. Получателей: {sent_count}"
        )


@admin.register(EmailCampaign)
class EmailCampaignAdmin(admin.ModelAdmin):
    list_display = ("title", "subject", "status", "sent_at", "created_at")
    list_filter = ("status", "created_at", "sent_at")
    search_fields = ("title", "subject", "body")
    readonly_fields = ("sent_at", "created_at")
    actions = [send_email_campaign]

    fieldsets = (
        ("Основное", {
            "fields": ("title", "subject", "body", "image")
        }),
        ("Кнопка", {
            "fields": ("button_text", "button_url")
        }),
        ("Статус", {
            "fields": ("status", "sent_at", "created_at")
        }),
    )
    
    
from django.contrib import admin
from .models import ArtworkSubmission, SubmissionImage


class SubmissionImageInline(admin.TabularInline):
    model = SubmissionImage
    extra = 0

    fields = (
        "image_type",
        "preview",
        "image",
    )

    readonly_fields = ("preview",)

    def preview(self, obj):
        if obj.image:
            return format_html(
                '<img src="{}" style="height:120px;border-radius:6px;" />',
                obj.image.url
            )
        return "-"

    preview.short_description = "Предпросмотр"
    
    
@admin.register(ArtworkSubmission)
class ArtworkSubmissionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "phone",
        "email",
        "author",
        "title",
        "created_at",
    )

    list_filter = ("created_at",)

    search_fields = (
        "name",
        "phone",
        "email",
        "author",
        "title",
    )

    readonly_fields = ("created_at",)

    date_hierarchy = "created_at"

    inlines = [SubmissionImageInline]
    
@admin.register(SubmissionImage)
class SubmissionImageAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "submission",
        "image_type",
    )

    list_filter = ("image_type",)

    search_fields = (
        "submission__name",
        "submission__author",
        "submission__title",
    )
    
