"""Моделі системи управління складськими запасами."""
from django.conf import settings
from django.db import models
from django.utils import timezone


class ActiveProductManager(models.Manager):
    """Менеджер, який за замовчуванням повертає лише не видалені (активні) товари."""

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class Warehouse(models.Model):
    """Склад компанії."""

    name = models.CharField(max_length=120, unique=True)
    address = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class Product(models.Model):
    """Товар із підтримкою Soft Delete та мінімальним порогом залишку."""

    sku = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    base_price = models.DecimalField(max_digits=12, decimal_places=2)
    min_stock_level = models.PositiveIntegerField(default=0)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    # По замовчуванню objects повертає активні товари; all_objects — включно з видаленими
    objects = ActiveProductManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["id"]

    def soft_delete(self):
        """Позначає товар як видалений без видалення історії транзакцій."""
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=["is_deleted", "deleted_at"])

    def __str__(self):
        return f"{self.sku} — {self.name}"


class StockTransaction(models.Model):
    """Рух товарів: надходження (IN), відвантаження (OUT), переміщення (TRANSFER)."""

    TX_IN = "IN"
    TX_OUT = "OUT"
    TX_TRANSFER = "TRANSFER"

    TX_CHOICES = [
        (TX_IN, "Надходження"),
        (TX_OUT, "Відвантаження"),
        (TX_TRANSFER, "Переміщення"),
    ]

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    transaction_type = models.CharField(max_length=16, choices=TX_CHOICES)
    quantity = models.PositiveIntegerField()
    source_warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="outgoing_transactions",
    )
    target_warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="incoming_transactions",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_transactions",
    )
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-timestamp", "-id"]

    def __str__(self):
        return f"[{self.transaction_type}] {self.product.sku} x{self.quantity}"