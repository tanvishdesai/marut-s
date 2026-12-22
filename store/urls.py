from django.urls import path

from . import views

app_name = "store"

urlpatterns = [
    path("", views.product_list_view, name="product_list"),
    path("product/<int:product_id>/", views.product_detail_view, name="product_detail"),
    path("cart/", views.cart_view, name="cart"),
    path("cart/add/<int:product_id>/", views.add_to_cart, name="add_to_cart"),
    path("cart/update/<int:product_id>/", views.update_cart, name="update_cart"),
    path("cart/remove/<int:product_id>/", views.remove_from_cart, name="remove_from_cart"),
    path("about/", views.about_view, name="about"),
    path("policies/", views.policies_view, name="policies"),
]
