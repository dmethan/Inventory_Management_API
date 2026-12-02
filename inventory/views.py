"""Контролери (API та HTML-сторінки) для системи управління складськими запасами."""
import io
import json
from decimal import Decimal
import pandas as pd

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import generics, permissions, status, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from inventory.filters import StockTransactionFilter
from inventory.models import Product, StockTransaction, Warehouse
from inventory.serializers import (
    ProductSerializer,
    RegisterSerializer,
    StockTransactionSerializer,
    WarehouseSerializer,
)
from inventory.services import (
    create_stock_transaction,
    get_cached_summary_report,
    get_products_with_stock_queryset,
    get_warehouse_breakdown,
)

User = get_user_model()


# ==========================================
# HTML-СТОРІНКИ (ФРОНТЕНД / ІНТЕРФЕЙС)
# ==========================================

@ensure_csrf_cookie
def landing_page(request):
    """Титульна сторінка з вибором входу або реєстрації (та швидким входом)."""
    demo_users = list(User.objects.values("id", "username", "email", "is_staff", "is_superuser").order_by("id"))
    return render(request, "landing.html", {"demo_users": demo_users})


@ensure_csrf_cookie
def login_page(request):
    """Сторінка входу в акаунт співробітника (Session + Cookies)."""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next") or "/warehouses/"
            return redirect(next_url)
        return render(request, "auth_login.html", {"error": "Невірний логін або пароль.", "username": username})
    return render(request, "auth_login.html")


@ensure_csrf_cookie
def register_page(request):
    """Сторінка реєстрації нового співробітника."""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        if not username or not password:
            return render(request, "auth_register.html", {"error": "Заповніть логін та пароль."})
        if User.objects.filter(username=username).exists():
            return render(request, "auth_register.html", {"error": "Користувач із таким логіном уже існує."})
        user = User.objects.create_user(username=username, email=email, password=password)
        login(request, user)
        return redirect("/warehouses/")
    return render(request, "auth_register.html")


def quick_demo_login(request, username):
    """Миттєвий вхід під існуючим тестовим акаунтом в один клік."""
    user = get_object_or_404(User, username=username)
    login(request, user)
    return redirect("/warehouses/")


def logout_page(request):
    """Вихід із системи та очищення сесії."""
    logout(request)
    return redirect("/")


@login_required(login_url="/login/")
@ensure_csrf_cookie
def warehouses_page(request):
    """Сторінка управління складами та перегляду детальної інформації по складу."""
    return render(request, "warehouses.html")


@login_required(login_url="/login/")
@ensure_csrf_cookie
def products_page(request):
    """Сторінка управління товарами (CRUD, Soft Delete, пошук, сортування, залишки)."""
    return render(request, "products.html")


@login_required(login_url="/login/")
@ensure_csrf_cookie
def transactions_page(request):
    """Сторінка реєстрації та фільтрації транзакцій (IN / OUT / TRANSFER)."""
    return render(request, "transactions.html")


@login_required(login_url="/login/")
@ensure_csrf_cookie
def reports_page(request):
    """Сторінка загального звіту по складах (Redis-кеш) та експорту JSON/CSV."""
    return render(request, "reports.html")


# ==========================================
# REST API ЕНДПОІНТИ (SESSION + COOKIES)
# ==========================================

@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def api_register(request):
    """API реєстрації нового співробітника."""
    serializer = RegisterSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    login(request, user)
    return Response(
        {"id": user.id, "username": user.username, "email": user.email, "detail": "Реєстрація успішна."},
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def api_login(request):
    """API входу в систему через сесію та cookies."""
    username = request.data.get("username", "")
    password = request.data.get("password", "")
    user = authenticate(request, username=username, password=password)
    if user is None:
        return Response({"detail": "Невірні облікові дані."}, status=status.HTTP_400_BAD_REQUEST)
    login(request, user)
    return Response({"id": user.id, "username": user.username, "email": user.email, "detail": "Вхід виконано."})


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def api_logout(request):
    """API виходу з системи."""
    logout(request)
    return Response({"detail": "Вихід виконано."})


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def api_session_status(request):
    """Повертає статус поточної сесії користувача."""
    if request.user.is_authenticated:
        return Response({
            "authenticated": True,
            "user": {
                "id": request.user.id,
                "username": request.user.username,
                "email": request.user.email,
            },
        })
    return Response({"authenticated": False, "user": None})


class WarehouseViewSet(viewsets.ModelViewSet):
    """CRUD для складів та детальний розрахунок залишків і вартості на складі."""

    queryset = Warehouse.objects.all().order_by("id")
    serializer_class = WarehouseSerializer
    permission_classes = [permissions.IsAuthenticated]

    def retrieve(self, request, *args, **kwargs):
        """Повертає інформацію про склад та динамічні залишки товарів із їхньою вартістю."""
        warehouse = self.get_object()
        breakdown = get_warehouse_breakdown(warehouse)
        return Response(breakdown)


class ProductViewSet(viewsets.ModelViewSet):
    """CRUD для товарів із Soft Delete, пошуком (назва/SKU) та сортуванням."""

    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        """Формує QuerySet активних товарів із пошуком та сортуванням за залишком або ціною."""
        ordering = self.request.query_params.get("ordering")
        qs = get_products_with_stock_queryset(ordering=ordering)
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(sku__icontains=search))
        return qs

    def perform_destroy(self, instance):
        """Виконує Soft Delete замість фізичного видалення товару."""
        instance.soft_delete()


class StockTransactionListCreateView(generics.ListCreateAPIView):
    """Перегляд історії транзакцій з фільтрацією та створення нових транзакцій."""

    queryset = StockTransaction.objects.select_related(
        "product", "source_warehouse", "target_warehouse", "created_by"
    ).all()
    serializer_class = StockTransactionSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_class = StockTransactionFilter

    def perform_create(self, serializer):
        """Делегує створення та валідацію транзакції сервісному шару."""
        tx = create_stock_transaction(serializer.validated_data, self.request.user)
        serializer.instance = tx


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_summary_report(request):
    """Повертає загальний звіт по всіх складах із використанням Redis-кешу."""
    result = get_cached_summary_report()
    return Response({
        "cached": result["cached"],
        "report": result["data"],
    })


def _build_stock_rows():
    """Формує список товарів із динамічними залишками по всіх складах для експорту."""
    warehouses = list(Warehouse.objects.all().order_by("id"))
    rows = []
    for prod in Product.objects.all().order_by("id"):
        wh_stocks = {}
        total_stock = 0
        for wh in warehouses:
            from inventory.services import get_product_stock_on_warehouse
            qty = get_product_stock_on_warehouse(prod.id, wh.id)
            wh_stocks[f"stock_{wh.name}"] = qty
            total_stock += qty
        total_value = (Decimal(total_stock) * prod.base_price).quantize(Decimal("0.01"))
        row = {
            "sku": prod.sku,
            "name": prod.name,
            "base_price": float(prod.base_price),
            "min_stock_level": prod.min_stock_level,
            "total_stock": total_stock,
            "total_value": float(total_value),
        }
        row.update(wh_stocks)
        rows.append(row)
    return rows


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_export_stock_json(request):
    """Експортує звіт по залишках у форматі JSON через Pandas."""
    rows = _build_stock_rows()
    df = pd.DataFrame(rows)
    records = json.loads(df.to_json(orient="records", force_ascii=False)) if not df.empty else []
    response = HttpResponse(
        json.dumps(records, ensure_ascii=False, indent=2),
        content_type="application/json; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="stock_report.json"'
    return response


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_export_stock_csv(request):
    """Експортує звіт по залишках у форматі CSV через Pandas."""
    rows = _build_stock_rows()
    df = pd.DataFrame(rows)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    response = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="stock_report.csv"'
    return response