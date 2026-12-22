from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse

ICONS = {"stationery", "electronics", "lighting", "kitchen", "storage"}


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class ProductQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def low_stock(self):
        return self.filter(is_active=True, stock__lte=F("low_stock_threshold"))


class Product(models.Model):
    class GstRate(models.IntegerChoices):
        ZERO = 0, "0%"
        FIVE = 5, "5%"
        EIGHTEEN = 18, "18%"
        FORTY = 40, "40%"

    name = models.CharField(max_length=200)
    sku = models.CharField("SKU", max_length=40, unique=True, null=True, blank=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products", null=True, blank=True
    )
    description = models.TextField()
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("1"))],
        help_text="Selling price in rupees, including GST.",
    )
    gst_rate = models.PositiveSmallIntegerField("GST rate", choices=GstRate.choices, default=GstRate.EIGHTEEN)
    hsn_code = models.CharField("HSN code", max_length=8, blank=True)
    stock = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    is_active = models.BooleanField(default=True)
    image = models.ImageField(upload_to="product-images/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(stock__gte=0), name="product_stock_not_negative"),
            models.CheckConstraint(condition=Q(price__gt=0), name="product_price_positive"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.sku = self.sku or None  # a blank SKU must not clash with another blank SKU
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("store:product_detail", args=[self.pk])

    @property
    def icon(self):
        """Picture used until the product has a photo."""
        slug = self.category.slug if self.category else ""
        return f"icons/{slug if slug in ICONS else 'default'}.svg"

    @property
    def is_low(self):
        return self.stock <= self.low_stock_threshold


class StockMovement(models.Model):
    """One row for every change in stock, so the current level can always be explained."""

    class Reason(models.TextChoices):
        PURCHASE = "purchase", "Stock received"
        SALE = "sale", "Reserved for order"
        RELEASE = "release", "Order cancelled"
        RETURN = "return", "Customer return"
        CORRECTION = "correction", "Count correction"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="movements")
    change = models.IntegerField()
    balance = models.PositiveIntegerField(help_text="Stock after this change.")
    reason = models.CharField(max_length=12, choices=Reason.choices)
    order = models.ForeignKey("orders.Order", on_delete=models.SET_NULL, null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.product} {self.change:+d}"
