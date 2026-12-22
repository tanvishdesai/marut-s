"""Fill a development database with made-up products, customers and orders."""

import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.management.base import BaseCommand, CommandError
from django.test.utils import override_settings
from django.utils import timezone

from accounts.models import Address
from orders import services
from orders.models import Order, Payment
from store.models import Category, Product, StockMovement
from store.stock import change_stock

# name, SKU, price, GST rate, stock, description. The GST rates are only examples and the
# HSN codes are blank: a real shop must fill in the right ones.
CATALOGUE = {
    "Stationery": [
        ("A5 Ruled Notebook, 200 pages", "ST-101", 120, 18, 140, "Hardbound notebook with ruled pages and a ribbon marker."),
        ("Gel Pen, pack of 10", "ST-102", 150, 18, 90, "Smooth 0.5 mm gel pens in blue."),
        ("Desk Planner, undated", "ST-103", 349, 18, 34, "Weekly planner with tear-off pages. Start any week."),
        ("Sticky Notes, 5 colours", "ST-104", 99, 18, 4, "Five pads of 100 sheets each."),
    ],
    "Electronics": [
        ("Wireless Mouse", "EL-201", 699, 18, 45, "2.4 GHz mouse with a silent click and USB receiver."),
        ("USB-C Hub, 6-in-1", "EL-202", 1899, 18, 22, "HDMI, two USB-A ports, USB-C power, SD and microSD."),
        ("Laptop Stand, aluminium", "EL-203", 1299, 18, 3, "Folds flat and holds laptops up to 16 inches."),
        ("Webcam, 1080p", "EL-204", 2199, 18, 0, "Full HD webcam with a privacy shutter."),
    ],
    "Lighting": [
        ("LED Desk Lamp", "LI-301", 1149, 18, 28, "Three colour tones and a dimmer, powered by USB."),
        ("LED Bulb 9 W, pack of 4", "LI-302", 399, 18, 75, "Cool daylight bulbs with a B22 base."),
    ],
    "Kitchen": [
        ("Steel Bottle, 1 litre", "KI-401", 549, 18, 60, "Double-walled bottle that keeps water cold all day."),
        ("Ceramic Mug, set of 2", "KI-402", 449, 5, 38, "Two 320 ml mugs, safe for the microwave."),
    ],
    "Storage": [
        ("Document Organiser", "SR-501", 799, 18, 19, "Twelve pockets with labels, fits A4 papers."),
        ("Stackable Box, 20 litre", "SR-502", 599, 18, 5, "Clear box with a locking lid."),
    ],
}  # fmt: skip
CUSTOMERS = [
    ("customer", "Demo Customer", "Ahmedabad", "Gujarat", "380001"),
    ("demo_asha", "Asha Demo", "Vadodara", "Gujarat", "390001"),
    ("demo_rohan", "Rohan Demo", "Mumbai", "Maharashtra", "400001"),
    ("demo_meera", "Meera Demo", "Jaipur", "Rajasthan", "302001"),
]


class Command(BaseCommand):
    help = "Add demo data. Development only."

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True, help="Password for every demo account.")

    def handle(self, *args, password, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data is for development only (DEBUG must be True).")
        if Product.objects.filter(sku="ST-101").exists():
            raise CommandError("Demo data is already here.")
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            mail.outbox = []
            self.build(password)
        self.stdout.write(self.style.SUCCESS("Added demo data. Log in as admin, staff or customer."))

    def build(self, password):
        rng = random.Random(7)  # the same demo data every time
        admin = User.objects.create_superuser("admin", "admin@example.com", password)
        staff = User.objects.create_user("staff", "staff@example.com", password, is_staff=True)
        products = []
        for name, rows in CATALOGUE.items():
            category, _ = Category.objects.get_or_create(name=name, slug=name.lower())
            for title, sku, price, gst, stock, text in rows:
                product = Product.objects.create(
                    name=title, sku=sku, price=price, gst_rate=gst, category=category, description=text
                )
                products.append((product, stock))
                # Enough for the demo sales below; set to the listed level at the end.
                change_stock(product.pk, 200, StockMovement.Reason.PURCHASE, user=admin, note="Opening stock")

        people = []
        for username, name, city, state, pin in CUSTOMERS:
            user = User.objects.create_user(username, f"{username}@example.com", password, first_name=name)
            address = Address.objects.create(
                user=user, full_name=name, phone="9000000000", line1="12 Sample Street",
                city=city, state=state, pincode=pin,
            )  # fmt: skip
            people.append((user, address))

        S = Order.Status
        for days_ago in range(29, -1, -1):
            for _ in range(rng.choice([0, 1, 1, 2, 3])):
                user, address = rng.choice(people)
                chosen = rng.sample(products, rng.choice([1, 1, 2, 3]))
                order = services.place_order(user, address, {p.pk: rng.choice([1, 1, 2]) for p, _ in chosen})
                payment = Payment.objects.create(
                    order=order, provider="demo", provider_order_id=f"demo_{order.number}", amount=order.total
                )
                services.confirm_payment(payment.provider_order_id, f"demo_pay_{order.number}")
                steps = [S.PACKED, S.SHIPPED, S.DELIVERED]
                steps = steps if days_ago > 2 else steps[: rng.choice([0, 1, 2])]
                for step in steps:
                    services.advance_order(order, step, staff)
                when = timezone.now() - timedelta(days=days_ago)
                Order.objects.filter(pk=order.pk).update(
                    created_at=when, paid_at=when, delivered_at=when if S.DELIVERED in steps else None
                )
                order.events.update(created_at=when)
                StockMovement.objects.filter(order=order).update(created_at=when)
        StockMovement.objects.filter(note="Opening stock").update(
            created_at=timezone.now() - timedelta(days=30)
        )
        recent = Order.objects.filter(
            status=S.DELIVERED, delivered_at__gt=timezone.now() - timedelta(days=6)
        ).first()
        if recent:
            services.request_return(recent.items.first(), 1, "Arrived with a scratch")
        for product, level in products:
            product.refresh_from_db()
            if product.stock != level:
                change_stock(
                    product.pk, level - product.stock, StockMovement.Reason.CORRECTION,
                    user=admin, note="Stock count",
                )  # fmt: skip
