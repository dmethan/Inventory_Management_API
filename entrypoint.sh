#!/usr/bin/env sh
set -e

echo "=========================================="
echo " Запуск Inventory Management API..."
echo "=========================================="

# Очікування готовності PostgreSQL
echo "[INIT] Перевірка з'єднання з PostgreSQL..."
python - << 'EOF'
import os, time, psycopg2

dbname = os.environ.get("DB_NAME", "inventory_db")
user = os.environ.get("DB_USER", "inventory_user")
password = os.environ.get("DB_PASSWORD", "inventory_pass")
host = os.environ.get("DB_HOST", "db")
port = int(os.environ.get("DB_PORT", "5432"))

for attempt in range(1, 31):
    try:
        conn = psycopg2.connect(dbname=dbname, user=user, password=password, host=host, port=port)
        conn.close()
        print(f"[INIT] PostgreSQL доступний (спроба {attempt}).")
        break
    except Exception as exc:
        print(f"[INIT] Очікування PostgreSQL ({attempt}/30): {exc}")
        time.sleep(1)
EOF

# Застосування міграцій (створення таблиць)
echo "[INIT] Застосування міграцій бази даних..."
python manage.py makemigrations --noinput || true
python manage.py migrate --noinput

# Створення тестових даних та вивід їх у консоль (першими - користувачі та адмін)
echo "[SEED] Ініціалізація тестових даних..."
python - << 'EOF'
import os, django
from decimal import Decimal

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model
from django.utils import timezone
from inventory.models import Warehouse, Product, StockTransaction

User = get_user_model()

print("--- КОРИСТУВАЧІ ТА АДМІНІСТРАТОР ---")
admin_user, admin_created = User.objects.get_or_create(
    username="admin",
    defaults={
        "email": "admin@inventory.local",
        "is_staff": True,
        "is_superuser": True,
    }
)
if admin_created:
    admin_user.set_password("Admin12345!")
    admin_user.save()
print(f"ADMIN | username={admin_user.username} | password=Admin12345! | email={admin_user.email} | created={admin_created}")

staff1, s1_created = User.objects.get_or_create(
    username="manager_kyiv",
    defaults={
        "email": "manager.kyiv@inventory.local",
        "is_staff": True,
        "is_superuser": False,
    }
)
if s1_created:
    staff1.set_password("Staff12345!")
    staff1.save()
print(f"STAFF | username={staff1.username} | password=Staff12345! | email={staff1.email} | created={s1_created}")

staff2, s2_created = User.objects.get_or_create(
    username="worker_lviv",
    defaults={
        "email": "worker.lviv@inventory.local",
        "is_staff": False,
        "is_superuser": False,
    }
)
if s2_created:
    staff2.set_password("Worker12345!")
    staff2.save()
print(f"STAFF | username={staff2.username} | password=Worker12345! | email={staff2.email} | created={s2_created}")

print("--- СКЛАДИ ---")
wh_kyiv, wh1_created = Warehouse.objects.get_or_create(
    name="Центральний склад Київ",
    defaults={"address": "м. Київ, вул. Промислова, 12"}
)
print(f"WAREHOUSE | id={wh_kyiv.id} | name={wh_kyiv.name} | address={wh_kyiv.address} | created={wh1_created}")

wh_lviv, wh2_created = Warehouse.objects.get_or_create(
    name="Регіональний склад Львів",
    defaults={"address": "м. Львів, вул. Городоцька, 174"}
)
print(f"WAREHOUSE | id={wh_lviv.id} | name={wh_lviv.name} | address={wh_lviv.address} | created={wh2_created}")

print("--- ТОВАРИ ---")
products_seed = [
    ("SKU-LAP-001", "Ноутбук Pro 14", "Корпоративний ноутбук 16GB/512GB", Decimal("45000.00"), 5),
    ("SKU-MON-002", "Монітор 27 IPS", "Офісний монітор QHD 75Hz", Decimal("11500.00"), 8),
    ("SKU-KEY-003", "Клавіатура Механічна", "Бездротова клавіатура з підсвіткою", Decimal("3200.00"), 10),
    ("SKU-MOU-004", "Миша Ергономічна", "Бездротова оптична миша", Decimal("1400.00"), 12),
]

created_products = {}
for sku, name, desc, price, min_stock in products_seed:
    prod, p_created = Product.objects.get_or_create(
        sku=sku,
        defaults={
            "name": name,
            "description": desc,
            "base_price": price,
            "min_stock_level": min_stock,
        }
    )
    created_products[sku] = prod
    print(f"PRODUCT | id={prod.id} | sku={prod.sku} | name={prod.name} | price={prod.base_price} | min_stock={prod.min_stock_level} | created={p_created}")

print("--- ТРАНЗАКЦІЇ ---")
if StockTransaction.objects.count() == 0:
    tx_list = [
        (created_products["SKU-LAP-001"], StockTransaction.TX_IN, 20, None, wh_kyiv, staff1),
        (created_products["SKU-MON-002"], StockTransaction.TX_IN, 30, None, wh_kyiv, staff1),
        (created_products["SKU-KEY-003"], StockTransaction.TX_IN, 40, None, wh_kyiv, staff1),
        (created_products["SKU-MOU-004"], StockTransaction.TX_IN, 50, None, wh_kyiv, staff1),
        (created_products["SKU-LAP-001"], StockTransaction.TX_TRANSFER, 6, wh_kyiv, wh_lviv, admin_user),
        (created_products["SKU-MON-002"], StockTransaction.TX_TRANSFER, 10, wh_kyiv, wh_lviv, admin_user),
        (created_products["SKU-LAP-001"], StockTransaction.TX_OUT, 3, wh_lviv, None, staff2),
    ]
    for prod, tx_type, qty, src, dst, actor in tx_list:
        tx = StockTransaction.objects.create(
            product=prod,
            transaction_type=tx_type,
            quantity=qty,
            source_warehouse=src,
            target_warehouse=dst,
            created_by=actor,
            timestamp=timezone.now(),
        )
        print(f"TX | id={tx.id} | type={tx.transaction_type} | sku={prod.sku} | qty={tx.quantity} | from={src} | to={dst}")
else:
    print(f"TX | Вже існують транзакції у БД ({StockTransaction.objects.count()} шт.) — повторне наповнення пропущено.")
EOF

echo "=========================================="
echo " Сервіс доступний за адресою: http://localhost:8000"
echo " Титульна сторінка: http://localhost:8000/"
echo "=========================================="

exec "$@"