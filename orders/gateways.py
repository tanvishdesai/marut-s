"""Payment gateways. Razorpay for real payments, a demo one for development only."""

import hashlib
import hmac
import secrets

import requests
from django.conf import settings

from .models import Payment


class GatewayError(Exception):
    pass


def razorpay_ready():
    return bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)


def demo_ready():
    """The demo gateway takes no money, so it must never run on a live site."""
    return settings.DEBUG and not razorpay_ready()


def start_payment(order):
    """Return an open payment for the order, creating one with the gateway if needed."""
    provider = "razorpay" if razorpay_ready() else "demo"
    if provider == "demo" and not demo_ready():
        raise GatewayError("Payments are not set up yet. Please try again later.")
    existing = order.payments.filter(provider=provider, status=Payment.Status.CREATED).first()
    if existing:
        return existing
    if provider == "razorpay":
        reference = _create_razorpay_order(order)
    else:
        reference = f"demo_{secrets.token_hex(8)}"
    return Payment.objects.create(
        order=order, provider=provider, provider_order_id=reference, amount=order.total
    )


def _create_razorpay_order(order):
    try:
        response = requests.post(
            "https://api.razorpay.com/v1/orders",
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            json={
                "amount": int(order.total * 100),  # paise
                "currency": "INR",
                "receipt": order.number,
            },
            timeout=10,
        )
        response.raise_for_status()
        return response.json()["id"]
    except (requests.RequestException, KeyError, ValueError) as error:
        raise GatewayError("The payment service is not responding. Please try again.") from error


def _matches(secret, message, signature):
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def valid_checkout_signature(order_id, payment_id, signature):
    message = f"{order_id}|{payment_id}".encode()
    return _matches(settings.RAZORPAY_KEY_SECRET, message, signature)


def valid_webhook_signature(body, signature):
    return _matches(settings.RAZORPAY_WEBHOOK_SECRET, body, signature)
