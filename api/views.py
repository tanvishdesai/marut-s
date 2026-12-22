from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from dashboard.reports import summary
from orders import services
from orders.models import Order
from store.models import Category, Product

from . import serializers


class TokenView(ObtainAuthToken):
    throttle_scope = "token"

    def get_throttles(self):
        from rest_framework.throttling import ScopedRateThrottle

        return [ScopedRateThrottle()]


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.all()
    serializer_class = serializers.CategorySerializer
    permission_classes = [AllowAny]
    lookup_field = "slug"


@extend_schema(parameters=[OpenApiParameter("q", str), OpenApiParameter("category", str)])
class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Product.objects.active().select_related("category")
    serializer_class = serializers.ProductSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        products = super().get_queryset()
        query = self.request.query_params.get("q")
        category = self.request.query_params.get("category")
        if query:
            products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
        if category:
            products = products.filter(category__slug=category)
        return products


class AddressViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = serializers.AddressSerializer
    queryset = serializers.Address.objects.none()

    def get_queryset(self):
        if self.request.user.is_anonymous:  # only while the API docs are being built
            return self.queryset
        return self.request.user.addresses.all()

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.OrderSerializer
    queryset = Order.objects.none()
    lookup_field = "number"

    def get_queryset(self):
        if self.request.user.is_anonymous:
            return self.queryset
        return self.request.user.orders.prefetch_related("items")

    @extend_schema(request=serializers.NewOrderSerializer, responses={201: serializers.OrderSerializer})
    def create(self, request):
        """Place an unpaid order and reserve its stock. Pay for it on the website."""
        data = serializers.NewOrderSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        address = get_object_or_404(request.user.addresses, pk=data.validated_data["address"])
        quantities = {i["product"]: i["quantity"] for i in data.validated_data["items"]}
        try:
            order = services.place_order(request.user, address, quantities)
        except services.OrderError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(self.get_serializer(order).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=serializers.OrderSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, number=None):
        try:
            order = services.cancel_order(
                self.get_object(), request.user, "Cancelled through the API", by_customer=True
            )
        except services.OrderError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(self.get_serializer(order).data)


class SalesReportView(APIView):
    permission_classes = [IsAdminUser]  # DRF's name for staff users

    @extend_schema(responses=serializers.SalesReportSerializer)
    def get(self, request):
        report = summary()
        report["low_stock"] = [p.name for p in report["low_stock"]]
        return Response(serializers.SalesReportSerializer(report).data)
