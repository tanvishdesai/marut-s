from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from orders.models import Order

from .base import PASSWORD, ShopTestCase


class ApiTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # rate limits
        self.api = APIClient()

    def log_in(self, user):
        response = self.api.post("/api/v1/token/", {"username": user.username, "password": PASSWORD})
        self.api.credentials(HTTP_AUTHORIZATION=f"Token {response.json()['token']}")

    def order(self, **changes):
        data = {"address": self.address.pk, "items": [{"product": self.mug.pk, "quantity": 2}], **changes}
        return self.api.post("/api/v1/orders/", data, format="json")

    def test_catalogue_is_public_and_hides_stock_levels(self):
        data = self.api.get("/api/v1/products/", {"q": "mug"}).json()
        self.assertEqual(data["count"], 1)
        self.assertTrue(data["results"][0]["in_stock"])
        self.assertNotIn("stock", data["results"][0])
        self.assertEqual(self.api.get("/api/v1/products/", {"category": "x"}).json()["count"], 0)

    def test_private_parts_need_a_token(self):
        for path in ("orders", "addresses", "reports/sales"):
            self.assertEqual(self.api.get(f"/api/v1/{path}/").status_code, 401)

    def test_order_and_cancel(self):
        self.log_in(self.user)
        response = self.order()
        self.assertEqual((response.status_code, response.json()["total"]), (201, "236.00"))
        number = response.json()["number"]
        cancelled = self.api.post(f"/api/v1/orders/{number}/cancel/")
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(self.api.post(f"/api/v1/orders/{number}/cancel/").status_code, 400)
        self.assertEqual(self.stock(self.mug), 10)

    def test_bad_orders(self):
        self.log_in(self.user)
        item = {"product": self.mug.pk, "quantity": 1}
        self.assertEqual(self.order(items=[]).status_code, 400)
        self.assertEqual(self.order(items=[item, item]).status_code, 400)
        self.assertEqual(self.order(items=[{**item, "quantity": 21}]).status_code, 400)
        self.assertEqual(self.order(items=[{"product": self.lamp.pk, "quantity": 4}]).status_code, 400)
        self.assertEqual(self.order(address=99999).status_code, 404)
        self.assertFalse(Order.objects.exists())

    def test_customers_are_kept_apart(self):
        order = self.place()
        self.log_in(self.other)
        self.assertEqual(self.api.get("/api/v1/orders/").json()["count"], 0)
        self.assertEqual(self.api.post(f"/api/v1/orders/{order.number}/cancel/").status_code, 404)
        self.assertEqual(self.order().status_code, 404)  # someone else's address
        self.assertEqual(self.api.get("/api/v1/reports/sales/").status_code, 403)

    def test_addresses_and_report(self):
        self.log_in(self.staff)
        data = {
            "full_name": "S", "phone": "9876543210", "line1": "1", "city": "Surat",
            "state": "Gujarat", "pincode": "395001",
        }  # fmt: skip
        self.assertEqual(self.api.post("/api/v1/addresses/", data).status_code, 201)
        self.assertEqual(self.api.get("/api/v1/addresses/").json()["count"], 1)
        self.pay(self.place())
        self.assertEqual(self.api.get("/api/v1/reports/sales/").json()["revenue"], "236.00")

    def test_docs_and_rate_limit(self):
        self.assertEqual(self.client.get(reverse("api:docs")).status_code, 200)
        self.assertEqual(self.client.get(reverse("api:schema")).status_code, 200)
        codes = [
            self.api.post("/api/v1/token/", {"username": "x", "password": "y"}).status_code for _ in range(11)
        ]
        self.assertEqual((codes[0], codes[-1]), (400, 429))
