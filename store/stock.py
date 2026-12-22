"""The only place that changes stock."""

from django.db import transaction

from .models import Product, StockMovement


class OutOfStock(Exception):
    """Raised when a change would take stock below zero."""


@transaction.atomic
def change_stock(product_id, change, reason, *, order=None, user=None, note=""):
    product = Product.objects.select_for_update().get(pk=product_id)
    balance = product.stock + change
    if balance < 0:
        raise OutOfStock(f"Only {product.stock} of {product.name} left.")
    product.stock = balance
    product.save(update_fields=["stock", "updated_at"])
    return StockMovement.objects.create(
        product=product,
        change=change,
        balance=balance,
        reason=reason,
        order=order,
        user=user,
        note=note,
    )
