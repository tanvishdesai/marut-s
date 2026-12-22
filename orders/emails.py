"""Order emails. A mail failure is logged and never undoes an order."""

import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string

from .invoice import build_invoice

logger = logging.getLogger("orders")


def _send(order, subject, template, attachment=None):
    if not order.user.email:
        return
    try:
        body = render_to_string(f"emails/{template}.txt", {"order": order, "STORE_NAME": settings.STORE_NAME})
        message = EmailMessage(f"{subject} ({order.number})", body, to=[order.user.email])
        if attachment:
            message.attach(*attachment)
        message.send()
    except Exception:
        logger.exception("Could not send %s email for %s", template, order.number)


def order_confirmed(order):
    try:
        pdf = (f"{order.number}.pdf", build_invoice(order), "application/pdf")
    except Exception:
        logger.exception("Could not build the invoice for %s", order.number)
        pdf = None
    _send(order, "Order confirmed", "order_confirmed", pdf)


def order_shipped(order):
    _send(order, "Your order is on its way", "order_shipped")


def order_cancelled(order):
    _send(order, "Order cancelled", "order_cancelled")
