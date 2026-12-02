"""Серіалізатори DRF для складів, товарів, транзакцій та реєстрації користувачів."""
from django.contrib.auth import get_user_model
from rest_framework import serializers
from inventory.models import Product, StockTransaction, Warehouse

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    """Реєстрація нового співробітника."""

    password = serializers.CharField(write_only=True, min_length=6)

    class Meta:
        model = User
        fields = ["id", "username", "email", "password"]

    def create(self, validated_data):
        """Створює користувача з хешованим паролем."""
        return User.objects.create_user(
            username=validated_data["username"],
            email=validated_data.get("email", ""),
            password=validated_data["password"],
        )


class WarehouseSerializer(serializers.ModelSerializer):
    """Серіалізатор складу."""

    class Meta:
        model = Warehouse
        fields = ["id", "name", "address", "created_at"]
        read_only_fields = ["id", "created_at"]


class ProductSerializer(serializers.ModelSerializer):
    """Серіалізатор товару з обчисленими полями залишку та загальної вартості."""

    total_stock = serializers.IntegerField(read_only=True, default=0)
    total_value = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True, default=0)

    class Meta:
        model = Product
        fields = [
            "id",
            "sku",
            "name",
            "description",
            "base_price",
            "min_stock_level",
            "is_deleted",
            "total_stock",
            "total_value",
        ]
        read_only_fields = ["id", "is_deleted", "total_stock", "total_value"]


class StockTransactionSerializer(serializers.ModelSerializer):
    """Серіалізатор транзакції руху товарів."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    source_warehouse_name = serializers.CharField(source="source_warehouse.name", read_only=True, default=None)
    target_warehouse_name = serializers.CharField(source="target_warehouse.name", read_only=True, default=None)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True, default=None)

    class Meta:
        model = StockTransaction
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "transaction_type",
            "quantity",
            "source_warehouse",
            "source_warehouse_name",
            "target_warehouse",
            "target_warehouse_name",
            "created_by",
            "created_by_username",
            "timestamp",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "created_by_username",
            "timestamp",
            "product_sku",
            "product_name",
            "source_warehouse_name",
            "target_warehouse_name",
        ]