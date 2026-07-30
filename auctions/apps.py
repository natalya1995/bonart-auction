from django.apps import AppConfig


class AuctionsConfig(AppConfig):
    name = 'auctions'
    verbose_name = "Аукционы"

    def ready(self):
        import auctions.signals
