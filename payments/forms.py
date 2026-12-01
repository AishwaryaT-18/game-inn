from decimal import Decimal

from django import forms

from .models import PaymentTransaction


class UPISubmissionForm(forms.Form):
    transaction_id = forms.CharField(
        label="UPI transaction reference / UTR",
        max_length=120,
        strip=True,
        help_text="Enter the reference shown by your UPI app. Staff will verify it manually.",
    )

    def clean_transaction_id(self):
        transaction_id = self.cleaned_data["transaction_id"].upper()
        if PaymentTransaction.objects.filter(
            payment_method="upi",
            transaction_id__iexact=transaction_id,
        ).exists():
            raise forms.ValidationError(
                "This UPI reference has already been submitted."
            )
        return transaction_id


class ManualRefundForm(forms.Form):
    refund_amount = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_digits=10,
        decimal_places=2,
    )
    refund_reference = forms.CharField(max_length=120, strip=True)
    reason = forms.CharField(max_length=200, strip=True)
