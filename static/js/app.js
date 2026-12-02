// Спільні функції роботи з CSRF та REST API для HTML-сторінок
function getCookie(name) {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) return parts.pop().split(";").shift();
  return "";
}

async function apiRequest(url, method = "GET", body = null) {
  const headers = { "Content-Type": "application/json" };
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    headers["X-CSRFToken"] = getCookie("csrftoken");
  }
  const opts = { method, headers, credentials: "same-origin" };
  if (body !== null) {
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (res.status === 204) return { ok: true, data: null };
  const data = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, data };
}

function showMsg(elId, text, isError = false) {
  const el = document.getElementById(elId);
  if (!el) return;
  el.textContent = text;
  el.style.color = isError ? "#dc2626" : "#166534";
}

// --- Сторінка складів ---
async function initWarehousesPage() {
  const form = document.getElementById("warehouse-create-form");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("wh-name").value.trim();
    const address = document.getElementById("wh-address").value.trim();
    const res = await apiRequest("/api/warehouses/", "POST", { name, address });
    if (res.ok) {
      showMsg("wh-message", "Склад створено.");
      form.reset();
      loadWarehouses();
    } else {
      showMsg("wh-message", JSON.stringify(res.data), true);
    }
  });
  loadWarehouses();
}

async function loadWarehouses() {
  const tbody = document.querySelector("#warehouses-table tbody");
  const res = await apiRequest("/api/warehouses/");
  tbody.innerHTML = "";
  const items = res.data.results || res.data || [];
  for (const wh of items) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${wh.id}</td>
      <td>${wh.name}</td>
      <td>${wh.address}</td>
      <td>
        <button class="btn btn-secondary btn-sm" onclick="viewWarehouseBreakdown(${wh.id})">Залишки</button>
        <button class="btn btn-danger btn-sm" onclick="deleteWarehouse(${wh.id})">Видалити</button>
      </td>
    `;
    tbody.appendChild(tr);
  }
}

async function viewWarehouseBreakdown(id) {
  const res = await apiRequest(`/api/warehouses/${id}/`);
  if (!res.ok) return;
  const card = document.getElementById("warehouse-detail-card");
  card.style.display = "block";
  document.getElementById("wh-detail-title").textContent = `Склад: ${res.data.warehouse_name}`;
  document.getElementById("wh-detail-meta").textContent =
    `Адреса: ${res.data.warehouse_address} | Загальна вартість товарів на складі: ${res.data.total_value}`;
  const tbody = document.querySelector("#warehouse-items-table tbody");
  tbody.innerHTML = "";
  for (const item of res.data.items || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${item.sku}</td>
      <td>${item.name}</td>
      <td>${item.base_price}</td>
      <td>${item.stock}</td>
      <td>${item.total_value}</td>
    `;
    tbody.appendChild(tr);
  }
}

async function deleteWarehouse(id) {
  const res = await apiRequest(`/api/warehouses/${id}/`, "DELETE");
  if (res.ok) {
    showMsg("wh-message", "Склад видалено.");
    loadWarehouses();
  } else {
    showMsg("wh-message", "Неможливо видалити склад, якщо за ним закріплені транзакції.", true);
  }
}

// --- Сторінка товарів ---
let currentProductsUrl = "/api/products/";

async function initProductsPage() {
  document.getElementById("product-create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      sku: document.getElementById("prod-sku").value.trim(),
      name: document.getElementById("prod-name").value.trim(),
      base_price: document.getElementById("prod-price").value,
      min_stock_level: Number(document.getElementById("prod-min-stock").value),
      description: document.getElementById("prod-desc").value.trim(),
    };
    const res = await apiRequest("/api/products/", "POST", payload);
    if (res.ok) {
      showMsg("prod-message", "Товар додано.");
      e.target.reset();
      loadProducts(currentProductsUrl);
    } else {
      showMsg("prod-message", JSON.stringify(res.data), true);
    }
  });

  document.getElementById("prod-apply-btn").addEventListener("click", () => {
    const q = document.getElementById("prod-search").value.trim();
    const ord = document.getElementById("prod-ordering").value;
    const params = new URLSearchParams();
    if (q) params.set("search", q);
    if (ord) params.set("ordering", ord);
    currentProductsUrl = `/api/products/?${params.toString()}`;
    loadProducts(currentProductsUrl);
  });

  loadProducts(currentProductsUrl);
}

async function loadProducts(url) {
  const tbody = document.querySelector("#products-table tbody");
  const res = await apiRequest(url);
  tbody.innerHTML = "";
  const items = res.data.results || res.data || [];
  for (const p of items) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${p.sku}</td>
      <td>${p.name}</td>
      <td>${p.base_price}</td>
      <td>${p.min_stock_level}</td>
      <td>${p.total_stock ?? 0}</td>
      <td>${p.total_value ?? "0.00"}</td>
      <td>
        <button class="btn btn-danger btn-sm" onclick="softDeleteProduct(${p.id})">Soft Delete</button>
      </td>
    `;
    tbody.appendChild(tr);
  }
  const pag = document.getElementById("products-pagination");
  pag.innerHTML = "";
  if (res.data.previous) {
    pag.innerHTML += `<button class="btn btn-secondary btn-sm" onclick="loadProducts('${res.data.previous}')">Попередня</button>`;
  }
  if (res.data.next) {
    pag.innerHTML += `<button class="btn btn-secondary btn-sm" onclick="loadProducts('${res.data.next}')">Наступна</button>`;
  }
}

async function softDeleteProduct(id) {
  const res = await apiRequest(`/api/products/${id}/`, "DELETE");
  if (res.ok) {
    showMsg("prod-message", "Товар приховано через Soft Delete (історія транзакцій збережена).");
    loadProducts(currentProductsUrl);
  }
}

// --- Сторінка транзакцій ---
async function initTransactionsPage() {
  await fillTransactionSelects();

  document.getElementById("tx-create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const txType = document.getElementById("tx-type").value;
    const srcVal = document.getElementById("tx-source").value;
    const dstVal = document.getElementById("tx-target").value;
    const payload = {
      product: Number(document.getElementById("tx-product").value),
      transaction_type: txType,
      quantity: Number(document.getElementById("tx-qty").value),
      source_warehouse: srcVal ? Number(srcVal) : null,
      target_warehouse: dstVal ? Number(dstVal) : null,
    };
    const res = await apiRequest("/api/transactions/", "POST", payload);
    if (res.ok) {
      showMsg("tx-message", "Транзакцію зафіксовано.");
      loadTransactions("/api/transactions/");
    } else {
      showMsg("tx-message", JSON.stringify(res.data), true);
    }
  });

  document.getElementById("filter-apply-btn").addEventListener("click", () => {
    const params = new URLSearchParams();
    const t = document.getElementById("filter-type").value;
    const w = document.getElementById("filter-warehouse").value;
    const df = document.getElementById("filter-date-from").value;
    const dt = document.getElementById("filter-date-to").value;
    if (t) params.set("transaction_type", t);
    if (w) params.set("warehouse", w);
    if (df) params.set("date_from", new Date(df).toISOString());
    if (dt) params.set("date_to", new Date(dt).toISOString());
    loadTransactions(`/api/transactions/?${params.toString()}`);
  });

  loadTransactions("/api/transactions/");
}

async function fillTransactionSelects() {
  const prodsRes = await apiRequest("/api/products/");
  const whRes = await apiRequest("/api/warehouses/");
  const products = prodsRes.data.results || prodsRes.data || [];
  const warehouses = whRes.data.results || whRes.data || [];

  const prodSel = document.getElementById("tx-product");
  prodSel.innerHTML = products.map((p) => `<option value="${p.id}">${p.sku} — ${p.name}</option>`).join("");

  const srcSel = document.getElementById("tx-source");
  const dstSel = document.getElementById("tx-target");
  const fltWh = document.getElementById("filter-warehouse");

  const whOptions = warehouses.map((w) => `<option value="${w.id}">${w.name}</option>`).join("");
  srcSel.innerHTML = `<option value="">Склад-відправник (для OUT/TRANSFER)</option>` + whOptions;
  dstSel.innerHTML = `<option value="">Склад-отримувач (для IN/TRANSFER)</option>` + whOptions;
  fltWh.innerHTML = `<option value="">Усі склади</option>` + whOptions;
}

async function loadTransactions(url) {
  const tbody = document.querySelector("#transactions-table tbody");
  const res = await apiRequest(url);
  tbody.innerHTML = "";
  const items = res.data.results || res.data || [];
  for (const tx of items) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${tx.id}</td>
      <td>${new Date(tx.timestamp).toLocaleString("uk-UA")}</td>
      <td><strong>${tx.transaction_type}</strong></td>
      <td>${tx.product_sku || tx.product} (${tx.product_name || ""})</td>
      <td>${tx.quantity}</td>
      <td>${tx.source_warehouse_name || "—"}</td>
      <td>${tx.target_warehouse_name || "—"}</td>
      <td>${tx.created_by_username || "—"}</td>
    `;
    tbody.appendChild(tr);
  }
}

// --- Сторінка звітів ---
async function initReportsPage() {
  document.getElementById("refresh-report-btn").addEventListener("click", loadSummaryReport);
  loadSummaryReport();
}

async function loadSummaryReport() {
  const res = await apiRequest("/api/reports/summary/");
  if (!res.ok) return;
  showMsg(
    "cache-status",
    res.data.cached ? "Дані отримано з Redis-кешу (CACHE HIT)." : "Звіт сформовано з БД та закешовано в Redis (CACHE MISS)."
  );
  const tbody = document.querySelector("#summary-report-table tbody");
  tbody.innerHTML = "";
  const rep = res.data.report;
  for (const row of rep.warehouses || []) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${row.warehouse_id}</td>
      <td>${row.warehouse_name}</td>
      <td>${row.warehouse_address}</td>
      <td>${row.products_count}</td>
      <td>${row.total_value}</td>
    `;
    tbody.appendChild(tr);
  }
  document.getElementById("grand-total-label").textContent =
    `Сумарна вартість усіх товарів на всіх складах: ${rep.grand_total_value}`;
}