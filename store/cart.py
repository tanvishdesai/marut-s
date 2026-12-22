from .models import Product

MAX_PER_ITEM = 20


class Cart:
    """Session cart holding {product id: quantity}. Prices always come from the database."""

    def __init__(self, request):
        self.session = request.session
        self.data = self.session.get("cart", {})

    def _save(self):
        self.session["cart"] = self.data

    def set(self, product, quantity):
        quantity = min(quantity, product.stock, MAX_PER_ITEM)
        if quantity > 0:
            self.data[str(product.pk)] = quantity
        else:
            self.data.pop(str(product.pk), None)
        self._save()
        return max(quantity, 0)

    def add(self, product, quantity=1):
        return self.set(product, self.data.get(str(product.pk), 0) + quantity)

    def remove(self, product_id):
        self.data.pop(str(product_id), None)
        self._save()

    def clear(self):
        self.data = {}
        self._save()

    def lines(self):
        products = Product.objects.active().select_related("category").filter(pk__in=self.data)
        return [
            {
                "product": p,
                "quantity": self.data[str(p.pk)],
                "subtotal": p.price * self.data[str(p.pk)],
                "short": self.data[str(p.pk)] > p.stock,
            }
            for p in products
        ]

    def quantities(self):
        return {line["product"].pk: line["quantity"] for line in self.lines()}

    def __len__(self):
        return sum(self.data.values())
