import json
import logging
import secrets
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from store.cart import Cart
from store.views import parse_quantity

from . import gateways, services
from .invoice import build_invoice
from .models import Order, OrderItem, Payment

logger = logging.getLogger("orders")


def own_order(request, number):
    """Customers see their own orders. Anyone else's looks like it doesn't exist."""
    return get_object_or_404(Order, number=number, user=request.user)


@login_required
def checkout(request):
    cart = Cart(request)
    lines = cart.lines()
    if not lines:
        return redirect("store:cart")
    addresses = request.user.addresses.all()
    if request.method == "POST":
        services.release_expired_orders()
        chosen = request.POST.get("address", "")
        address = addresses.filter(pk=chosen).first() if chosen.isdigit() else None
        if not address:
            messages.error(request, "Choose a delivery address.")
            return redirect("orders:checkout")
        try:
            order = services.place_order(request.user, address, cart.quantities())
        except services.OrderError as error:
            messages.error(request, str(error))
            return redirect("store:cart")
        cart.clear()
        return redirect("orders:pay", order.number)
    return render(
        request,
        "orders/checkout.html",
        {
            "lines": lines,
            "total": sum(line["subtotal"] for line in lines),
            "addresses": addresses,
        },
    )


@login_required
def pay(request, number):
    order = own_order(request, number)
    if order.status != Order.Status.PENDING:
        return redirect(order)
    try:
        payment = gateways.start_payment(order)
    except gateways.GatewayError as error:
        messages.error(request, str(error))
        return redirect(order)
    return render(
        request,
        "orders/pay.html",
        {
            "order": order,
            "payment": payment,
            "paise": int(payment.amount * 100),
            "key_id": settings.RAZORPAY_KEY_ID,
            "hold": settings.ORDER_HOLD_MINUTES,
        },
    )


@login_required
@require_POST
def demo_pay(request, number):
    if not gateways.demo_ready():
        raise Http404
    order = own_order(request, number)
    payment = get_object_or_404(order.payments, provider="demo", status=Payment.Status.CREATED)
    services.confirm_payment(payment.provider_order_id, f"demo_pay_{secrets.token_hex(6)}")
    messages.success(request, "Demo payment recorded. No money was taken.")
    return redirect(order)


@login_required
@require_POST
def razorpay_return(request, number):
    """The browser comes back here after paying. Nothing it says is trusted without a signature."""
    order = own_order(request, number)
    order_id = request.POST.get("razorpay_order_id", "")
    payment_id = request.POST.get("razorpay_payment_id", "")
    signature = request.POST.get("razorpay_signature", "")
    if not gateways.valid_checkout_signature(order_id, payment_id, signature):
        logger.warning("Bad payment signature for %s", order.number)
        messages.error(request, "We couldn't verify that payment. If money was taken, contact us.")
        return redirect(order)
    get_object_or_404(order.payments, provider_order_id=order_id)
    services.confirm_payment(order_id, payment_id)
    messages.success(request, "Payment received. Thank you!")
    return redirect(order)


@csrf_exempt  # called by Razorpay's servers; the signature is the check
@require_POST
def razorpay_webhook(request):
    if not gateways.valid_webhook_signature(request.body, request.headers.get("X-Razorpay-Signature", "")):
        return HttpResponseBadRequest("bad signature")
    try:
        event = json.loads(request.body)
        if event.get("event") != "payment.captured":
            return HttpResponse("ignored")
        entity = event["payload"]["payment"]["entity"]
        if entity["currency"] != "INR":
            return HttpResponseBadRequest("unexpected currency")
        services.confirm_payment(entity["order_id"], entity["id"], amount=Decimal(entity["amount"]) / 100)
    except services.OrderError as error:
        logger.error("Webhook not applied: %s", error)
        return HttpResponse("not applied")  # retrying would not help
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return HttpResponseBadRequest("bad payload")
    return HttpResponse("ok")


@login_required
def order_list(request):
    orders = request.user.orders.prefetch_related("items")
    page = Paginator(orders, 10).get_page(request.GET.get("page"))
    return render(request, "orders/list.html", {"page": page})


@login_required
def order_detail(request, number):
    order = own_order(request, number)
    return render(
        request,
        "orders/detail.html",
        {"order": order, "items": order.items.prefetch_related("returns")},
    )


@login_required
@require_POST
def cancel(request, number):
    order = own_order(request, number)
    try:
        services.cancel_order(order, request.user, "Cancelled by customer", by_customer=True)
        messages.success(request, "Order cancelled.")
    except services.OrderError as error:
        messages.error(request, str(error))
    return redirect(order)


@login_required
@require_POST
def request_return(request, number, item_id):
    order = own_order(request, number)
    item = get_object_or_404(OrderItem, pk=item_id, order=order)
    reason = request.POST.get("reason", "").strip()[:300]
    if not reason:
        messages.error(request, "Tell us why you are returning it.")
        return redirect(order)
    try:
        services.request_return(item, parse_quantity(request.POST.get("quantity")), reason)
        messages.success(request, "Return requested. We'll review it soon.")
    except services.OrderError as error:
        messages.error(request, str(error))
    return redirect(order)


@login_required
def invoice(request, number):
    order = get_object_or_404(Order, number=number) if request.user.is_staff else own_order(request, number)
    if not order.invoice_number:
        raise Http404("No invoice until the order is paid.")
    response = HttpResponse(build_invoice(order), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{order.number}.pdf"'
    return response
