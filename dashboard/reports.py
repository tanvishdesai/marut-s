from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from orders.models import Order, OrderItem, Refund, ReturnRequest
from store.models import Product


def summary(days=30):
    """Sales for the last `days` days, counted on the day each order was paid."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    sold = Order.objects.filter(status__in=Order.SOLD, paid_at__date__gte=start)
    totals = sold.aggregate(revenue=Sum("total"), orders=Count("id"))
    revenue, orders = totals["revenue"] or Decimal("0"), totals["orders"]
    by_day = dict(
        sold.annotate(day=TruncDate("paid_at"))
        .values("day")
        .annotate(total=Sum("total"))
        .values_list("day", "total")
    )
    daily = [
        {"day": start + timedelta(days=n), "total": by_day.get(start + timedelta(days=n), 0)}
        for n in range(days)
    ]
    peak = max((d["total"] for d in daily), default=0) or 1
    for d in daily:
        d["percent"] = round(float(d["total"]) / float(peak) * 100, 1)
    return {
        "days": days,
        "revenue": revenue,
        "orders": orders,
        "average": revenue / orders if orders else Decimal("0"),
        "today": by_day.get(today, Decimal("0")),
        "daily": daily,
        "peak": peak,
        "top_products": list(
            OrderItem.objects.filter(order__in=sold)
            .values("product_id", "product__name")
            .annotate(units=Sum("quantity"), sales=Sum(F("quantity") * F("unit_price")))
            .order_by("-sales")[:5]
        ),
        "to_pack": Order.objects.filter(status=Order.Status.PAID).count(),
        "to_ship": Order.objects.filter(status=Order.Status.PACKED).count(),
        "open_returns": ReturnRequest.objects.filter(
            status__in=[ReturnRequest.Status.REQUESTED, ReturnRequest.Status.APPROVED]
        ).count(),
        "refunds_due": Refund.objects.filter(status=Refund.Status.DUE).aggregate(
            n=Count("id"), total=Sum("amount")
        ),
        "low_stock": Product.objects.low_stock().order_by("stock", "name"),
    }
