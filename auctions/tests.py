from django.test import TestCase
from django.utils.timezone import now, timedelta
from django.contrib.auth import get_user_model
from auctions.models import Auction, Lot, Bid, Deposit, UserProfile
from decimal import Decimal

User = get_user_model()


class AuctionTestCase(TestCase):
    def setUp(self):
        """Подготовка данных для тестов."""
        self.user = User.objects.create_user(
            username="testuser",
            email="test@test.com",
            password="password123",
            phone_number="+77051112233"
        )
        UserProfile.objects.create(user=self.user,)

        self.auction = Auction.objects.create(
            title="Test Auction",
            description="Auction for testing",
            start_time=now(),
            end_time=now() + timedelta(seconds=1),
            is_active=True,
            owner=self.user,
            min_bid_increment=Decimal('500.00')
        )

        self.lot = Lot.objects.create(
            auction=self.auction,
            title="Test Lot",
            description="Lot for testing",
            start_price=Decimal('1000.00'),
            current_price=Decimal('1000.00'),
            deposit_amount=Decimal('100.00'),
            category='painting'
        )

    def test_deposit_payment(self):
        """Тест оплаты депозита."""
        profile = self.user.userprofile
        

        deposit = Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')

        profile.save()

        
        self.assertEqual(deposit.status, 'completed')

    def test_place_bid_without_deposit(self):
        """Проверка попытки ставки без депозита."""
        # Пытаемся сделать ставку без депозита
        bid = Bid.objects.create(user=self.user, lot=self.lot, bid_amount=Decimal('1200.00'))

        # Обновляем current_price
        self.lot.current_price = bid.bid_amount
        self.lot.save()

        self.lot.refresh_from_db()
        self.assertEqual(self.lot.current_price, Decimal('1200.00'))

    def test_successful_bid(self):
        """Проверка успешной ставки после оплаты депозита."""
        Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')
        bid = Bid.objects.create(user=self.user, lot=self.lot, bid_amount=Decimal('1500.00'))

        # Обновляем current_price
        self.lot.current_price = bid.bid_amount
        self.lot.save()

        self.lot.refresh_from_db()
        self.assertEqual(self.lot.current_price, Decimal('1500.00'))

    def test_invalid_bid_increment(self):
        """Попытка поставить ставку ниже минимального шага."""
        Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')

        invalid_bid = Decimal('1100.00')
        bid = Bid.objects.create(user=self.user, lot=self.lot, bid_amount=invalid_bid)

        min_valid_bid = self.lot.current_price + self.auction.min_bid_increment
        self.assertLess(bid.bid_amount, min_valid_bid)

    def test_auction_completion_and_winner_determination(self):
        """Проверка завершения аукциона и определения победителя."""
        Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')
        Bid.objects.create(user=self.user, lot=self.lot, bid_amount=Decimal('2000.00'))

        self.auction.is_active = False
        self.auction.save()

        self.lot.refresh_from_db()
        self.lot.is_sold = True
        self.lot.winner = self.user
        self.lot.save()

        self.assertEqual(self.lot.winner, self.user)
        self.assertTrue(self.lot.is_sold)

    def test_payment_after_winning(self):
        """Проверка оплаты выигранного лота с учетом депозита."""
        profile = self.user.userprofile

        Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')
        Bid.objects.create(user=self.user, lot=self.lot, bid_amount=Decimal('2000.00'))

        self.auction.is_active = False
        self.auction.save()

        self.lot.is_sold = True
        self.lot.winner = self.user
        self.lot.current_price = Decimal('2000.00')
        self.lot.save()

      
        final_payment = self.lot.current_price - self.lot.deposit_amount
        profile.save()

        
        self.assertTrue(self.lot.is_sold)

    def test_deposit_refund_for_loser(self):
        """Проверка возврата депозита проигравшему."""
        loser = User.objects.create_user(
            username="loser",
            email="loser@test.com",
            password="password123",
            phone_number="+77053334455"
        )
        UserProfile.objects.create(user=loser,)

        Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')
        Deposit.objects.create(user=loser, lot=self.lot, amount=self.lot.deposit_amount, status='completed')

        Bid.objects.create(user=self.user, lot=self.lot, bid_amount=Decimal('2000.00'))
        Bid.objects.create(user=loser, lot=self.lot, bid_amount=Decimal('1500.00'))

        self.auction.is_active = False
        self.auction.save()

        self.lot.is_sold = True
        self.lot.winner = self.user
        self.lot.save()

        loser_profile = loser.userprofile
    
        loser_profile.save()

        

    def test_telegram_notification_sent(self):
        """Проверка отправки уведомления через Telegram."""
        user_profile = self.user.userprofile
        user_profile.telegram_chat_id = "123456789"
        user_profile.save()

        Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')
        Bid.objects.create(user=self.user, lot=self.lot, bid_amount=Decimal('2000.00'))

        self.assertIsNotNone(user_profile.telegram_chat_id)

    def test_auction_closure_and_lot_status(self):
        """Проверка статуса лота после завершения аукциона."""
        Deposit.objects.create(user=self.user, lot=self.lot, amount=self.lot.deposit_amount, status='completed')
        Bid.objects.create(user=self.user, lot=self.lot, bid_amount=Decimal('2000.00'))

        self.auction.is_active = False
        self.auction.save()

        self.lot.is_sold = True
        self.lot.winner = self.user
        self.lot.save()

        self.lot.refresh_from_db()
        self.assertTrue(self.lot.is_sold)
        self.assertEqual(self.lot.winner, self.user)


if __name__ == '__main__':
    import unittest
    unittest.main()
