# auctions/signals.py
print("📦 Загружается auctions.signals...")
from decimal import Decimal
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.models import User
import requests
from bonart_auction import settings
from .models import Auction, Bid, Lot, UserProfile, Deposit
from django.db import transaction
import logging
from django.utils.timezone import now as timezone_now
from .utils import send_telegram_message  
from django.core.exceptions import ObjectDoesNotExist
from django.dispatch import Signal



logger = logging.getLogger(__name__)

bid_outbid = Signal()

@receiver(bid_outbid)
def notify_user_outbid(sender, previous_bid, new_bid, **kwargs):
    print(f"📢 Сигнал bid_outbid: ставка пользователя {previous_bid.user.username} перебита!")
    logger.debug(f"📢 Сигнал bid_outbid: {previous_bid.user.username} перебит.")

    user = previous_bid.user
    chat_id = getattr(user.userprofile, 'telegram_chat_id', None)

    if chat_id:
        try:
            message = (
                f"⚠️ Ваша ставка на лот '{previous_bid.lot.title}' была перебита "
                f"новой ставкой в {new_bid.bid_amount} KZT.\n"
                f"👉 Сделайте новую ставку, если хотите победить!"
            )
            send_telegram_message(chat_id, message)
            logger.info(f"📨 Уведомление отправлено перебитому: {user.username}")
        except Exception as e:
            logger.error(f"❌ Ошибка при отправке уведомления перебитому: {e}")
            
def log_auction_created(auction):
    """Логируем создание аукциона."""
    print(f"🆕 Создан новый аукцион: {auction.title}")

def log_bid_placed(bid):
    """Логируем размещение ставки."""
    print(f"💸 Ставка: {bid.bid_amount} KZT на лот '{bid.lot.title}' пользователем {bid.user.username}")

@transaction.atomic
def determine_winner(auction):
    print(f"🔹 Определяем победителя для аукциона: {auction.title}")
    logger.info(f"🏁 Определение победителей для аукциона: {auction.title} (ID: {auction.id})")

    # Получаем все лоты, которые еще не проданы
    unsold_lots = auction.lots.filter(is_sold=False)

    for lot in unsold_lots:
        # Получаем самую высокую активную ставку
        highest_bid = Bid.objects.filter(lot=lot, status='active').order_by('-bid_amount').first()

        if highest_bid:
            print(f"🏆 Победитель найден: {highest_bid.user.username}, ставка: {highest_bid.bid_amount} KZT")
            lot.winner = highest_bid.user
            lot.current_price = highest_bid.bid_amount
            lot.is_sold = False
            lot.save()
            notify_winner(lot) 

            # ✅ Обновляем статус победной ставки
            highest_bid.status = 'winner'
            highest_bid.save()
            print(f"✅ Статус ставки {highest_bid.id} изменён на 'winner'")

            # ✅ Обновляем статус депозита победителя (если есть)
            deposit = Deposit.objects.filter(user=highest_bid.user, status='pending').first()
            if deposit:
                deposit.status = 'captured'  # Депозит использован
                deposit.save()
                print(f"✅ Депозит {deposit.amount} KZT использован для покупки лота.")

            # ❌ Обрабатываем проигравших
            losing_bids = Bid.objects.filter(lot=lot, status='active').exclude(id=highest_bid.id)

            # ✅ Массовое обновление ставок проигравших
            losing_bids.update(status='lost')
            print(f"❌ {losing_bids.count()} ставок помечены как 'lost'")

            # ✅ Возвращаем депозит проигравшим
            losing_users = losing_bids.values_list('user', flat=True).distinct()
            
    # ✅ Закрываем аукцион
    auction.is_active = False
    auction.is_closed = True
    auction.save()
    print(f"✅ Аукцион {auction.title} закрыт.")

def notify_winner(lot):
    """Уведомляет победителя."""
    if lot.winner and lot.winner.userprofile.telegram_chat_id:
        message = (
            f" Поздравляем, {lot.winner.username}!\n"
            f"Вы выиграли лот '{lot.title}' за {lot.current_price} KZT.\n"
            "Оформите покупку в вашем профиле."
        )
        send_telegram_message(chat_id=lot.winner.userprofile.telegram_chat_id, message=message)
        logger.info(f"📨 Уведомление отправлено победителю: {lot.winner.username}")
    else:
        logger.warning(f"⚠️ У {lot.winner.username} нет Telegram ID. Уведомление не отправлено.")

@transaction.atomic
def close_auction(auction):
    """Закрытие аукциона и возврат депозитов проигравшим."""
    if auction.is_closed:
        logger.info(f"⚠️ Аукцион {auction.title} уже закрыт.")
        return

    logger.info(f"🚪 Закрываем аукцион {auction.title}")

    for lot in auction.lots.filter(is_sold=False):
        losing_bids = Bid.objects.filter(lot=lot, status='active')

        for bid in losing_bids:
            bid.status = 'lost'
            bid.save()

    

    auction.is_active = False
    auction.is_closed = True
    auction.save()
    logger.info(f"✅ Аукцион {auction.title} успешно закрыт.")

def notify_bid_placed(bid):
    try:
        chat_id = bid.lot.auction.owner.userprofile.telegram_chat_id
        if chat_id:
            message = (
                f"📢 Новая ставка на ваш аукцион '{bid.lot.auction.title}': {bid.bid_amount} KZT\n"
                f"Лот: {bid.lot.title} | Пользователь: {bid.user.username}"
            )
            send_telegram_message(chat_id, message)
    except Exception as e:
        print(f"❌ Ошибка при уведомлении владельца: {e}")
