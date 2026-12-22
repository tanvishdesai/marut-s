import csv
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from orders import services
from orders.models import Order, Refund, ReturnRequest
from store.models import Product
from store.stock import OutOfStock, change_stock

from .forms import ProductForm, StockForm
from .reports import summary


def _role(test):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


staff_only = _role(lambda user: user.is_staff)
admin_only = _role(lambda user: user.is_superuser)  # prices, products and refunds


@staff_only
def home(request):
    recent = Order.objects.exclude(status=Order.Status.PENDING).select_related("user")[:8]
    return render(request, "dashboard/home.html", {"s": summary(), "recent": recent})


def _filtered_orders(request):
    orders = Order.objects.select_related("user")
    status = request.GET.get("status", "")
    query = request.GET.get("q", "").strip()
    if status in Order.Status.values:
        orders = orders.filter(status=status)
    if query:
        orders = orders.filter(
            Q(number__icontains=query)
            | Q(ship_name__icontains=query)
            | Q(ship_phone__icontains=query)
            | Q(invoice_number__iexact=query)
        )
    return orders, status, query


@staff_only
def orders(request):
    found, status, query = _filtered_orders(request)
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "dashboard/orders.html",
        {
            "page": Paginator(found, 20).get_page(request.GET.get("page")),
            "status": status,
            "q": query,
            "statuses": Order.Status.choices,
            "querystring": params.urlencode(),
        },
    )


def _csv_safe(value):
    """Stop a spreadsheet from running customer text as a formula."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@staff_only
def orders_csv(request):
    found, _, _ = _filtered_orders(request)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="orders-{timezone.localdate()}.csv"'
    writer = csv.writer(response)
    writer.writerow(["Order", "Date", "Customer", "State", "Status", "Invoice", "Taxable", "GST", "Total"])
    for order in found.prefetch_related("items"):
        writer.writerow(
            [
                order.number,
                timezone.localtime(order.created_at).strftime("%Y-%m-%d %H:%M"),
                _csv_safe(order.ship_name),
                order.ship_state,
                order.get_status_display(),
                order.invoice_number or "",
                order.taxable,
                order.tax,
                order.total,
            ]
        )
    return response


@staff_only
def order(request, number):
    order = get_object_or_404(Order.objects.select_related("user"), number=number)
    if request.method == "POST":
        status = request.POST.get("status", "")
        try:
            if status == Order.Status.CANCELLED:
                services.cancel_order(order, request.user, "Cancelled by staff")
            else:
                services.advance_order(order, status, request.user)
            messages.success(request, "Order updated.")
        except services.OrderError as error:
            messages.error(request, str(error))
        return redirect("dashboard:order", number)
    steps = [
        (s.value, s.label)
        for s in (Order.Status.PACKED, Order.Status.SHIPPED, Order.Status.DELIVERED)
        if order.can_become(s)
    ]
    return render(
        request,
        "dashboard/order.html",
        {"order": order, "steps": steps, "can_cancel": order.can_become(Order.Status.CANCELLED)},
    )


@staff_only
def products(request):
    found = Product.objects.select_related("category")
    query = request.GET.get("q", "").strip()
    low = request.GET.get("low") == "1"
    if query:
        found = found.filter(Q(name__icontains=query) | Q(sku__icontains=query))
    if low:
        found = found.low_stock()
    return render(
        request,
        "dashboard/products.html",
        {"page": Paginator(found, 25).get_page(request.GET.get("page")), "q": query, "low": low},
    )


@admin_only
def product_edit(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        messages.success(request, "Product saved.")
        return redirect("dashboard:stock", product.pk)
    return render(request, "dashboard/product_form.html", {"form": form, "product": product})


@staff_only
def stock(request, pk):
    product = get_object_or_404(Product, pk=pk)
    form = StockForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            change_stock(pk, data["change"], data["reason"], user=request.user, note=data["note"])
            messages.success(request, "Stock updated.")
            return redirect("dashboard:stock", pk)
        except OutOfStock as error:
            form.add_error("change", str(error))
    history = product.movements.select_related("order", "user")[:30]
    return render(request, "dashboard/stock.html", {"product": product, "form": form, "history": history})


@staff_only
def returns(request):
    return render(
        request,
        "dashboard/returns.html",
        {
            "returns": ReturnRequest.objects.select_related("item__order")[:50],
            "refunds": Refund.objects.select_related("order")[:50],
        },
    )


@staff_only
@require_POST
def return_update(request, pk):
    item = get_object_or_404(ReturnRequest, pk=pk)
    try:
        services.update_return(
            item,
            request.POST.get("status", ""),
            request.user,
            restock=request.POST.get("restock") == "1",
        )
        messages.success(request, "Return updated.")
    except services.OrderError as error:
        messages.error(request, str(error))
    return redirect("dashboard:returns")


@admin_only
@require_POST
def refund_done(request, pk):
    refund = get_object_or_404(Refund, pk=pk)
    try:
        services.complete_refund(refund, request.POST.get("reference", ""))
        messages.success(request, "Refund recorded.")
    except services.OrderError as error:
        messages.error(request, str(error))
    return redirect("dashboard:returns")
