from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from orders import services
from orders.invoice import build_invoice, gst_summary, money, split_tax
from orders.models import Order, Refund, ReturnRequest
from orders.services import OrderError

from .base import ShopTestCase


class PlaceOrderTests(ShopTestCase):
    def test_reserves_stock_and_copies_prices(self):
        order = self.place({self.mug.pk: 2, self.lamp.pk: 1})
        self.assertEqual(order.total, Decimal("1236.00"))
        self.assertEqual((self.stock(self.mug), self.stock(self.lamp)), (8, 2))
        self.mug.price = 999
        self.mug.save()
        self.address.delete()
        order = Order.objects.get(pk=order.pk)
        self.assertEqual(order.items.first().unit_price, Decimal("118.00"))
        self.assertIn("1 Test Road", order.ship_address)

    def test_all_or_nothing(self):
        with self.assertRaisesMessage(OrderError, "Only 3 of Lamp left"):
            self.place({self.mug.pk: 1, self.lamp.pk: 4})
        self.assertEqual(self.stock(self.mug), 10)
        self.assertFalse(Order.objects.exists())

    def test_refuses_bad_orders(self):
        for quantities in ({}, {self.mug.pk: 0}, {self.mug.pk: 21}, {99999: 1}):
            with self.assertRaises(OrderError):
                services.place_order(self.user, self.address, quantities)

    def test_unpaid_order_limit(self):
        for _ in range(services.MAX_UNPAID_ORDERS):
            self.place({self.mug.pk: 1})
        with self.assertRaisesMessage(OrderError, "unpaid orders"):
            self.place({self.mug.pk: 1})


class LifecycleTests(ShopTestCase):
    def test_happy_path(self):
        order = self.deliver(self.pay(self.place()))
        self.assertEqual(order.status, Order.Status.DELIVERED)
        self.assertEqual(
            list(order.events.values_list("status", flat=True)),
            ["pending", "paid", "packed", "shipped", "delivered"],
        )

    def test_steps_cannot_be_skipped(self):
        order = self.place()
        with self.assertRaises(OrderError):
            services.advance_order(order, Order.Status.PACKED, self.staff)
        with self.assertRaises(OrderError):
            services.advance_order(order, Order.Status.PAID, self.staff)

    def test_cancelling_unpaid_returns_stock_without_refund(self):
        services.cancel_order(self.place(), self.user)
        self.assertEqual(self.stock(self.mug), 10)
        self.assertFalse(Refund.objects.exists())

    def test_cancelling_paid_owes_a_refund_once(self):
        order = self.pay(self.place())
        services.cancel_order(order, self.user)
        with self.assertRaises(OrderError):
            services.cancel_order(order, self.user)
        self.assertEqual(self.stock(self.mug), 10)
        self.assertEqual(Refund.objects.get().amount, order.total)

    def test_customer_cannot_cancel_once_packed(self):
        order = services.advance_order(self.pay(self.place()), Order.Status.PACKED, self.staff)
        with self.assertRaises(OrderError):
            services.cancel_order(order, self.user, by_customer=True)
        services.cancel_order(order, self.staff)

    @override_settings(ORDER_HOLD_MINUTES=30)
    def test_expired_orders_release_stock(self):
        old, fresh = self.place(), self.place()
        Order.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(minutes=31))
        call_command("release_expired_orders", stdout=mock.Mock())
        old.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual((old.status, fresh.status), ("cancelled", "pending"))
        self.assertEqual(self.stock(self.mug), 8)

    def test_emails(self):
        with self.captureOnCommitCallbacks(execute=True):
            order = self.pay(self.place())
        self.assertEqual(mail.outbox[0].attachments[0][0], f"{order.number}.pdf")
        with self.captureOnCommitCallbacks(execute=True):
            services.cancel_order(order, self.user)
        self.assertIn("refund", mail.outbox[1].body)

    def test_mail_failure_does_not_undo_the_order(self):
        with mock.patch("orders.emails.EmailMessage.send", side_effect=OSError):
            with self.assertLogs("orders", "ERROR"), self.captureOnCommitCallbacks(execute=True):
                order = self.pay(self.place())
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)


class ReturnTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.order = self.deliver(self.pay(self.place()))
        self.item = self.order.items.get()

    def test_return_restocks_and_owes_part_refund(self):
        request = services.request_return(self.item, 1, "Chipped")
        request = services.update_return(request, "approved", self.staff)
        services.update_return(request, "received", self.staff)
        self.assertEqual(self.stock(self.mug), 9)
        refund = Refund.objects.get()
        self.assertEqual(refund.amount, Decimal("118.00"))
        services.complete_refund(refund, "rfnd_1")
        with self.assertRaises(OrderError):
            services.complete_refund(refund, "rfnd_2")

    def test_damaged_items_can_stay_out_of_stock(self):
        request = services.request_return(self.item, 1, "Broken")
        request = services.update_return(request, "approved", self.staff)
        services.update_return(request, "received", self.staff, restock=False)
        self.assertEqual(self.stock(self.mug), 8)

    def test_cannot_return_more_than_bought(self):
        services.request_return(self.item, 2, "Chipped")
        with self.assertRaises(OrderError):
            services.request_return(self.item, 1, "Chipped")

    def test_rejected_returns_can_be_asked_again(self):
        request = services.request_return(self.item, 2, "Chipped")
        services.update_return(request, ReturnRequest.Status.REJECTED, self.staff)
        self.assertEqual(self.item.returnable, 2)

    def test_return_window(self):
        Order.objects.update(delivered_at=timezone.now() - timedelta(days=8))
        with self.assertRaisesMessage(OrderError, "return period"):
            services.request_return(self.item, 1, "Late")


class InvoiceTests(ShopTestCase):
    def test_gst_is_taken_out_of_the_price(self):
        item = self.place({self.mug.pk: 1}).items.get()
        self.assertEqual((item.taxable, item.tax), (Decimal("100.00"), Decimal("18.00")))

    def test_totals_add_up_across_rates(self):
        cup = self.make_product("Cup", "33.33", 9, gst_rate=5)
        order = self.place({self.mug.pk: 3, cup.pk: 7})
        parts = sum(taxable + tax for taxable, tax in gst_summary(order).values())
        self.assertEqual(parts, order.total)
        self.assertEqual(sum(split_tax(Decimal("0.03"))), Decimal("0.03"))

    def test_numbers_are_one_unbroken_series(self):
        self.pay(self.place(), "a")
        self.place()  # unpaid: must not use up a number
        self.pay(self.place(), "b")
        numbers = Order.objects.exclude(invoice_number=None).order_by("id")
        self.assertEqual([o.invoice_number[-5:] for o in numbers], ["00001", "00002"])
        self.assertTrue(all(len(o.invoice_number) <= 16 for o in numbers))

    def test_financial_year_starts_in_april(self):
        day = timezone.datetime
        self.assertEqual(services.financial_year(day(2027, 3, 31)), "26-27")
        self.assertEqual(services.financial_year(day(2027, 4, 1)), "27-28")

    def test_indian_number_format(self):
        self.assertEqual(money(Decimal("1234567.5")), "12,34,567.50")
        self.assertEqual(money(Decimal("99")), "99.00")

    def test_pdf_handles_other_states_and_odd_names(self):
        address = self.make_address(self.user, state="Kerala")
        address.full_name = "<b>A & B</b>"
        self.assertTrue(build_invoice(self.pay(self.place(address=address))).startswith(b"%PDF"))


class OrderPageTests(ShopTestCase):
    def test_checkout_to_order(self):
        self.client.post(reverse("store:add_to_cart", args=[self.mug.pk]), {"quantity": 2})
        self.assertRedirects(
            self.client.get(reverse("orders:checkout")), "/accounts/login/?next=/orders/checkout/"
        )
        self.client.force_login(self.user)
        self.client.post(reverse("store:add_to_cart", args=[self.mug.pk]), {"quantity": 2})
        self.assertContains(self.client.get(reverse("orders:checkout")), "1 Test Road")
        response = self.client.post(reverse("orders:checkout"), {"address": self.address.pk})
        order = Order.objects.get()
        self.assertRedirects(
            response, reverse("orders:pay", args=[order.number]), fetch_redirect_response=False
        )
        self.assertEqual(self.client.session["cart"], {})

    def test_checkout_refuses_someone_elses_address(self):
        self.client.force_login(self.other)
        self.client.post(reverse("store:add_to_cart", args=[self.mug.pk]))
        self.client.post(reverse("orders:checkout"), {"address": self.address.pk})
        self.assertFalse(Order.objects.exists())

    def test_other_customers_cannot_see_or_change_an_order(self):
        order = self.pay(self.place())
        self.client.force_login(self.other)
        for name in ("detail", "invoice", "pay"):
            url = reverse(f"orders:{name}", args=[order.number])
            self.assertEqual(self.client.get(url).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("orders:cancel", args=[order.number])).status_code, 404)

    def test_owner_pages(self):
        order = self.deliver(self.pay(self.place()))
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("orders:list")), order.number)
        self.assertContains(self.client.get(order.get_absolute_url()), "Return an item")
        response = self.client.get(reverse("orders:invoice", args=[order.number]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        url = reverse("orders:request_return", args=[order.number, order.items.get().pk])
        self.client.post(url, {"quantity": 1, "reason": "Chipped"})
        self.assertEqual(ReturnRequest.objects.count(), 1)

    def test_no_invoice_before_payment(self):
        order = self.place()
        self.client.force_login(self.user)
        url = reverse("orders:invoice", args=[order.number])
        self.assertEqual(self.client.get(url).status_code, 404)
