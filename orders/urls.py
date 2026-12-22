from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("", views.order_list, name="list"),
    path("checkout/", views.checkout, name="checkout"),
    path("webhooks/razorpay/", views.razorpay_webhook, name="razorpay_webhook"),
    path("<str:number>/", views.order_detail, name="detail"),
    path("<str:number>/pay/", views.pay, name="pay"),
    path("<str:number>/pay/demo/", views.demo_pay, name="demo_pay"),
    path("<str:number>/pay/razorpay/", views.razorpay_return, name="razorpay_return"),
    path("<str:number>/cancel/", views.cancel, name="cancel"),
    path("<str:number>/invoice/", views.invoice, name="invoice"),
    path("<str:number>/return/<int:item_id>/", views.request_return, name="request_return"),
]
