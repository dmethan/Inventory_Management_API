"""API-тести основного та додаткового функціоналу Inventory Management API."""
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from inventory.models import Product, StockTransaction, Warehouse

User = get_user_model()


class InventoryAPITests(TestCase):
    """Комплекс тестів для аутентифікації, складів, товарів, транзакцій, кешу та експорту."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="tester",
            email="tester@inventory.local",
            password="Password123!",
        )
        self.client.login(username="tester", password="Password123!")

        self.wh_a = Warehouse.objects.create(name="Склад А", address="Київ, вул. Тестова, 1")
        self.wh_b = Warehouse.objects.create(name="Склад Б", address="Львів, вул. Тестова, 2")

        self.prod = Product.objects.create(
            sku="SKU-TEST-1",
            name="Тестовий Товар",
            description="Опис товару",
            base_price=Decimal("100.00"),
            min_stock_level=5,
        )

    def test_in_out_transfer_and_dynamic_stock(self):
        """Перевіряє IN, TRANSFER, OUT, заборону від'ємного залишку та динамічний розрахунок."""
        # 1. Надходження 10 од. на Склад А
        res_in = self.client.post(
            "/api/transactions/",
            {"product": self.prod.id, "transaction_type": "IN", "quantity": 10, "target_warehouse": self.wh_a.id},
            format="json",
        )
        self.assertEqual(res_in.status_code, status.HTTP_201_CREATED)

        # 2. Спроба відвантажити 15 од. зі Складу А (має бути помилка 400)
        res_bad_out = self.client.post(
            "/api/transactions/",
            {"product": self.prod.id, "transaction_type": "OUT", "quantity": 15, "source_warehouse": self.wh_a.id},
            format="json",
        )
        self.assertEqual(res_bad_out.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Переміщення 4 од. зі Складу А на Склад Б
        res_tr = self.client.post(
            "/api/transactions/",
            {
                "product": self.prod.id,
                "transaction_type": "TRANSFER",
                "quantity": 4,
                "source_warehouse": self.wh_a.id,
                "target_warehouse": self.wh_b.id,
            },
            format="json",
        )
        self.assertEqual(res_tr.status_code, status.HTTP_201_CREATED)

        # Перевірка залишків через детальний ендпоінт складу
        wh_a_detail = self.client.get(f"/api/warehouses/{self.wh_a.id}/")
        self.assertEqual(wh_a_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(wh_a_detail.data["items"][0]["stock"], 6)
        self.assertEqual(wh_a_detail.data["total_value"], "600.00")

        wh_b_detail = self.client.get(f"/api/warehouses/{self.wh_b.id}/")
        self.assertEqual(wh_b_detail.data["items"][0]["stock"], 4)
        self.assertEqual(wh_b_detail.data["total_value"], "400.00")

    def test_low_stock_alert_on_out(self):
        """Перевіряє відправку email-сповіщення при падінні залишку нижче min_stock_level."""
        self.client.post(
            "/api/transactions/",
            {"product": self.prod.id, "transaction_type": "IN", "quantity": 7, "target_warehouse": self.wh_a.id},
            format="json",
        )
        mail.outbox.clear()

        # Відвантажуємо 3 од. -> залишок стане 4 (< min_stock_level=5)
        res = self.client.post(
            "/api/transactions/",
            {"product": self.prod.id, "transaction_type": "OUT", "quantity": 3, "source_warehouse": self.wh_a.id},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("LOW STOCK ALERT", mail.outbox[0].subject)

    def test_soft_delete_product(self):
        """Перевіряє Soft Delete товару та збереження його історії транзакцій."""
        StockTransaction.objects.create(
            product=self.prod,
            transaction_type="IN",
            quantity=5,
            target_warehouse=self.wh_a.id and self.wh_a,
            created_by=self.user,
        )
        res_del = self.client.delete(f"/api/products/{self.prod.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)

        # У звичайному списку активних товарів його немає
        res_list = self.client.get("/api/products/")
        self.assertEqual(res_list.data["count"], 0)

        # У базі через all_objects запис і транзакції збережено
        self.assertTrue(Product.all_objects.filter(id=self.prod.id, is_deleted=True).exists())
        self.assertEqual(StockTransaction.objects.filter(product_id=self.prod.id).count(), 1)

    def test_summary_cache_invalidation_and_exports(self):
        """Перевіряє Redis-кеш загального звіту, його скидання після транзакції та експорт CSV/JSON."""
        self.client.post(
            "/api/transactions/",
            {"product": self.prod.id, "transaction_type": "IN", "quantity": 2, "target_warehouse": self.wh_a.id},
            format="json",
        )
        r1 = self.client.get("/api/reports/summary/")
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        self.assertFalse(r1.data["cached"])

        r2 = self.client.get("/api/reports/summary/")
        self.assertTrue(r2.data["cached"])

        # Нова транзакція має скинути кеш
        self.client.post(
            "/api/transactions/",
            {"product": self.prod.id, "transaction_type": "IN", "quantity": 1, "target_warehouse": self.wh_a.id},
            format="json",
        )
        r3 = self.client.get("/api/reports/summary/")
        self.assertFalse(r3.data["cached"])

        # Експорт JSON та CSV
        res_json = self.client.get("/api/reports/export/json/")
        self.assertEqual(res_json.status_code, status.HTTP_200_OK)
        self.assertIn("SKU-TEST-1", res_json.content.decode("utf-8"))

        res_csv = self.client.get("/api/reports/export/csv/")
        self.assertEqual(res_csv.status_code, status.HTTP_200_OK)
        self.assertIn("total_stock", res_csv.content.decode("utf-8"))

    def test_rate_limit_50_per_minute(self):
        """Перевіряє ліміт 50 транзакцій на хвилину для одного користувача через Redis."""
        self.client.post(
            "/api/transactions/",
            {"product": self.prod.id, "transaction_type": "IN", "quantity": 500, "target_warehouse": self.wh_a.id},
            format="json",
        )
        statuses = []
        for _ in range(52):
            resp = self.client.post(
                "/api/transactions/",
                {"product": self.prod.id, "transaction_type": "OUT", "quantity": 1, "source_warehouse": self.wh_a.id},
                format="json",
            )
            statuses.append(resp.status_code)
        # Перші 49 запитів після стартового IN = 50-й лімітний запит -> далі 403 Forbidden
        self.assertIn(status.HTTP_403_FORBIDDEN, statuses)