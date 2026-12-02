"""Сервісні функції: ORM-агрегації залишків, Redis rate-limit, кеш звітів та сповіщення."""
from decimal import Decimal
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Case, DecimalField, ExpressionWrapper, F, IntegerField, Sum, Value, When
from django.db.models.functions import Coalesce
from rest_framework.exceptions import PermissionDenied, ValidationError

from inventory.models import Product, StockTransaction, Warehouse

SUMMARY_REPORT_CACHE_KEY = "inventory:summary_report:v1"
RATE_LIMIT_MAX_TX_PER_MIN = 50


def check_and_increment_rate_limit(user_id):
    """Обмежує створення транзакцій до 50 на хвилину для одного користувача через Redis."""
    if not user_id:
        return
    key = f"ratelimit:tx:user:{user_id}"
    # Ініціалізуємо лічильник з TTL 60 сек, якщо ключа ще немає
    if cache.add(key, 1, timeout=60):
        return
    try:
        current = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=60)
        current = 1
    if current > RATE_LIMIT_MAX_TX_PER_MIN:
        raise PermissionDenied(
            f"Перевищено ліміт: максимум {RATE_LIMIT_MAX_TX_PER_MIN} транзакцій на хвилину."
        )


def get_product_stock_on_warehouse(product_id, warehouse_id):
    """Динамічно рахує поточний залишок конкретного товару на конкретному складі через ORM."""
    agg = StockTransaction.objects.filter(product_id=product_id).aggregate(
        incoming=Coalesce(
            Sum("quantity", filter=Q_incoming_to(warehouse_id)),
            0,
            output_field=IntegerField(),
        ),
        outgoing=Coalesce(
            Sum("quantity", filter=Q_outgoing_from(warehouse_id)),
            0,
            output_field=IntegerField(),
        ),
    )
    return int(agg["incoming"] or 0) - int(agg["outgoing"] or 0)


def Q_incoming_to(warehouse_id):
    """Умова надходження товару на вказаний склад (IN або TRANSFER у цей склад)."""
    from django.db.models import Q
    return Q(target_warehouse_id=warehouse_id, transaction_type__in=[StockTransaction.TX_IN, StockTransaction.TX_TRANSFER])


def Q_outgoing_from(warehouse_id):
    """Умова списання товару з вказаного складу (OUT або TRANSFER з цього складу)."""
    from django.db.models import Q
    return Q(source_warehouse_id=warehouse_id, transaction_type__in=[StockTransaction.TX_OUT, StockTransaction.TX_TRANSFER])


def get_products_with_stock_queryset(ordering=None):
    """Повертає QuerySet активних товарів із анотованими загальним залишком та загальною вартістю."""
    stock_expr = ExpressionWrapper(
        Coalesce(
            Sum(
                Case(
                    When(transactions__transaction_type=StockTransaction.TX_IN, then=F("transactions__quantity")),
                    When(transactions__transaction_type=StockTransaction.TX_OUT, then=-F("transactions__quantity")),
                    default=Value(0),
                    output_field=IntegerField(),
                )
            ),
            Value(0),
            output_field=IntegerField(),
        ),
        output_field=IntegerField(),
    )
    total_value_expr = ExpressionWrapper(
        Cast_to_decimal(stock_expr) * F("base_price"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )
    qs = Product.objects.annotate(
        total_stock=stock_expr,
        total_value=total_value_expr,
    )
    allowed_ordering = {
        "total_stock": "total_stock",
        "-total_stock": "-total_stock",
        "base_price": "base_price",
        "-base_price": "-base_price",
        "total_value": "total_value",
        "-total_value": "-total_value",
        "name": "name",
        "-name": "-name",
    }
    if ordering in allowed_ordering:
        qs = qs.order_by(allowed_ordering[ordering], "id")
    return qs


def Cast_to_decimal(expr):
    """Приводить цілочисельний вираз залишку до Decimal для коректного множення на ціну."""
    from django.db.models.functions import Cast
    return Cast(expr, DecimalField(max_digits=14, decimal_places=2))


def get_warehouse_breakdown(warehouse):
    """Повертає список товарів, їхні залишки на конкретному складі та загальну вартість складу."""
    rows = []
    warehouse_total_value = Decimal("0.00")

    for prod in Product.all_objects.all().order_by("id"):
        stock = get_product_stock_on_warehouse(prod.id, warehouse.id)
        # Враховуємо товари з ненульовим залишком або активні товари з рухом на складі
        has_tx = StockTransaction.objects.filter(product_id=prod.id).filter(
            Q_incoming_to(warehouse.id) | Q_outgoing_from(warehouse.id)
        ).exists()
        if stock != 0 or has_tx:
            line_value = (Decimal(stock) * prod.base_price).quantize(Decimal("0.01"))
            warehouse_total_value += line_value
            rows.append({
                "product_id": prod.id,
                "sku": prod.sku,
                "name": prod.name,
                "is_deleted": prod.is_deleted,
                "base_price": str(prod.base_price),
                "stock": stock,
                "total_value": str(line_value),
            })

    return {
        "warehouse_id": warehouse.id,
        "warehouse_name": warehouse.name,
        "warehouse_address": warehouse.address,
        "total_value": str(warehouse_total_value.quantize(Decimal("0.01"))),
        "items": rows,
    }


def get_cached_summary_report():
    """Повертає загальний звіт по всіх складах із Redis-кешу або формує та кешує його."""
    cached = cache.get(SUMMARY_REPORT_CACHE_KEY)
    if cached is not None:
        return {"cached": True, "data": cached}

    warehouses = Warehouse.objects.all().order_by("id")
    report_items = []
    grand_total = Decimal("0.00")

    for wh in warehouses:
        breakdown = get_warehouse_breakdown(wh)
        wh_val = Decimal(breakdown["total_value"])
        grand_total += wh_val
        report_items.append({
            "warehouse_id": wh.id,
            "warehouse_name": wh.name,
            "warehouse_address": wh.address,
            "total_value": str(wh_val.quantize(Decimal("0.01"))),
            "products_count": len(breakdown["items"]),
        })

    payload = {
        "warehouses": report_items,
        "grand_total_value": str(grand_total.quantize(Decimal("0.01"))),
    }
    cache.set(SUMMARY_REPORT_CACHE_KEY, payload, timeout=300)
    return {"cached": False, "data": payload}


def invalidate_summary_cache():
    """Очищає кеш загального звіту після створення нової транзакції."""
    cache.delete(SUMMARY_REPORT_CACHE_KEY)


def send_low_stock_alert(product, warehouse, current_stock):
    """Надсилає email-сповіщення адміністратору складу при падінні залишку нижче min_stock_level."""
    recipient = getattr(settings, "WAREHOUSE_ADMIN_EMAIL", "admin@inventory.local")
    subject = f"[LOW STOCK ALERT] {product.sku} ({product.name}) на складі '{warehouse.name}'"
    message = (
        f"Увага! Залишок товару впав нижче мінімального порогу.\n"
        f"Товар: {product.name} (SKU: {product.sku})\n"
        f"Склад: {warehouse.name} ({warehouse.address})\n"
        f"Поточний залишок: {current_stock}\n"
        f"Мінімально допустимий залишок (min_stock_level): {product.min_stock_level}\n"
    )
    send_mail(
        subject=subject,
        message=message,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@inventory.local"),
        recipient_list=[recipient],
        fail_silently=False,
    )


@transaction.atomic
def create_stock_transaction(validated_data, user):
    """Валідує, створює транзакцію, оновлює кеш звіту та надсилає Low Stock Alert."""
    check_and_increment_rate_limit(user.id if user and user.is_authenticated else None)

    product = validated_data["product"]
    tx_type = validated_data["transaction_type"]
    quantity = validated_data["quantity"]
    source = validated_data.get("source_warehouse")
    target = validated_data.get("target_warehouse")

    if quantity <= 0:
        raise ValidationError({"quantity": "Кількість повинна бути більшою за 0."})

    # Перевірка обов'язкових складів за типом транзакції
    if tx_type == StockTransaction.TX_IN:
        if not target:
            raise ValidationError({"target_warehouse": "Для транзакції IN обов'язково вказати склад-отримувач."})
    elif tx_type == StockTransaction.TX_OUT:
        if not source:
            raise ValidationError({"source_warehouse": "Для транзакції OUT обов'язково вказати склад-відправник."})
    elif tx_type == StockTransaction.TX_TRANSFER:
        if not source or not target:
            raise ValidationError({
                "non_field_errors": ["Для транзакції TRANSFER обов'язково вказати склад-відправник і склад-отримувач."]
            })
        if source.id == target.id:
            raise ValidationError({"target_warehouse": "Склад-отримувач не може збігатися зі складом-відправником."})
    else:
        raise ValidationError({"transaction_type": "Невідомий тип транзакції."})

    # Перевірка наявності достатнього залишку на складі-відправнику для OUT та TRANSFER
    if tx_type in (StockTransaction.TX_OUT, StockTransaction.TX_TRANSFER):
        available = get_product_stock_on_warehouse(product.id, source.id)
        if available < quantity:
            raise ValidationError({
                "quantity": f"Недостатньо товару на складі '{source.name}'. Доступно: {available}, запитано: {quantity}."
            })

    tx = StockTransaction.objects.create(
        product=product,
        transaction_type=tx_type,
        quantity=quantity,
        source_warehouse=source,
        target_warehouse=target,
        created_by=user if user and user.is_authenticated else None,
    )

    # Інвалідація кешу звіту у Redis
    invalidate_summary_cache()

    # Low Stock Alert при відвантаженні (OUT)
    if tx_type == StockTransaction.TX_OUT and source is not None:
        new_stock = get_product_stock_on_warehouse(product.id, source.id)
        if new_stock < product.min_stock_level:
            send_low_stock_alert(product, source, new_stock)

    return tx