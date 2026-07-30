# auctions/resources.py
from import_export import resources
from .models import CustomUser

class CustomUserResource(resources.ModelResource):
    class Meta:
        model = CustomUser
        fields = (
            'id',
            'username',
            'email',
            'phone_number',
            'is_active',
            'is_staff',
        )
        export_order = fields
from import_export import resources, fields
from .models import Bid


class BidResource(resources.ModelResource):

    auction = fields.Field(column_name='Аукцион')
    lot_title = fields.Field(column_name='Лот')
    username = fields.Field(column_name='Логин')
    email = fields.Field(column_name='Email')
    phone = fields.Field(column_name='Телефон')

    class Meta:
        model = Bid

        fields = (
            'id',
            'auction',
            'lot_title',
            'username',
            'email',
            'phone',
            'bid_amount',
            'bid_time',
            'status',
            'bid_type',
        )

        export_order = (
            'id',
            'auction',
            'lot_title',
            'username',
            'email',
            'phone',
            'bid_amount',
            'bid_time',
            'status',
            'bid_type',
        )

    def dehydrate_auction(self, obj):
        return obj.lot.auction.title

    def dehydrate_lot_title(self, obj):
        return obj.lot.title

    def dehydrate_username(self, obj):
        return obj.user.username

    def dehydrate_email(self, obj):
        return obj.user.email

    def dehydrate_phone(self, obj):
        return getattr(obj.user, 'phone_number', '')