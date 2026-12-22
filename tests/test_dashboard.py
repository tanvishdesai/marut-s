from decimal import Decimal

from django.urls import reverse

from dashboard.reports import summary
from orders import services
from orders.models import Refund
from store.models import Product

from .base import ShopTestCase


class AccessTests(ShopTestCase):
    def test_roles(self):
        order = self.place()
        pages = {
            reverse("dashboard:home"): (403, 200, 200),
            reverse("dashboard:orders"): (403, 200, 200),
            reverse("dashboard:orders_csv"): (403, 200, 200),
            reverse("dashboard:order", args=[order.number]): (403, 200, 200),
            reverse("dashboard:products"): (403, 200, 200),
            reverse("dashboard:stock", args=[self.mug.pk]): (403, 200, 200),
            reverse("dashboard:returns"): (403, 200, 200),
            reverse("dashboard:product_new"): (403, 403, 200),
            reverse("dashboard:product_edit", args=[self.mug.pk]): (403, 403, 200),
        }
        for url in pages:
            self.assertEqual(self.client.get(url).status_code, 302, url)
        for n, user in enumerate((self.user, self.staff, self.admin)):
            self.client.force_login(user)
            for url, expected in pages.items():
                self.assertEqual(self.client.get(url).status_code, expected[n], (user, url))

    def test_only_admin_records_refunds(self):
        services.cancel_order(self.pay(self.place()), self.user)
        url = reverse("dashboard:refund_done", args=[Refund.objects.get().pk])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(url, {"reference": "x"}).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(url, {"reference": "rfnd_9"})
        self.assertEqual(Refund.objects.get().reference, "rfnd_9")


class DashboardTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_moves_orders_and_shows_mistakes(self):
        order = self.pay(self.place())
        url = reverse("dashboard:order", args=[order.number])
        self.client.post(url, {"status": "packed"})
        order.refresh_from_db()
        self.assertEqual(order.status, "packed")
        self.assertContains(self.client.post(url, {"status": "delivered"}, follow=True), "can&#x27;t become")
        self.assertContains(self.client.post(url, {"status": "junk"}, follow=True), "by hand")

    def test_product_and_stock_forms(self):
        data = {
            "name": "Plate", "sku": "", "category": self.category.pk, "description": "x",
            "price": "50", "gst_rate": 5, "hsn_code": "", "low_stock_threshold": 2, "is_active": "on",
        }  # fmt: skip
        self.client.post(reverse("dashboard:product_new"), data)
        self.client.post(reverse("dashboard:product_new"), {**data, "name": "Bowl"})
        self.assertEqual(Product.objects.filter(sku=None, name__in=["Plate", "Bowl"]).count(), 2)
        self.assertContains(
            self.client.post(reverse("dashboard:product_new"), {**data, "price": "0"}), "errorlist"
        )
        plate = Product.objects.get(name="Plate")
        url = reverse("dashboard:stock", args=[plate.pk])
        self.client.post(url, {"change": 7, "reason": "purchase"})
        self.assertEqual(self.stock(plate), 7)
        for change, reason in ((-9, "correction"), (0, "correction"), (-1, "purchase")):
            self.assertContains(self.client.post(url, {"change": change, "reason": reason}), "errorlist")
        self.assertEqual(self.stock(plate), 7)

    def test_report_counts_only_kept_sales(self):
        self.pay(self.place(), "a")
        services.cancel_order(self.pay(self.place(), "b"), self.admin)
        self.place()
        report = summary()
        self.assertEqual((report["revenue"], report["orders"]), (Decimal("236.00"), 1))
        self.assertEqual(report["today"], Decimal("236.00"))
        self.assertEqual(report["top_products"][0]["units"], 2)
        self.assertEqual([p.name for p in report["low_stock"]], ["Lamp"])

    def test_csv_is_filtered_and_safe(self):
        self.address.full_name = "=HYPERLINK(1)"
        order = self.place()
        text = self.client.get(reverse("dashboard:orders_csv")).content.decode()
        self.assertIn(order.number, text)
        self.assertIn("'=HYPERLINK(1)", text)
        empty = self.client.get(reverse("dashboard:orders_csv"), {"status": "paid"}).content.decode()
        self.assertNotIn(order.number, empty)

    def test_return_flow(self):
        order = self.deliver(self.pay(self.place()))
        request = services.request_return(order.items.get(), 1, "Chipped")
        url = reverse("dashboard:return_update", args=[request.pk])
        self.client.post(url, {"status": "approved"})
        self.client.post(url, {"status": "received", "restock": "1"})
        self.assertEqual(self.stock(self.mug), 9)
        self.assertContains(self.client.get(reverse("dashboard:returns")), "Return: 1 x Mug")
