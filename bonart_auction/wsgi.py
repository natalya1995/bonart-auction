# bonart_auction/wsgi.py
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'bonart_auction.settings')
application = get_wsgi_application()
 