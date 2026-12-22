from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import Address
from orders import services
from orders.models import Order, Payment
from store.models import Category, Product

PASSWORD = "a-long-test-pass-1"


class ShopData:
    def make_shop(self):
        self.user = User.objects.create_user("asha", "asha@example.com", PASSWORD)
        self.other = User.objects.create_user("rohan", "rohan@example.com", PASSWORD)
        self.staff = User.objects.create_user("staff", "staff@example.com", PASSWORD, is_staff=True)
        self.admin = User.objects.create_superuser("admin", "admin@example.com", PASSWORD)
        self.address = self.make_address(self.user)
        self.category = Category.objects.create(name="Kitchen", slug="kitchen")
        self.mug = self.make_product("Mug", "118.00", 10)
        self.lamp = self.make_product("Lamp", "1000.00", 3)

    def make_address(self, user, state="Gujarat"):
        return Address.objects.create(
            user=user, full_name="Asha P", phone="9876543210", line1="1 Test Road",
            city="Ahmedabad", state=state, pincode="380001",
        )  # fmt: skip

    def make_product(self, name, price, stock, **extra):
        extra.setdefault("category", self.category)
        return Product.objects.create(name=name, price=Decimal(price), stock=stock, description=name, **extra)

    def place(self, quantities=None, address=None):
        address = address or self.address
        return services.place_order(address.user, address, quantities or {self.mug.pk: 2})

    def pay(self, order, ref="pay_1"):
        payment = Payment.objects.create(
            order=order, provider="razorpay", provider_order_id=f"order_{ref}", amount=order.total
        )
        return services.confirm_payment(payment.provider_order_id, ref)

    def deliver(self, order):
        for status in (Order.Status.PACKED, Order.Status.SHIPPED, Order.Status.DELIVERED):
            order = services.advance_order(order, status, self.staff)
        return order

    def stock(self, product):
        return Product.objects.get(pk=product.pk).stock


class ShopTestCase(ShopData, TestCase):
    def setUp(self):
        self.make_shop()
