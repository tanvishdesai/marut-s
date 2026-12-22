"""Orders are read-only here: changes must go through orders.services to keep stock right."""

from django.contrib import admin

from .models import Order, OrderEvent, OrderItem, Payment, Refund, ReturnRequest


class ReadOnly:
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ItemInline(ReadOnly, admin.TabularInline):
    model = OrderItem


class PaymentInline(ReadOnly, admin.TabularInline):
    model = Payment


class EventInline(ReadOnly, admin.TabularInline):
    model = OrderEvent


@admin.register(Order)
class OrderAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ["number", "user", "status", "total", "invoice_number", "created_at"]
    list_filter = ["status", "created_at"]
    search_fields = ["number", "invoice_number", "user__username", "user__email"]
    inlines = [ItemInline, PaymentInline, EventInline]


@admin.register(Refund)
class RefundAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ["order", "amount", "reason", "status", "reference"]


@admin.register(ReturnRequest)
class ReturnAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ["item", "quantity", "status", "created_at"]
