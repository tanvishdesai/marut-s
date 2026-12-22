"""Two people acting at the same moment. Needs PostgreSQL: SQLite has no row locks."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth.models import User
from django.db import connection, connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from orders import services
from orders.models import Order, Payment

from .base import ShopData


@skipUnlessDBFeature("has_select_for_update")
class ConcurrencyTests(ShopData, TransactionTestCase):
    def setUp(self):
        self.make_shop()

    def together(self, jobs):
        barrier = Barrier(len(jobs))

        def run(job):
            try:
                connection.ensure_connection()
                barrier.wait(timeout=10)
                return job()
            except services.OrderError as error:
                return error
            finally:
                connections.close_all()

        with ThreadPoolExecutor(len(jobs)) as pool:
            return list(pool.map(run, jobs))

    def people(self, count):
        users = [User.objects.create_user(f"buyer{n}") for n in range(count)]
        return [self.make_address(user) for user in users]

    def test_last_items_are_not_oversold(self):
        jobs = [
            lambda a=address: services.place_order(a.user, a, {self.lamp.pk: 1})
            for address in self.people(10)
        ]
        results = self.together(jobs)
        self.assertEqual(sum(isinstance(r, Order) for r in results), 3)
        self.assertEqual(self.stock(self.lamp), 0)

    def test_orders_sharing_products_do_not_deadlock(self):
        baskets = [{self.mug.pk: 1, self.lamp.pk: 1}, {self.lamp.pk: 1, self.mug.pk: 1}]
        jobs = [
            lambda a=address, b=baskets[n % 2]: services.place_order(a.user, a, b)
            for n, address in enumerate(self.people(8))
        ]
        results = self.together(jobs)
        self.assertEqual(sum(isinstance(r, Order) for r in results), 3)
        self.assertEqual(self.stock(self.mug), 7)

    def test_repeated_payment_message_counts_once(self):
        order = self.place()
        Payment.objects.create(
            order=order, provider="razorpay", provider_order_id="order_X", amount=order.total
        )
        self.together([lambda: services.confirm_payment("order_X", "pay_X")] * 6)
        self.assertEqual(order.events.filter(status="paid").count(), 1)
        self.assertEqual(order.refunds.count(), 0)

    def test_invoice_numbers_stay_unique(self):
        jobs = []
        for n, address in enumerate(self.people(8)):
            order = self.place({self.mug.pk: 1}, address)
            Payment.objects.create(
                order=order, provider="razorpay", provider_order_id=f"o{n}", amount=order.total
            )
            jobs.append(lambda n=n: services.confirm_payment(f"o{n}", f"p{n}"))
        self.together(jobs)
        numbers = sorted(Order.objects.values_list("invoice_number", flat=True))
        self.assertEqual([x[-5:] for x in numbers], [f"{n:05d}" for n in range(1, 9)])

    def test_pay_and_cancel_together_never_lose_money(self):
        order = self.place()
        Payment.objects.create(
            order=order, provider="razorpay", provider_order_id="order_Y", amount=order.total
        )
        self.together(
            [
                lambda: services.confirm_payment("order_Y", "pay_Y"),
                lambda: services.cancel_order(order, self.user),
            ]
        )
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.refunds.count(), 1)
        self.assertEqual(self.stock(self.mug), 10)
