"""Фільтри для транзакцій за типом, складом та діапазоном дат."""
import django_filters
from django.db.models import Q
from inventory.models import StockTransaction


class StockTransactionFilter(django_filters.FilterSet):
    """Фільтрація руху товарів за типом, складом (відправник або отримувач) та датами."""

    transaction_type = django_filters.CharFilter(field_name="transaction_type", lookup_expr="iexact")
    warehouse = django_filters.NumberFilter(method="filter_by_warehouse")
    date_from = django_filters.IsoDateTimeFilter(field_name="timestamp", lookup_expr="gte")
    date_to = django_filters.IsoDateTimeFilter(field_name="timestamp", lookup_expr="lte")

    class Meta:
        model = StockTransaction
        fields = ["transaction_type", "warehouse", "date_from", "date_to"]

    def filter_by_warehouse(self, queryset, name, value):
        """Повертає транзакції, де склад є відправником або отримувачем."""
        return queryset.filter(Q(source_warehouse_id=value) | Q(target_warehouse_id=value))