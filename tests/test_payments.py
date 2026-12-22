import hashlib
import hmac
import json
from decimal import Decimal
from unittest import mock

import requests
from django.test import override_settings
from django.urls import reverse

from orders import gateways, services
from orders.models import Order, Payment, Refund

from .base import ShopTestCase

KEYS = {
    "RAZORPAY_KEY_ID": "rzp_test_x",
    "RAZORPAY_KEY_SECRET": "checkout-secret",
    "RAZORPAY_WEBHOOK_SECRET": "webhook-secret",
}


def sign(secret, message):
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


@override_settings(**KEYS)
class RazorpayTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.order = self.place()
        self.payment = Payment.objects.create(
            order=self.order, provider="razorpay", provider_order_id="order_A", amount=self.order.total
        )
        self.client.force_login(self.user)

    def status(self):
        self.order.refresh_from_db()
        return self.order.status

    def webhook(self, signature=None, **changes):
        entity = {"id": "pay_A", "order_id": "order_A", "amount": 23600, "currency": "INR", **changes}
        body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": entity}}})
        return self.client.post(
            reverse("orders:razorpay_webhook"),
            body,
            content_type="application/json",
            headers={"X-Razorpay-Signature": signature or sign("webhook-secret", body)},
        )

    def test_visiting_pages_never_marks_an_order_paid(self):
        """The old shop treated opening the success page as a payment."""
        with mock.patch("orders.gateways.requests.post"):
            self.client.get(reverse("orders:pay", args=[self.order.number]))
        self.client.get(self.order.get_absolute_url())
        self.assertEqual(self.status(), Order.Status.PENDING)

    def test_checkout_return_needs_a_valid_signature(self):
        url = reverse("orders:razorpay_return", args=[self.order.number])
        data = {"razorpay_order_id": "order_A", "razorpay_payment_id": "pay_A"}
        for bad in ("", "wrong", "é"):
            self.client.post(url, {**data, "razorpay_signature": bad})
            self.assertEqual(self.status(), Order.Status.PENDING)
        good = sign("checkout-secret", "order_A|pay_A")
        self.client.post(url, {**data, "razorpay_signature": good})
        self.assertEqual(self.status(), Order.Status.PAID)

    def test_a_signature_for_one_order_cannot_pay_another(self):
        second = self.place()
        url = reverse("orders:razorpay_return", args=[second.number])
        good = sign("checkout-secret", "order_A|pay_A")
        data = {
            "razorpay_order_id": "order_A",
            "razorpay_payment_id": "pay_A",
            "razorpay_signature": good,
        }
        self.assertEqual(self.client.post(url, data).status_code, 404)
        second.refresh_from_db()
        self.assertEqual(second.status, Order.Status.PENDING)

    def test_webhook_pays_once_even_if_repeated(self):
        self.assertEqual(self.webhook().content, b"ok")
        self.assertEqual(self.webhook().content, b"ok")
        self.assertEqual(self.status(), Order.Status.PAID)
        self.assertEqual(self.order.events.filter(status="paid").count(), 1)
        self.assertFalse(Refund.objects.exists())

    def test_webhook_refuses_bad_calls(self):
        self.assertEqual(self.webhook(signature="nope").status_code, 400)
        self.assertEqual(self.webhook(currency="USD").status_code, 400)
        with self.assertLogs("orders", "ERROR"):
            self.assertEqual(self.webhook(amount=100).content, b"not applied")
        self.assertEqual(self.status(), Order.Status.PENDING)

    @override_settings(RAZORPAY_WEBHOOK_SECRET="")
    def test_webhook_is_closed_without_a_secret(self):
        self.assertEqual(self.webhook(signature=sign("", "x")).status_code, 400)

    def test_paying_after_cancellation_owes_a_refund(self):
        services.cancel_order(self.order, self.user)
        with self.assertLogs("orders", "WARNING"):
            self.webhook()
        self.assertEqual(self.status(), Order.Status.CANCELLED)
        self.assertEqual(Refund.objects.get().amount, self.order.total)

    def test_starting_a_payment_sends_paise_and_is_reused(self):
        order = self.place({self.lamp.pk: 1})
        with mock.patch("orders.gateways.requests.post") as post:
            post.return_value.json.return_value = {"id": "order_B"}
            first, second = gateways.start_payment(order), gateways.start_payment(order)
        self.assertEqual(first, second)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["json"]["amount"], 100000)
        self.assertEqual(first.amount, Decimal("1000.00"))

    def test_gateway_down_shows_a_message(self):
        order = self.place({self.lamp.pk: 1})
        with mock.patch("orders.gateways.requests.post", side_effect=requests.Timeout):
            page = self.client.get(reverse("orders:pay", args=[order.number]), follow=True)
        self.assertContains(page, "not responding")


@override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
class DemoGatewayTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.order = self.place()
        self.client.force_login(self.user)
        self.page = reverse("orders:pay", args=[self.order.number])
        self.button = reverse("orders:demo_pay", args=[self.order.number])

    @override_settings(DEBUG=True)
    def test_works_in_development(self):
        self.assertContains(self.client.get(self.page), "no money will be taken")
        self.client.post(self.button)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)

    @override_settings(DEBUG=False)
    def test_is_off_on_a_live_site(self):
        self.assertContains(self.client.get(self.page, follow=True), "not set up yet")
        self.assertEqual(self.client.post(self.button).status_code, 404)
