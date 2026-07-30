from django.contrib.syndication.views import Feed
from django.utils.html import strip_tags, escape
from django.template.defaultfilters import truncatewords
from django.conf import settings
from .models import Lot

class TurboAuctionFeed(Feed):
    """RSS-канал для Яндекс Турбо-страниц"""
    title = "BonArt Auction - Турбо-страницы"
    link = f"{settings.SITE_URL}/rss/"
    description = "Лоты на аукционах BonArt"

    def items(self):
        return Lot.objects.filter(is_sold=False).order_by("-created_at")[:20]

    def item_title(self, item):
        return item.title

    def item_link(self, item):
        return f"{settings.SITE_URL}/lot/{item.slug}/"

    def item_description(self, item):
        """Короткое описание без HTML"""
        return truncatewords(strip_tags(item.description), 50)

    def item_extra_kwargs(self, item):
        """Добавляем поддержку Яндекс Турбо"""
        turbo_content = self.format_turbo_content(item)
        return {
            "turbo": "true",
            "turbo:content": turbo_content
        }

    def format_turbo_content(self, item):
        """Форматируем контент для Турбо-страниц"""

        description = self.format_description(item.description)
        if not description.strip():
            description = "<p>Описание недоступно.</p>"

        # Гарантируем корректную вставку Turbo-контента
        content = f"""<![CDATA[
        <header>
            <h1>{escape(item.title)}</h1>
        </header>
        {description}
        <p><a href="{self.item_link(item)}">Перейти к аукциону</a></p>
        ]]>"""
        
        return content  

    def format_description(self, description):
        """Разбиваем текст на абзацы"""
        paragraphs = strip_tags(description).split("\n")
        return "".join(f"<p>{escape(p.strip())}</p>" for p in paragraphs if p.strip())
