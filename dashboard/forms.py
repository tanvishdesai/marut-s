from django import forms

from store.models import Product, StockMovement


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name", "sku", "category", "description", "price", "gst_rate", "hsn_code",
            "low_stock_threshold", "image", "is_active",
        ]  # fmt: skip
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}


class StockForm(forms.Form):
    REASONS = [
        (StockMovement.Reason.PURCHASE, "Stock received"),
        (StockMovement.Reason.CORRECTION, "Count correction"),
    ]
    change = forms.IntegerField(
        min_value=-100000, max_value=100000, help_text="Use a minus sign to take stock off."
    )
    reason = forms.ChoiceField(choices=REASONS)
    note = forms.CharField(max_length=200, required=False)

    def clean(self):
        data = super().clean()
        change = data.get("change")
        if change == 0:
            self.add_error("change", "Enter a number other than 0.")
        elif change and change < 0 and data.get("reason") == StockMovement.Reason.PURCHASE:
            self.add_error("change", "Received stock can't be negative.")
        return data
