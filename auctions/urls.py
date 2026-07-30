from django.urls import path, reverse_lazy
from . import views
from django.contrib.auth import views as auth_views
from django.contrib.sitemaps.views import sitemap
from .sitemaps import AuctionSitemap, LotSitemap, StaticViewSitemap
from .feeds import TurboAuctionFeed


sitemaps = {
    'lots': LotSitemap(),
    'auctions': AuctionSitemap(),
    'static': StaticViewSitemap(),
}

urlpatterns = [
    path('', views.home, name='home'),
    path('calendar/<int:auction_id>/', views.generate_ical, name='generate_ical'),
    path('auction-rules/', views.auction_rules, name='auction_rules'),
    path('register/', views.register, name='register'),
    path('login/', views.CustomLoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path(
    'password-reset/',
    views.password_reset_brevo,
    name='password_reset'
),
    path(
    'password-reset/done/',
    views.password_reset_done,
    name='password_reset_done'
),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='auctions/password_reset_confirm.html',
            success_url=reverse_lazy('password_reset_complete')
        ),
        name='password_reset_confirm'
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='auctions/password_reset_complete.html'
        ),
        name='password_reset_complete'
    ),
    path('auctions/', views.auctions_list, name='auction_list'),
    path('auctions/<int:auction_id>/', views.lots_by_auction, name='lots_by_auction'),
    path('lot/<slug:lot_slug>/', views.lot_detail, name='lot_detail'),
    path('lot/<slug:lot_slug>/place_bid/', views.place_bid, name='place_bid'),
    path("pay-deposit/", views.pay_deposit, name="pay_deposit"),
    path("epay-callback/", views.epay_callback, name="epay_callback"),
    path('lot/<int:lot_id>/payment/', views.lot_payment, name='lot_payment'),
    path('my-bids/', views.my_bids, name='my_bids'),
    path('profile/', views.profile, name='profile'),
    path('profile/password/',auth_views.PasswordChangeView.as_view(template_name='auctions/password_change.html',success_url='/profile/password/done/'),name='password_change'),
    path('profile/password/done/',auth_views.PasswordChangeDoneView.as_view(template_name='auctions/password_change_done.html'),name='password_change_done'),
    path('payment_fail/', views.payment_fail),
    path('my-bids/history/', views.my_bids_history, name='my_bids_history'),
    path('profile/connect_telegram/', views.connect_telegram, name='connect_telegram'),
    path('payment-success/', views.payment_success, name='payment_success'),
    path('privacy-policy/', views.privacy_policy, name='privacy_policy'),
    path('offer-contract/', views.offer_contract, name='offer_contract'),
    path('lots/', views.lot_list, name='lot_list'),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
    path("rss/", views.turbo_rss_feed, name="turbo_rss"),
    path("send-telegram-notification/", views.send_telegram_notification, name="send_telegram_notification"),
    # path('analytics/', views.admin_analytics, name='admin_analytics'),
    path("catalog/", views.catalog, name="catalog"), 
    path("applepay-deposit/", views.applepay_deposit, name="applepay_deposit"),
    path("googlepay-deposit/", views.googlepay_deposit, name="googlepay_deposit"),
    path("get_access_token/", views.get_access_token, name="get_access_token"),
    path("lot/<int:lot_id>/auto-pay/", views.auto_pay_from_deposit, name="auto_pay_from_deposit"),
    path("bulk-pay/", views.bulk_auto_pay_from_deposit, name="bulk_auto_pay_from_deposit"),
    path('bookmark/toggle/<int:lot_id>/', views.toggle_bookmark, name='toggle_bookmark'),
    path('auction/<int:auction_id>/live/close/<slug:lot_slug>/',views.close_lot, name='close_lot'),
    path('auction/<int:auction_id>/live/',      views.live_auction, name='live_auction'),
    path('auction/<int:auction_id>/live_data/', views.live_data,    name='live_data'),
    path('bookmarks/', views.bookmark_list, name='bookmark_list'),
    path('search/', views.lot_search, name='lot_search'),
    path('activate/<uidb64>/<token>/', views.activate, name='activate'),
    path("submit/", views.submit_artwork, name="submit_artwork"),
    path("submit/success/", views.submit_success, name="submit_success"),
]
