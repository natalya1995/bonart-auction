from celery import shared_task
from django.utils import timezone
from auctions.models import Auction
from auctions.signals import determine_winner
import logging

logger = logging.getLogger(__name__)

@shared_task
def close_expired_auctions():
    now = timezone.now()
    expired_auctions = Auction.objects.filter(is_active=True, end_time__lte=now)

    for auction in expired_auctions:
        logger.info(f"[Celery] ⏰ Закрытие аукциона: {auction.title}")
        determine_winner(auction)
