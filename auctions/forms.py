# auctions/forms.py

from django import forms
from decimal import Decimal 
from .models import Auction, Bid, CustomUser, Lot
from django.contrib.auth import get_user_model
from django import forms as dj_forms

class LotSearchForm(forms.Form):
    query = forms.CharField(max_length=100, required=False, label='Поиск')

class AuctionAdmiтForm(dj_forms.ModelForm):
    class Meta:
        model = Auction
        fields = "__all__"
        widgets = {
            # проценты: 0..100 с шагом 0.01
            "commission_percent": dj_forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01"}),
            "increment_percent":  dj_forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01"}),
            # «порог» шага: неотрицательное целое (или десятичное, если хотите)
            "min_bid_increment":  dj_forms.NumberInput(attrs={"min": "0", "step": "1"}),
        }

    def clean_increment_percent(self):
        val = self.cleaned_data.get("increment_percent")
        if val is None:
            return val
        if val < 0 or val > 100:
            raise dj_forms.ValidationError("Шаг в процентах должен быть в диапазоне 0–100.")
        return val

    def clean_commission_percent(self):
        val = self.cleaned_data.get("commission_percent")
        if val is None:
            return val
        if val < 0 or val > 100:
            raise dj_forms.ValidationError("Комиссия должна быть в диапазоне 0–100.")
        return val

    def clean_min_bid_increment(self):
        val = self.cleaned_data.get("min_bid_increment")
        if val is None:
            return val
        if val < 0:
            raise dj_forms.ValidationError("Минимальный шаг не может быть отрицательным.")
        return val


class LotForm(forms.ModelForm):
    class Meta:
        model = Lot
        fields = ['auction', 'title', 'description', 'start_price', 'category']
        widgets = {
            'auction': forms.Select(attrs={'class': 'form-control'}),
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control'}),
            'start_price': forms.NumberInput(attrs={'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-control'}),
        }


# auctions/forms.py


class PlaceBidForm(forms.Form):
    BID_TYPE_CHOICES = [
        ('absentee', 'Заочная ставка (до начала аукциона)'),
        ('live',     'Онлайн-ставка'),
    ]

    bid_type = forms.ChoiceField(
        choices=BID_TYPE_CHOICES,
        widget=forms.RadioSelect,
        label='Тип ставки'
    )

    bid_amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        label='Сумма ставки',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Введите сумму'})
    )

from django import forms
from .models import ArtworkSubmission


class ArtworkSubmissionForm(forms.ModelForm):
    class Meta:
        model = ArtworkSubmission
        fields = [
            "name",
            "phone",
            "email",
            "author",
            "title",
            "size",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Иван Иванов",
            }),
            "phone": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "+7 (777) 123-45-67",
            }),
            "email": forms.EmailInput(attrs={
                "class": "form-control",
                "placeholder": "example@mail.com",
            }),
            "author": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Например: Айвазовский",
            }),
            "title": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Название произведения",
            }),
            "size": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Например: 50 × 70 см",
            }),
        }