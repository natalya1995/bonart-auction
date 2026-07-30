# from firebase_admin import messaging

# def log_auction_created(auction):
#     # Это пример уведомления в Firebase Cloud Messaging
#     message = messaging.Message(
#         notification=messaging.Notification(
#             title="Новый аукцион создан",
#             body=f"Аукцион '{auction.title}' создан владельцем {auction.owner.username}",
#         ),
#         topic="auction_updates",
#     )
#     messaging.send(message)

# def log_bid_placed(bid):
#     message = messaging.Message(
#         notification=messaging.Notification(
#             title="Новая ставка",
#             body=f"Пользователь {bid.user.username} сделал ставку {bid.bid_amount} на лот {bid.lot.title}",
#         ),
#         topic="auction_updates",
#     )
#     messaging.send(message)
