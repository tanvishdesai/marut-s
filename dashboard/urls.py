from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("orders/", views.orders, name="orders"),
    path("orders.csv", views.orders_csv, name="orders_csv"),
    path("orders/<str:number>/", views.order, name="order"),
    path("products/", views.products, name="products"),
    path("products/new/", views.product_edit, name="product_new"),
    path("products/<int:pk>/", views.product_edit, name="product_edit"),
    path("products/<int:pk>/stock/", views.stock, name="stock"),
    path("returns/", views.returns, name="returns"),
    path("returns/<int:pk>/", views.return_update, name="return_update"),
    path("refunds/<int:pk>/", views.refund_done, name="refund_done"),
]
