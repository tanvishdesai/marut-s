"""Business rules for orders. Views, the API and the dashboard all go through these functions."""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from store.cart import MAX_PER_ITEM
from store.models import Product, StockMovement
from store.stock import OutOfStock, change_stock

from . import emails
from .models import (
    InvoiceCounter,
    Order,
    OrderEvent,
    OrderItem,
    Payment,
    Refund,
    ReturnRequest,
)

logger = logging.getLogger("orders")
RETURN_DAYS = 7
MAX_UNPAID_ORDERS = 3  # stops one account from holding all the stock


class OrderError(Exception):
    """A rule was broken. The message is safe to show to the user."""


@transaction.atomic
def place_order(user, address, quantities):
    """Create an unpaid order and reserve its stock. All of it succeeds or none of it does."""
    if not quantities:
        raise OrderError("Your cart is empty.")
    if user.orders.filter(status=Order.Status.PENDING).count() >= MAX_UNPAID_ORDERS:
        raise OrderError("You have unpaid orders. Pay for or cancel one first.")
    # Lock in id order: two orders sharing products then queue up instead of deadlocking.
    products = list(Product.objects.select_for_update().active().filter(pk__in=quantities).order_by("pk"))
    if len(products) != len(quantities):
        raise OrderError("Something in your cart is no longer sold. Please review it.")
    if any(not 0 < q <= MAX_PER_ITEM for q in quantities.values()):
        raise OrderError(f"You can order 1 to {MAX_PER_ITEM} of each product.")

    order = Order.objects.create(
        user=user,
        ship_name=address.full_name,
        ship_phone=address.phone,
        ship_address=address.as_text(),
        ship_state=address.state,
        total=sum(p.price * quantities[p.pk] for p in products),
    )
    for product in products:
        quantity = quantities[product.pk]
        try:
            change_stock(product.pk, -quantity, StockMovement.Reason.SALE, order=order, user=user)
        except OutOfStock as error:
            raise OrderError(str(error)) from error
        OrderItem.objects.create(
            order=order,
            product=product,
            name=product.name,
            sku=product.sku or "",
            hsn_code=product.hsn_code,
            unit_price=product.price,
            gst_rate=product.gst_rate,
            quantity=quantity,
        )
    OrderEvent.objects.create(order=order, status=order.status, user=user)
    return order


def _lock(order):
    return Order.objects.select_for_update().get(pk=order.pk)


def _set_status(order, status, user=None, note=""):
    if not order.can_become(status):
        label = Order.Status(status).label.lower()
        raise OrderError(f"An order that is {order.get_status_display().lower()} can't become {label}.")
    order.status = status
    order.save()
    OrderEvent.objects.create(order=order, status=status, user=user, note=note)


def financial_year(day):
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def _next_invoice_number():
    year = financial_year(timezone.localdate())
    InvoiceCounter.objects.get_or_create(year=year)
    counter = InvoiceCounter.objects.select_for_update().get(year=year)
    counter.last += 1
    counter.save()
    return f"INV/{year}/{counter.last:05d}"


@transaction.atomic
def confirm_payment(provider_order_id, provider_payment_id, amount=None):
    """Record a verified payment. Safe to call twice: the gateway may repeat itself."""
    found = Payment.objects.filter(provider_order_id=provider_order_id).first()
    if not found:
        raise OrderError("Unknown payment.")
    order = _lock(found.order)
    payment = Payment.objects.get(pk=found.pk)  # read again now that the order is locked
    if payment.status == Payment.Status.PAID:
        return order
    if amount is not None and amount != payment.amount:
        logger.error("Payment %s: expected %s, got %s", provider_order_id, payment.amount, amount)
        raise OrderError("The amount paid does not match the order.")

    payment.status = Payment.Status.PAID
    payment.provider_payment_id = provider_payment_id
    payment.paid_at = timezone.now()
    payment.save()

    if order.status == Order.Status.PENDING:
        order.paid_at = payment.paid_at
        order.invoice_number = _next_invoice_number()
        _set_status(order, Order.Status.PAID, note=f"{payment.provider} {provider_payment_id}")
        transaction.on_commit(lambda: emails.order_confirmed(order))
    else:
        # Paid after the order was cancelled, or paid twice: the money has to go back.
        reason = "Paid after cancellation" if order.status == Order.Status.CANCELLED else "Duplicate payment"
        Refund.objects.create(order=order, amount=payment.amount, reason=reason)
        logger.warning("Refund due on %s: %s", order.number, reason)
    return order


@transaction.atomic
def cancel_order(order, user=None, note="", *, by_customer=False):
    order = _lock(order)
    if by_customer and not order.customer_can_cancel:
        raise OrderError("This order is already being prepared, so it can't be cancelled here.")
    was_paid = order.paid_at is not None
    _set_status(order, Order.Status.CANCELLED, user, note)
    for item in order.items.order_by("product_id"):
        change_stock(item.product_id, item.quantity, StockMovement.Reason.RELEASE, order=order, user=user)
    if was_paid:
        Refund.objects.create(order=order, amount=order.total, reason="Order cancelled")
    transaction.on_commit(lambda: emails.order_cancelled(order))
    return order


@transaction.atomic
def advance_order(order, status, user):
    """Staff moves: packed, shipped, delivered."""
    if status not in {Order.Status.PACKED, Order.Status.SHIPPED, Order.Status.DELIVERED}:
        raise OrderError("That status can't be set by hand.")
    order = _lock(order)
    if status == Order.Status.DELIVERED:
        order.delivered_at = timezone.now()
    _set_status(order, status, user)
    if status == Order.Status.SHIPPED:
        transaction.on_commit(lambda: emails.order_shipped(order))
    return order


def release_expired_orders():
    """Cancel unpaid orders past the hold time so their stock goes back on sale."""
    cutoff = timezone.now() - timedelta(minutes=settings.ORDER_HOLD_MINUTES)
    count = 0
    for order in Order.objects.filter(status=Order.Status.PENDING, created_at__lt=cutoff):
        try:
            cancel_order(order, note="Not paid in time")
            count += 1
        except OrderError:  # it was paid or cancelled a moment ago
            continue
    return count


@transaction.atomic
def request_return(item, quantity, reason):
    order = _lock(item.order)
    if order.status != Order.Status.DELIVERED:
        raise OrderError("Only delivered orders can be returned.")
    if timezone.now() > order.delivered_at + timedelta(days=RETURN_DAYS):
        raise OrderError(f"The {RETURN_DAYS}-day return period is over.")
    if not 0 < quantity <= item.returnable:
        raise OrderError(f"You can return up to {item.returnable} of this item.")
    return ReturnRequest.objects.create(item=item, quantity=quantity, reason=reason)


@transaction.atomic
def update_return(request, status, user, *, restock=True):
    request = ReturnRequest.objects.select_for_update().get(pk=request.pk)
    if status not in ReturnRequest.NEXT[request.status]:
        raise OrderError("That change isn't allowed for this return.")
    request.status = status
    request.save()
    if status == ReturnRequest.Status.RECEIVED:
        item = request.item
        if restock:
            change_stock(
                item.product_id,
                request.quantity,
                StockMovement.Reason.RETURN,
                order=item.order,
                user=user,
            )
        Refund.objects.create(
            order=item.order,
            amount=item.unit_price * request.quantity,
            reason=f"Return: {request.quantity} x {item.name}"[:200],
        )
    return request


@transaction.atomic
def complete_refund(refund, reference):
    refund = Refund.objects.select_for_update().get(pk=refund.pk)
    if refund.status == Refund.Status.DONE:
        raise OrderError("This refund is already recorded.")
    if not reference.strip():
        raise OrderError("Enter the refund reference.")
    refund.status = Refund.Status.DONE
    refund.reference = reference.strip()[:80]
    refund.done_at = timezone.now()
    refund.save()
    return refund
