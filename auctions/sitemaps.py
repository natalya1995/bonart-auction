# auctions/sitemaps.py
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from .models import Lot, Auction

class LotSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.8

    def items(self):
        return Lot.objects.all()

    def lastmod(self, obj):
        return obj.created_at  # или obj.created_at, если нет updated_at

    def location(self, obj):
        return reverse('lot_detail', args=[obj.slug])


class AuctionSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.8

    def items(self):
        return Auction.objects.all()



    def location(self, obj):
        return reverse('lots_by_auction', args=[obj.id])


class StaticViewSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.5

    def items(self):
        return ['home', 'auction_list', 'lot_list', 'catalog']

    def location(self, item):
        return reverse(item)
