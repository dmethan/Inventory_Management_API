"""Маршрути HTML-сторінок та REST API для модуля inventory."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from inventory import views

router = DefaultRouter()
router.register(r"warehouses", views.WarehouseViewSet, basename="warehouse")
router.register(r"products", views.ProductViewSet, basename="product")

urlpatterns = [
    # HTML-сторінки
    path("", views.landing_page, name="landing"),
    path("login/", views.login_page, name="login"),
    path("register/", views.register_page, name="register"),
    path("demo-login/<str:username>/", views.quick_demo_login, name="demo_login"),
    path("logout/", views.logout_page, name="logout"),
    path("warehouses/", views.warehouses_page, name="warehouses_ui"),
    path("products/", views.products_page, name="products_ui"),
    path("transactions/", views.transactions_page, name="transactions_ui"),
    path("reports/", views.reports_page, name="reports_ui"),

    # REST API ендпоінти
    path("api/auth/register/", views.api_register, name="api_register"),
    path("api/auth/login/", views.api_login, name="api_login"),
    path("api/auth/logout/", views.api_logout, name="api_logout"),
    path("api/auth/session/", views.api_session_status, name="api_session"),
    path("api/", include(router.urls)),
    path("api/transactions/", views.StockTransactionListCreateView.as_view(), name="api_transactions"),
    path("api/reports/summary/", views.api_summary_report, name="api_summary_report"),
    path("api/reports/export/json/", views.api_export_stock_json, name="api_export_json"),
    path("api/reports/export/csv/", views.api_export_stock_csv, name="api_export_csv"),
]