# Inventory Management API

REST API та веб-інтерфейс для системи управління складськими запасами на базі **Django**, **Django REST Framework**, **PostgreSQL**, **Redis** та **Pandas**.

Проєкт розгортається та запускається однією командою через **Docker Compose** з автоматичним створенням бази даних, застосуванням міграцій та наповненням тестових даних.
![Intro](images/img.png)
![Warehouses](images/img_1.png)
![Report_warehouses](images/img_2.png)
![Goods_moovment](images/img_3.png)
![Goods_soting](images/img_4.png)
![Reg_Auth](images/img_5.png)


---

## Архітектура та стек технологій

- **Backend:** Python 3.12, Django 5.1.15, Django REST Framework 3.15.2
- **База даних:** PostgreSQL 16 (зберігання сутностей, історії руху та ORM-агрегації)
- **Кешування та Rate Limiting:** Redis 7 (`django-redis`)
- **Фільтрація та пошук:** `django-filter`, DRF `SearchFilter`, DRF `OrderingFilter`, `PageNumberPagination`
- **Експорт звітів:** `pandas` (формування JSON та CSV)
- **Аутентифікація:** стандартна сесійна аутентифікація Django (`Session + Cookies`, без JWT) + скидання пароля через email
- **Контейнеризація:** `Docker` та `Docker Compose` (`db`, `redis`, `web`)

### Структура проєкту

```text
.
├── .dockerignore
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── entrypoint.sh
├── manage.py
├── requirements.txt
├── config/
│   ├── __init__.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── inventory/
│   ├── __init__.py
│   ├── filters.py
│   ├── models.py
│   ├── serializers.py
│   ├── services.py
│   ├── tests.py
│   ├── urls.py
│   ├── views.py
│   └── migrations/
│       ├── __init__.py
│       └── 0001_initial.py
├── static/
│   ├── css/
│   │   └── app.css
│   └── js/
│       └── app.js
└── templates/
    ├── base.html
    ├── landing.html
    ├── auth_login.html
    ├── auth_register.html
    ├── password_reset.html
    ├── warehouses.html
    ├── products.html
    ├── transactions.html
    └── reports.html
```

---

## Швидкий запуск через Docker Compose

1. Переконайтеся, що запущено Docker Desktop або Docker Engine.
2. У кореневій директорії проєкту виконайте:

```bash
docker compose up --build
```

Під час запуску `entrypoint.sh` автоматично:

1. Очікує готовності PostgreSQL.
2. Застосовує міграції (`makemigrations` / `migrate`).
3. Створює тестові дані та виводить їх у консоль (першими — користувачів та адміністратора, далі — склади, товари та початкові транзакції).
4. Запускає веб-сервер за адресою **http://localhost:8000**.

---

## Тестові облікові дані

Створюються автоматично при старті.

| Роль | Логін (username) | Пароль | Email |
|--------|--------|--------|--------|
| Admin / Superuser | `admin` | `Admin12345!` | `admin@inventory.local` |
| Staff | `manager_kyiv` | `Staff12345!` | `manager.kyiv@inventory.local` |
| Employee | `worker_lviv` | `Worker12345!` | `worker.lviv@inventory.local` |

---

# Реалізований функціонал

## 1. Аутентифікація та керування обліковими записами

- Реєстрація, вхід і вихід через стандартну сесію Django та Cookies.
- Скидання пароля через email (`EMAIL_BACKEND = django.core.mail.backends.console.EmailBackend`) — листи виводяться у логи контейнера `web`.
- Титульна сторінка (`/`) з переходом на вхід, реєстрацію та швидким входом у тестовий акаунт.

---

## 2. Склади (`Warehouses`) та Товари (`Products`)

- Повний CRUD для складів (`name`, `address`).
- Повний CRUD для товарів (`sku`, `name`, `description`, `base_price`, `min_stock_level`).
- **Soft Delete** для товарів (`is_deleted`, `deleted_at` через кастомний `ActiveProductManager` та `soft_delete()`):
  - видалені товари приховуються зі списку активних товарів;
  - зберігаються в БД через `Product.all_objects`;
  - історія транзакцій не втрачається.

---

## 3. Рух товарів (`StockTransaction`) та валідація

Підтримуються три типи операцій:

- `IN` — надходження на склад (`target_warehouse` обов'язковий).
- `OUT` — відвантаження зі складу (`source_warehouse` обов'язковий).
- `TRANSFER` — переміщення між складами:
  - `source_warehouse` та `target_warehouse` обов'язкові;
  - не можуть збігатися.

Додатково реалізовано:

- Заборону створення `OUT` або `TRANSFER`, якщо поточний залишок товару на складі-відправнику менший за запитувану кількість.

---

## 4. Динамічний розрахунок залишків та вартості (Django ORM)

- Поточні залишки не зберігаються як статичне поле в БД.
- Розрахунок виконується динамічно за історією транзакцій через ORM-агрегації (`Sum`, `Case`, `When`, `Coalesce`, `ExpressionWrapper`).

Для кожного товару:

- `total_stock`
- `total_value = total_stock * base_price`

Для складу (`GET /api/warehouses/<id>/`):

- залишок кожного товару;
- вартість кожного товару;
- сумарна вартість складу.

---

## 5. Rate Limiting (Redis)

- Максимум **50 транзакцій на хвилину** на одного співробітника.
- Ключ Redis:

```text
ratelimit:tx:user:<user_id>
```

- TTL: 60 секунд.
- При перевищенні повертається `403 Forbidden`.

---

## 6. Кешування звітів (Redis) та експорт (Pandas)

- Загальний звіт по всіх складах (`GET /api/reports/summary/`) кешується в Redis.
- Ключ кешу:

```text
inventory:summary_report:v1
```

- TTL: 300 секунд.
- При створенні транзакції кеш автоматично очищується через `invalidate_summary_cache()`.
- Експорт залишків реалізовано через `pandas.DataFrame`.
- Підтримуються формати:
  - JSON
  - CSV

---

## 7. Пошук, фільтрація, сортування та пагінація

### Пошук

```http
?search=...
```

Пошук товарів за назвою або SKU.

### Сортування

```http
?ordering=total_stock
?ordering=-total_stock
?ordering=base_price
?ordering=-base_price
```

### Фільтрація транзакцій

```http
?transaction_type=IN|OUT|TRANSFER
?warehouse=<id>
?date_from=...
&date_to=...
```

### Пагінація

```python
PAGE_SIZE = 10
```

---

## 8. Додатковий функціонал

### Low Stock Alerts

Після транзакції `OUT`, якщо залишок товару на складі-відправнику стає меншим за `min_stock_level`, система автоматично надсилає email-сповіщення адміністратору складу (`WAREHOUSE_ADMIN_EMAIL`).

### Веб-інтерфейс

Для кожного розділу створено окремі HTML-сторінки:

- `landing.html`
- `auth_login.html`
- `auth_register.html`
- `password_reset.html`
- `warehouses.html`
- `products.html`
- `transactions.html`
- `reports.html`

Клієнтська логіка реалізована в:

```text
static/js/app.js
```

Стилі:

```text
static/css/app.css
```

---

# Довідник API та веб-ендпоінтів

## Веб-сторінки (HTML)

| Метод | Шлях | Опис |
|---------|---------|---------|
| `GET` | `/` | Титульна сторінка (вхід, реєстрація, швидкий вхід) |
| `GET`, `POST` | `/login/` | Сторінка входу співробітника |
| `GET`, `POST` | `/register/` | Сторінка реєстрації співробітника |
| `GET` | `/demo-login/<username>/` | Швидкий вхід під тестовим акаунтом |
| `GET` | `/logout/` | Вихід із сесії |
| `GET`, `POST` | `/password-reset/` | Скидання пароля через email |
| `GET` | `/warehouses/` | Інтерфейс керування складами та залишками |
| `GET` | `/products/` | Інтерфейс керування товарами |
| `GET` | `/transactions/` | Інтерфейс створення та фільтрації транзакцій |
| `GET` | `/reports/` | Інтерфейс звітів та експорту JSON/CSV |

---

## REST API (`/api/...`)

| Метод | Ендпоінт | Опис |
|---------|---------|---------|
| `POST` | `/api/auth/register/` | Реєстрація користувача та відкриття сесії |
| `POST` | `/api/auth/login/` | Вхід через `username` і `password` |
| `POST` | `/api/auth/logout/` | Завершення поточної сесії |
| `GET` | `/api/auth/session/` | Перевірка статусу сесії |
| `GET`, `POST` | `/api/warehouses/` | Список складів / створення складу |
| `GET`, `PUT`, `PATCH`, `DELETE` | `/api/warehouses/<id>/` | Деталі складу, оновлення, видалення |
| `GET`, `POST` | `/api/products/` | Список товарів / створення товару |
| `GET`, `PUT`, `PATCH`, `DELETE` | `/api/products/<id>/` | Деталі товару / Soft Delete |
| `GET`, `POST` | `/api/transactions/` | Список транзакцій / створення транзакції |
| `GET` | `/api/reports/summary/` | Загальний звіт по складах (`cached: true/false`) |
| `GET` | `/api/reports/export/json/` | Експорт у JSON (`stock_report.json`) |
| `GET` | `/api/reports/export/csv/` | Експорт у CSV (`stock_report.csv`) |

---

# Запуск тестів

Для запуску автоматичних API-тестів у запущеному контейнері виконайте:

```bash
docker compose exec web python manage.py test
```

Тести покривають такі сценарії:

- `IN` / `OUT` / `TRANSFER`
- заборона списання понад наявний залишок;
- динамічний розрахунок залишків і вартості;
- `Low Stock Alerts`;
- `Soft Delete`;
- інвалідація Redis-кешу звіту;
- експорт у JSON та CSV;
- Rate Limiting (50 транзакцій за хвилину).