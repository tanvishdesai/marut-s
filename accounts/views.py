from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import AddressForm, SignUpForm


def next_url(request, fallback):
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return fallback


def signup(request):
    if request.user.is_authenticated:
        return redirect("store:product_list")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect(next_url(request, "store:product_list"))
    return render(request, "registration/signup.html", {"form": form, "next": next_url(request, "")})


@login_required
def addresses(request):
    form = AddressForm(request.POST or None, initial={"full_name": request.user.first_name})
    if request.method == "POST" and form.is_valid():
        address = form.save(commit=False)
        address.user = request.user
        address.save()
        messages.success(request, "Address saved.")
        return redirect(next_url(request, "accounts:addresses"))
    return render(
        request,
        "accounts/addresses.html",
        {"form": form, "addresses": request.user.addresses.all(), "next": next_url(request, "")},
    )


@login_required
@require_POST
def delete_address(request, pk):
    get_object_or_404(request.user.addresses, pk=pk).delete()
    messages.success(request, "Address removed.")
    return redirect("accounts:addresses")
