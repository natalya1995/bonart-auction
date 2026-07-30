import asyncio
import contextlib
from datetime import timedelta
from django.shortcuts import render
from telegram import Bot
from django.contrib.auth.models import AbstractUser
from decimal import ROUND_HALF_UP, Decimal
from django.db import models
from django.conf import settings
from django.utils.timezone import now, localtime
from django.utils.text import slugify
from django.core.validators import RegexValidator
from django.db import models
from django.conf import settings
from django.utils.timezone import now
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction


class CustomUser(AbstractUser):

    email = models.EmailField(unique=True, verbose_name="Email")
    phone_number = models.CharField(
        max_length=20,
        unique=True,
        verbose_name="Номер телефона",
        validators=[
            RegexValidator(
                regex=r"^\+7\d{10}$",
                message="Введите корректный номер в формате +7XXXXXXXXXX",
            )
        ],
    )
    username = models.CharField(
        max_length=150,
        unique=True,
        verbose_name="Имя пользователя",
        validators=[
            RegexValidator(
                regex=r"^[a-zA-Z0-9@.+\-_]+$",
                message="Имя пользователя может содержать только буквы, цифры и знаки @/./+/-/_",
            )
        ],
    )

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email" 
    REQUIRED_FIELDS = ["username", "phone_number"]

    def __str__(self):
        return f"{self.username} ({self.email})"


class Auction(models.Model):
    title       = models.CharField(max_length=255)
    description = models.TextField()
    start_time  = models.DateTimeField()
    end_time    = models.DateTimeField()
    is_active   = models.BooleanField(default=True)

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="auction_list",
    )

    # Нижняя граница шага (например, чтобы шаг не был слишком маленьким
    # при небольших суммах). Единицы — валюта аукциона (KZT).
    min_bid_increment = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("1000.00"),  # можно поставить любое значение по умолчанию
        help_text="Минимально допустимый шаг ставки в валюте (порог).",
    )

    # Процентный шаг — основной способ расчёта шага.
    increment_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),  # 10%
        help_text="Шаг ставки в процентах от текущей цены.",
    )

    image = models.ImageField(
        upload_to="auction_images/",
        blank=True,
        null=True,
        verbose_name="Изображение аукциона",
    )

    # Комиссия покупателя
    commission_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        help_text="Комиссия аукциона в % (для расчёта итога).",
    )

    class Meta:
        ordering = ("-start_time",)

    def __str__(self) -> str:
        return self.title

    # --- Статус аукциона ---
    def is_closed(self) -> bool:
        """
        Закрыт ли аукцион по времени или флагу активности.
        """
        current_time = localtime(now())
        return (current_time >= self.end_time) or (not self.is_active)

    # --- Расчётные хелперы для ставок/комиссии ---
    def calc_increment(self, base: Decimal) -> Decimal:
        """
        Возвращает шаг ставки как max( base * increment_percent, min_bid_increment ).
        Результат округляем до целой валютной единицы «по математике».
        """
        if base is None:
            base = Decimal("0")

        pct_val = (self.increment_percent or Decimal("0")) / Decimal("100")
        step_pct = (base * pct_val).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        floor = (self.min_bid_increment or Decimal("0")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

        step = max(step_pct, floor)
        # На всякий случай — чтобы шаг не оказался нулём
        return step if step > 0 else Decimal("1")

    def next_bid(self, current_price: Decimal | None, start_price: Decimal) -> Decimal:
        """
        Следующая допустимая ставка:
          - если current_price ещё нет (None) → первая ставка = start_price
          - иначе → current_price + calc_increment(current_price)
        Всегда округляем до целой валютной единицы.
        """
        if current_price is None:
            return Decimal(start_price).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        inc = self.calc_increment(Decimal(current_price))
        return (Decimal(current_price) + inc).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    def price_with_commission_from(self, amount: Decimal) -> Decimal:
        """
        Итого к оплате от произвольной суммы с учётом комиссии.
        """
        if amount is None:
            amount = Decimal("0")
        pct = (self.commission_percent or Decimal("0")) / Decimal("100")
        total = Decimal(amount) * (Decimal("1") + pct)
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # На будущее: удобно вызывать прямо на аукционе
    def price_with_commission_for_lot(self, lot) -> Decimal:
        """
        Итог по лоту с учётом комиссии (использует current_price, если есть, иначе start_price).
        """
        base = lot.current_price or lot.start_price
        return self.price_with_commission_from(Decimal(base))

    # --- Валидация полей ---
    def clean(self):
        """
        Немного здравого смысла: проценты неотрицательные,
        а increment_percent в пределах 0..100.
        """
        super().clean()
        if self.increment_percent is not None and self.increment_percent < 0:
            from django.core.exceptions import ValidationError
            raise ValidationError({"increment_percent": "Процент шага не может быть отрицательным."})

        if self.increment_percent is not None and self.increment_percent > 100:
            from django.core.exceptions import ValidationError
            raise ValidationError({"increment_percent": "Процент шага не может превышать 100%."})

        if self.commission_percent is not None and self.commission_percent < 0:
            from django.core.exceptions import ValidationError
            raise ValidationError({"commission_percent": "Комиссия не может быть отрицательной."})

        if self.min_bid_increment is not None and self.min_bid_increment < 0:
            from django.core.exceptions import ValidationError
            raise ValidationError({"min_bid_increment": "Минимальный шаг не может быть отрицательным."})

LOT_DURATION = 40

class Lot(models.Model):
    """
    Лот аукциона.
    До старта: текущая цена = proxy(заочные) = runner + шаг (но не выше max лидера и не ниже старта).
    При старте live: фиксируем proxy в current_price.
    При закрытии:
      - если есть live-ставки → победитель по максимальной live, остальные → outbid;
      - если live нет → побеждает лучшая заочная по proxy-цене (её конвертируем в live/winner).
    """

    TOP_CHOICES = [
        ("regular", "Обычный"),
        ("top", "ТОП"),
    ]

    STATUS_CHOICES = [
        ("pending", "Ожидает"),
        ("live", "В процессе"),
        ("won", "Выигран, не оплачен"),
        ("sold", "Продан"),
        ("unsold", "Не продан"),
    ]

    auction        = models.ForeignKey("auctions.Auction", on_delete=models.CASCADE, related_name="lots")
    title          = models.CharField(max_length=255)
    description    = models.TextField()
    start_price    = models.DecimalField(max_digits=10, decimal_places=2)
    current_price  = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    is_sold        = models.BooleanField(default=False)
    winner         = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="won_lots",
    )
    created_at     = models.DateTimeField(auto_now_add=True)
    category       = models.CharField(
        max_length=100,
        choices=[("painting", "Картина"), ("sculpture", "Скульптура"), ("book", "Книга")],
        default="painting",
    )
    deposit_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    status         = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    live_ends_at   = models.DateTimeField(null=True, blank=True)
    slug           = models.SlugField(unique=True, blank=True)

    lot_type   = models.CharField(max_length=10, choices=TOP_CHOICES, default="regular")
    lot_number = models.PositiveIntegerField(verbose_name="Номер лота", null=True, blank=True, db_index=True)

    # ----------------- Вспомогательные методы -----------------

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        # Автослаг и (при желании) авто-расчёт депозита (например 10% от старта)
        if not self.slug:
            self.slug = slugify(self.title)

        if (not self.deposit_amount or self.deposit_amount == Decimal("0.00")) and self.start_price > 0:
            self.deposit_amount = (self.start_price * Decimal("0.10")).quantize(Decimal("0.01"))

        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return f"/lot/{self.slug}/"

    # Цена с комиссией
    @property
    def price_with_commission(self) -> Decimal:
        base = self.current_price or self.start_price
        pct  = self.auction.commission_percent / Decimal("100")
        total = base * (Decimal("1") + pct)
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # Прокси-цена из заочных: runner + шаг (но не выше max лидера и не ниже старта)
    def _proxy_price_from_absentees(self) -> Decimal:
        inc   = self.auction.min_bid_increment or Decimal("0")
        start = self.start_price

        # ВАЖНО: учитываем и 'active', и 'outbid', чтобы runner не пропадал
        bids = list(
            self.bids.filter(
                bid_type=Bid.BID_TYPE_ABSENTEE,
                status__in=["active", "outbid"],
            ).order_by("-max_amount", "bid_time")
        )

        if not bids:
            price = start
        else:
            top = bids[0]
            runner_max = bids[1].max_amount if len(bids) >= 2 else (start - inc)
            price = max(start, min(top.max_amount, runner_max + inc))

        return Decimal(price).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    # ----------------- Жизненный цикл live -----------------

    def start_live(self):
        """
        Переводит лот в live и мгновенно фиксирует текущую цену по заочным (proxy).
        Если уже live и current_price пуст, досчитываем proxy.
        """
        if self.status == "live":
            if self.current_price is None:
                self.current_price = self._proxy_price_from_absentees()
                self.save(update_fields=["current_price"])
            return

        self.status       = "live"
        self.live_ends_at = now() + timedelta(seconds=LOT_DURATION)
        self.current_price = self._proxy_price_from_absentees()
        self.save(update_fields=["status", "live_ends_at", "current_price"])

    def close_live(self, notify: bool = True):
        """
        Закрывает live:
          1) Если есть live-ставки — побеждает максимальная (по сумме, затем по времени).
          2) Если live-ставок нет — побеждает лучшая заочная по PROXY-цене.
          Её конвертируем в live/winner с финальным bid_amount=proxy.
          После — чистим статусы, снимаем таймер, сохраняем.
        """
        # 1) Победа по live
        top_live = (
            self.bids.filter(bid_type=Bid.BID_TYPE_LIVE, status="active")
            .order_by("-bid_amount", "-bid_time")
            .first()
        )

        if top_live:
            self.winner        = top_live.user
            self.current_price = top_live.bid_amount
            self.status        = "won"
            top_live.status    = "winner"
            top_live.save(update_fields=["status"])

            # Все absentee теперь нерелевантны
            self.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE).exclude(status="outbid").update(status="outbid")
            # На всякий случай: у прочих снять winner
            self.bids.exclude(pk=top_live.pk).filter(status="winner").update(status="outbid")

        else:
            # 2) Live нет — победа лучшей заочной по ПРОКСИ (а не по стартовой!)
            abs_top = (
                self.bids.filter(
                    bid_type=Bid.BID_TYPE_ABSENTEE,
                    status__in=["active", "outbid"],  # runner мог быть outbid
                )
                .order_by("-max_amount", "bid_time")
                .first()
            )
            if abs_top:
                proxy_price = self.current_price or self._proxy_price_from_absentees()

                self.winner        = abs_top.user
                self.current_price = proxy_price
                self.status        = "won"

                # Конвертируем победную заочную в live/winner с финальным значением
                abs_top.bid_amount = proxy_price
                abs_top.bid_type   = Bid.BID_TYPE_LIVE
                abs_top.status     = "winner"
                abs_top.save(update_fields=["bid_amount", "bid_type", "status"])

                # Остальные заочные — outbid
                self.bids.filter(bid_type=Bid.BID_TYPE_ABSENTEE).exclude(pk=abs_top.pk).update(status="outbid")
            else:
                self.status = "unsold"

        # Общий финал
        self.live_ends_at = None
        self.save(update_fields=["winner", "current_price", "status", "live_ends_at"])

        # Все прочие активные live (кроме победителя) → outbid
        self.bids.filter(bid_type=Bid.BID_TYPE_LIVE, status="active").update(status="outbid")

        # Оповещение (не влияет на транзакцию)
        if notify and self.status == "won" and self.winner_id:
            try:
                from .utils import notify_winner_telegram
                notify_winner_telegram(user=self.winner, lot=self)
            except Exception:
                pass


def process_lot_closure(lot: Lot):
    if top := (
        lot.bids.filter(status="active", bid_type=Bid.BID_TYPE_LIVE)
        .order_by("-bid_amount")
        .first()
    ):
        lot.winner = top.user
        lot.is_sold = True
        lot.status = "sold"
        top.status = "winner"
        top.save(update_fields=["status"])
    else:
        lot.status = "unsold"
    lot.save(update_fields=["status", "winner", "is_sold"])


def start_next_lot(auction: Auction):
    if next_lot := (
        auction.lots.filter(status="pending")
        .order_by("lot_number", "id")
        .first()
    ):
        next_lot.start_live()


class LotImage(models.Model):
    image = models.ImageField(upload_to="lot_images/")
    lot = models.ForeignKey(Lot, on_delete=models.CASCADE, related_name="images")

    def __str__(self):
        return f"Image for {self.lot.title}"


class LotPayment(models.Model):
    lot = models.ForeignKey(Lot, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00")
    )
    invoice_id = models.CharField(max_length=255, unique=True)
    status = models.CharField(
        max_length=50,
        choices=[("pending", "В ожидании"), ("completed", "Завершено")],
        default="pending",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} - {self.lot} - {self.status}"


class Bid(models.Model):

    BID_TYPE_LIVE = "live"  
    BID_TYPE_ABSENTEE = "absentee"  
    BID_TYPE_CHOICES = [
        (BID_TYPE_LIVE, "Живая ставка"),
        (BID_TYPE_ABSENTEE, "Заочная ставка"),
    ]

    lot = models.ForeignKey(Lot, on_delete=models.CASCADE, related_name="bids")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    bid_amount = models.DecimalField(max_digits=10, decimal_places=2)
    bid_time = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=50,
        choices=[
            ("active", "Активная"),
            ("declined", "Отклонена"),
            ("winner", "Победившая"),
            ("outbid", "Перебитая"),
        ],
        default="active",
    )

    max_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Заполняется только для заочных ставок",
    )

    bid_type = models.CharField(
        max_length=20,
        choices=BID_TYPE_CHOICES,
        default=BID_TYPE_LIVE,
        verbose_name="Тип ставки",
    )

    @property
    def amount_with_commission(self) -> Decimal:
        pct = self.lot.auction.commission_percent / Decimal("100")
        total = self.bid_amount * (Decimal("1") + pct)
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def __str__(self):
        return f"{self.user.username} — {self.get_bid_type_display()}: {self.bid_amount} KZT"

    class Meta:
        ordering = ["-bid_time"]


class Deposit(models.Model):

    STATUS_CHOICES = [
        ("pending", "В ожидании"),
        ("completed", "Оплачен"),
        ("refunded", "Возвращен"),
        ("used", "Использован полностью"),
        ("manual", "Добавлено вручную"),
    ]

    user = models.OneToOneField(
        CustomUser, on_delete=models.CASCADE, related_name="deposit", null=True
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("100.00")
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    paid_at = models.DateTimeField(auto_now_add=True)
    transaction_id = models.CharField(max_length=255, blank=True, null=True)

    def __str__(self):
        return f"{self.user.username} - {self.amount} KZT ({self.status})"

    def is_paid(self):
        return self.status in ["completed", "manual"]
        return self.status == "completed"

    def has_paid_deposit_for_lot(self, lot):
        return Deposit.objects.filter(user=self, lot=lot, status="pending").exists()


class UserProfile(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="userprofile"
    )
    telegram_chat_id = models.CharField(
        max_length=50, blank=True, null=True, verbose_name="Telegram ID"
    )

    def send_telegram_notification(self, message):
        if self.telegram_chat_id:
            asyncio.run(send_async_telegram_message(self.telegram_chat_id, message))

    def __str__(self):
        return f"Профиль {self.user.username}"


async def send_async_telegram_message(chat_id, message):
    bot = Bot(token="7328241609:AAEykAshzlBpX0CGIkAGcVDLTHtAM_R0Bu8")
    try:
        await bot.send_message(chat_id=chat_id, text=message, parse_mode="HTML")
    except Exception as e:
        print(f"Ошибка Telegram: {e}")


class Bookmark(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookmarks"
    )
    lot = models.ForeignKey(
        "auctions.Lot", on_delete=models.CASCADE, related_name="bookmarked_by"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "lot")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.username} bookmarks {self.lot.title}"

class EmailCampaign(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Черновик'),
        ('sent', 'Отправлена'),
    ]

    title = models.CharField(max_length=255, verbose_name="Название рассылки")
    subject = models.CharField(max_length=255, verbose_name="Тема письма")
    body = models.TextField(verbose_name="Текст письма")
    image = models.ImageField(
        upload_to='email_campaigns/',
        blank=True,
        null=True,
        verbose_name="Изображение"
    )
    button_text = models.CharField(
        max_length=100,
        blank=True,
        default="Перейти на сайт",
        verbose_name="Текст кнопки"
    )
    button_url = models.URLField(
        blank=True,
        null=True,
        verbose_name="Ссылка кнопки"
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft',
        verbose_name="Статус"
    )
    sent_at = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="Дата отправки"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Создана"
    )

    class Meta:
        verbose_name = "Email-рассылка"
        verbose_name_plural = "Email-рассылки"

    def __str__(self):
        return self.title
    
from django.db import models


class ArtworkSubmission(models.Model):
    name = models.CharField("Имя", max_length=100)
    phone = models.CharField("Телефон", max_length=30)
    email = models.EmailField("Email")

    author = models.CharField("Автор", max_length=255, blank=True)
    title = models.CharField("Название произведения", max_length=255, blank=True)
    size = models.CharField("Размер", max_length=100, blank=True)

    created_at = models.DateTimeField("Дата создания", auto_now_add=True)

    class Meta:
        verbose_name = "Заявка на оценку"
        verbose_name_plural = "Заявки на оценку"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} — {self.author or 'Без автора'}"
    
    
class SubmissionImage(models.Model):
    IMAGE_TYPES = (
        ("painting", "Картина"),
        ("back", "Оборотная сторона"),
        ("signature", "Подпись"),
        ("extra", "Дополнительное фото"),
    )

    submission = models.ForeignKey(
        ArtworkSubmission,
        on_delete=models.CASCADE,
        related_name="images",
        verbose_name="Заявка",
    )

    image = models.ImageField(
        "Изображение",
        upload_to="submissions/%Y/%m/"
    )

    image_type = models.CharField(
        "Тип фотографии",
        max_length=20,
        choices=IMAGE_TYPES,
        default="painting",
    )

    class Meta:
        verbose_name = "Фотография заявки"
        verbose_name_plural = "Фотографии заявок"

    def __str__(self):
        return f"{self.get_image_type_display()} ({self.submission.name})"
    