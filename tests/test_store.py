from django.urls import reverse

from store.models import StockMovement
from store.stock import OutOfStock, change_stock

from .base import ShopTestCase


class CatalogueTests(ShopTestCase):
    def test_search_filter_and_sort(self):
        url = reverse("store:product_list")
        self.assertContains(self.client.get(url, {"q": "lam"}), "Lamp")
        self.assertNotContains(self.client.get(url, {"q": "lam"}), "Mug")
        self.assertContains(self.client.get(url, {"category": "kitchen"}), "Mug")
        self.assertContains(self.client.get(url, {"category": "none"}), "No products match")
        names = [p.name for p in self.client.get(url, {"sort": "-price"}).context["page"]]
        self.assertEqual(names, ["Lamp", "Mug"])

    def test_hidden_products_are_not_reachable(self):
        self.mug.is_active = False
        self.mug.save()
        self.assertEqual(self.client.get(self.mug.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(reverse("store:add_to_cart", args=[self.mug.pk])).status_code, 404)

    def test_pages_open(self):
        for name in ("about", "policies", "cart"):
            self.assertEqual(self.client.get(reverse(f"store:{name}")).status_code, 200)
        self.assertEqual(self.client.get(self.mug.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get(reverse("health")).json(), {"status": "ok"})


class CartTests(ShopTestCase):
    def add(self, product, quantity=1):
        return self.client.post(
            reverse("store:add_to_cart", args=[product.pk]), {"quantity": quantity}, follow=True
        )

    def test_badge_counts_items(self):
        self.assertEqual(self.add(self.mug, 2).context["cart_count"], 2)

    def test_cart_never_exceeds_stock(self):
        self.assertContains(self.add(self.lamp, 9), "up to 3")
        self.assertEqual(self.client.session["cart"], {str(self.lamp.pk): 3})

    def test_bad_quantities_are_ignored(self):
        self.add(self.mug, 2)
        url = reverse("store:update_cart", args=[self.mug.pk])
        self.client.post(url, {"quantity": "abc"})
        self.assertEqual(self.client.session["cart"], {str(self.mug.pk): 2})
        self.client.post(url, {"quantity": "-4"})
        self.assertEqual(self.client.session["cart"], {})

    def test_remove(self):
        self.add(self.mug)
        self.client.post(reverse("store:remove_from_cart", args=[self.mug.pk]))
        self.assertEqual(self.client.session["cart"], {})

    def test_get_does_not_change_the_cart(self):
        self.assertEqual(self.client.get(reverse("store:add_to_cart", args=[self.mug.pk])).status_code, 405)


class StockTests(ShopTestCase):
    def test_every_change_is_logged_with_its_balance(self):
        change_stock(self.mug.pk, 5, StockMovement.Reason.PURCHASE, user=self.staff)
        change_stock(self.mug.pk, -3, StockMovement.Reason.CORRECTION, user=self.staff)
        self.assertEqual(list(self.mug.movements.values_list("change", "balance")), [(-3, 12), (5, 15)])

    def test_stock_cannot_go_below_zero(self):
        with self.assertRaises(OutOfStock):
            change_stock(self.lamp.pk, -4, StockMovement.Reason.CORRECTION)
        self.assertEqual(self.stock(self.lamp), 3)
        self.assertFalse(self.lamp.movements.exists())
