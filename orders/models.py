import secrets
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q, Sum
from django.urls import reverse

from store.models import Product

PAISA = Decimal("0.01")
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I


def new_order_number():
    return "OD-" + "".join(secrets.choice(CODE_LETTERS) for _ in range(9))


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting payment"
        PAID = "paid", "Paid"
        PACKED = "packed", "Packed"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    # What each status may change to. Everything else is refused.
    NEXT = {
        Status.PENDING: {Status.PAID, Status.CANCELLED},
        Status.PAID: {Status.PACKED, Status.CANCELLED},
        Status.PACKED: {Status.SHIPPED, Status.CANCELLED},
        Status.SHIPPED: {Status.DELIVERED},
        Status.DELIVERED: set(),
        Status.CANCELLED: set(),
    }
    SOLD = [Status.PAID, Status.PACKED, Status.SHIPPED, Status.DELIVERED]

    number = models.CharField(max_length=16, unique=True, default=new_order_number, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)

    # Copied from the address, so later edits do not rewrite past orders.
    ship_name = models.CharField(max_length=120)
    ship_phone = models.CharField(max_length=10)
    ship_address = models.TextField()
    ship_state = models.CharField(max_length=60)

    total = models.DecimalField(max_digits=12, decimal_places=2)
    invoice_number = models.CharField(max_length=16, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return self.number

    def get_absolute_url(self):
        return reverse("orders:detail", args=[self.number])

    def can_become(self, status):
        return status in self.NEXT[self.status]

    @property
    def customer_can_cancel(self):
        return self.status in {self.Status.PENDING, self.Status.PAID}

    @property
    def same_state(self):
        return self.ship_state == settings.STORE_STATE

    @property
    def taxable(self):
        return sum((item.taxable for item in self.items.all()), Decimal("0"))

    @property
    def tax(self):
        return self.total - self.taxable


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="order_items")
    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=40, blank=True)
    hsn_code = models.CharField(max_length=8, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    gst_rate = models.PositiveSmallIntegerField()
    quantity = models.PositiveIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["order", "product"], name="one_line_per_product"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="item_quantity_positive"),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.name}"

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    @property
    def taxable(self):
        """Price before GST. Shelf prices include GST, so the tax is taken out, not added."""
        rate = Decimal(100 + self.gst_rate) / 100
        return (self.line_total / rate).quantize(PAISA, ROUND_HALF_UP)

    @property
    def tax(self):
        return self.line_total - self.taxable

    @property
    def returnable(self):
        used = self.returns.exclude(status=ReturnRequest.Status.REJECTED).aggregate(n=Sum("quantity"))["n"]
        return self.quantity - (used or 0)


class OrderEvent(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=10, choices=Order.Status.choices)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class Payment(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Started"
        PAID = "paid", "Paid"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    provider = models.CharField(max_length=10)
    provider_order_id = models.CharField(max_length=64, unique=True)
    provider_payment_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.CREATED)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]


class ReturnRequest(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        RECEIVED = "received", "Received"

    NEXT = {
        Status.REQUESTED: {Status.APPROVED, Status.REJECTED},
        Status.APPROVED: {Status.RECEIVED},
        Status.REJECTED: set(),
        Status.RECEIVED: set(),
    }

    item = models.ForeignKey(OrderItem, on_delete=models.CASCADE, related_name="returns")
    quantity = models.PositiveIntegerField()
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class Refund(models.Model):
    """Money owed back to a customer. Staff send it, then record the bank or gateway reference."""

    class Status(models.TextChoices):
        DUE = "due", "Due"
        DONE = "done", "Refunded"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="refunds")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=200)
    status = models.CharField(max_length=4, choices=Status.choices, default=Status.DUE)
    reference = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "-created_at"]


class InvoiceCounter(models.Model):
    """Keeps invoice numbers in one unbroken series per financial year."""

    year = models.CharField(max_length=5, unique=True)
    last = models.PositiveIntegerField(default=0)
