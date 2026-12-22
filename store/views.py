from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .cart import MAX_PER_ITEM, Cart
from .models import Category, Product

SORTS = {
    "name": ("Name", ["name", "id"]),
    "price": ("Price: low to high", ["price", "id"]),
    "-price": ("Price: high to low", ["-price", "id"]),
    "new": ("Newest", ["-created_at", "-id"]),
}


def parse_quantity(value, default=1):
    try:
        return max(0, min(int(value), MAX_PER_ITEM))
    except (TypeError, ValueError):
        return default


def product_list_view(request):
    products = Product.objects.active().select_related("category")
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    sort = request.GET.get("sort", "name")
    in_stock = request.GET.get("in_stock") == "1"
    if query:
        products = products.filter(
            Q(name__icontains=query) | Q(description__icontains=query) | Q(sku__iexact=query)
        )
    if category:
        products = products.filter(category__slug=category)
    if in_stock:
        products = products.filter(stock__gt=0)
    products = products.order_by(*SORTS.get(sort, SORTS["name"])[1])
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "store/product_list.html",
        {
            "page": Paginator(products, 12).get_page(request.GET.get("page")),
            "categories": Category.objects.filter(products__is_active=True).distinct(),
            "q": query,
            "category": category,
            "sort": sort,
            "in_stock": in_stock,
            "sorts": [(key, label) for key, (label, _) in SORTS.items()],
            "querystring": params.urlencode(),
        },
    )


def product_detail_view(request, product_id):
    product = get_object_or_404(Product.objects.active(), pk=product_id)
    related = Product.objects.active().filter(category=product.category).exclude(pk=product.pk)[:4]
    return render(
        request,
        "store/product_detail.html",
        {"product": product, "related": related, "max_quantity": min(product.stock, MAX_PER_ITEM)},
    )


def cart_view(request):
    lines = Cart(request).lines()
    return render(
        request,
        "store/cart.html",
        {
            "lines": lines,
            "total": sum(line["subtotal"] for line in lines),
            "short": any(line["short"] for line in lines),
        },
    )


@require_POST
def add_to_cart(request, product_id):
    product = get_object_or_404(Product.objects.active(), pk=product_id)
    cart = Cart(request)
    wanted = parse_quantity(request.POST.get("quantity"))
    before = cart.data.get(str(product.pk), 0)
    now = cart.add(product, wanted)
    if now == 0:
        messages.error(request, f"{product.name} is out of stock.")
    elif now < before + wanted:
        messages.warning(request, f"You can order up to {now} of {product.name} right now.")
    else:
        messages.success(request, f"{product.name} added to your cart.")
    return redirect("store:cart")


@require_POST
def update_cart(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    cart = Cart(request)
    current = cart.data.get(str(product.pk), 0)
    wanted = parse_quantity(request.POST.get("quantity"), default=current)
    if cart.set(product, wanted) < wanted:
        messages.warning(request, f"Only {product.stock} of {product.name} left.")
    return redirect("store:cart")


@require_POST
def remove_from_cart(request, product_id):
    Cart(request).remove(product_id)
    return redirect("store:cart")


def about_view(request):
    return render(request, "store/about.html")


def policies_view(request):
    return render(request, "store/policies.html")
