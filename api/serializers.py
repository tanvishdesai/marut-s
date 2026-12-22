from rest_framework import serializers

from accounts.models import Address
from orders.models import Order, OrderItem
from store.cart import MAX_PER_ITEM
from store.models import Category, Product


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["name", "slug"]


class ProductSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    in_stock = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = ["id", "name", "sku", "category", "description", "price", "gst_rate", "in_stock", "image"]

    def get_in_stock(self, product) -> bool:
        return product.stock > 0


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = ["id", "full_name", "phone", "line1", "line2", "city", "state", "pincode"]


class OrderItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = ["product", "name", "quantity", "unit_price", "gst_rate", "line_total"]


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "number", "status", "total", "invoice_number", "ship_name", "ship_address",
            "created_at", "paid_at", "items",
        ]  # fmt: skip


class NewOrderItemSerializer(serializers.Serializer):
    product = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_PER_ITEM)


class NewOrderSerializer(serializers.Serializer):
    address = serializers.IntegerField(min_value=1)
    items = NewOrderItemSerializer(many=True, allow_empty=False, max_length=50)

    def validate_items(self, items):
        if len({item["product"] for item in items}) != len(items):
            raise serializers.ValidationError("List each product once.")
        return items


class SalesReportSerializer(serializers.Serializer):
    days = serializers.IntegerField()
    revenue = serializers.DecimalField(max_digits=14, decimal_places=2)
    orders = serializers.IntegerField()
    low_stock = serializers.ListField(child=serializers.CharField())
