#!/usr/bin/env python3
"""Generate a realistic sample SQLite retail database for exploring Tabula.

Creates ``examples/sample_store.sqlite`` with:
- Relational tables: ``customers``, ``categories``, ``products``, ``sales``, ``sale_items``
- Edge-case tables: ``app_settings`` (WITHOUT ROWID) and ``audit_log`` (no explicit PK, uses _rowid_)
- Indexes, Foreign Keys (with ON DELETE rules), Views, and Triggers
- Deterministic fictional sample records ideal for browsing, filtering, staging, and SQL queries.

Usage:
    python3 examples/create_sample_db.py
    python3 examples/create_sample_db.py --output /path/to/custom.sqlite
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

DEFAULT_OUTPUT = Path(__file__).resolve().parent / "sample_store.sqlite"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL
);

CREATE TABLE customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    city TEXT NOT NULL,
    country TEXT NOT NULL,
    tier TEXT NOT NULL DEFAULT 'standard' CHECK (tier IN ('standard', 'silver', 'gold', 'enterprise')),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    stock_qty INTEGER NOT NULL DEFAULT 0 CHECK (stock_qty >= 0),
    active INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (category_id) REFERENCES categories(id) ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    sale_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('pending', 'paid', 'shipped', 'completed', 'cancelled')),
    payment_method TEXT NOT NULL CHECK (payment_method IN ('card', 'bank_transfer', 'paypal', 'cash')),
    total_amount REAL NOT NULL DEFAULT 0.0,
    notes TEXT,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE sale_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    discount_pct REAL NOT NULL DEFAULT 0.0 CHECK (discount_pct >= 0 AND discount_pct <= 100),
    FOREIGN KEY (sale_id) REFERENCES sales(id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT
);

-- Showcases WITHOUT ROWID table inspection and PK-based staging
CREATE TABLE app_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL,
    updated_at TEXT NOT NULL
) WITHOUT ROWID;

-- Showcases a table without explicit PRIMARY KEY (Tabula falls back to _rowid_ with a warning)
CREATE TABLE audit_log (
    event_time TEXT NOT NULL,
    entity TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL
);

CREATE INDEX idx_customers_country_tier ON customers(country, tier);
CREATE INDEX idx_products_category_active ON products(category_id, active);
CREATE INDEX idx_sales_customer_date ON sales(customer_id, sale_date);
CREATE INDEX idx_sale_items_sale_id ON sale_items(sale_id);
CREATE INDEX idx_sale_items_product_id ON sale_items(product_id);

CREATE VIEW v_sales_summary AS
SELECT
    s.id AS sale_id,
    s.sale_date,
    c.full_name AS customer_name,
    c.city,
    c.tier AS customer_tier,
    s.status,
    s.payment_method,
    COUNT(si.id) AS line_items,
    COALESCE(SUM(si.quantity), 0) AS total_units,
    ROUND(s.total_amount, 2) AS total_amount
FROM sales s
JOIN customers c ON c.id = s.customer_id
LEFT JOIN sale_items si ON si.sale_id = s.id
GROUP BY s.id;

CREATE VIEW v_product_revenue AS
SELECT
    p.id AS product_id,
    p.sku,
    p.name AS product_name,
    cat.name AS category,
    p.unit_price AS list_price,
    p.stock_qty,
    COALESCE(SUM(si.quantity), 0) AS units_sold,
    ROUND(COALESCE(SUM(si.quantity * si.unit_price * (1.0 - si.discount_pct / 100.0)), 0.0), 2) AS net_revenue
FROM products p
JOIN categories cat ON cat.id = p.category_id
LEFT JOIN sale_items si ON si.product_id = p.id
LEFT JOIN sales s ON s.id = si.sale_id AND s.status != 'cancelled'
GROUP BY p.id;

CREATE TRIGGER trg_products_price_audit
AFTER UPDATE OF unit_price ON products
WHEN OLD.unit_price != NEW.unit_price
BEGIN
    INSERT INTO audit_log (event_time, entity, action, details)
    VALUES (
        datetime('now'),
        'products',
        'PRICE_CHANGE',
        'SKU ' || NEW.sku || ': ' || OLD.unit_price || ' -> ' || NEW.unit_price
    );
END;

CREATE TRIGGER trg_sales_status_audit
AFTER UPDATE OF status ON sales
WHEN OLD.status != NEW.status
BEGIN
    INSERT INTO audit_log (event_time, entity, action, details)
    VALUES (
        datetime('now'),
        'sales',
        'STATUS_CHANGE',
        'Sale #' || NEW.id || ': ' || OLD.status || ' -> ' || NEW.status
    );
END;
"""

CATEGORIES = [
    ("Electronics", "Laptops, monitors, keyboards, and workstation gear"),
    ("Audio", "Headphones, microphones, and studio speakers"),
    ("Books", "Software engineering, databases, and systems books"),
    ("Office", "Ergonomic chairs, desks, lighting, and accessories"),
    ("Networking", "Routers, switches, cables, and Wi-Fi access points"),
    ("Storage", "NVMe SSDs, NAS drives, and backup enclosures"),
]

CUSTOMERS = [
    ("Giulia Rossi", "giulia.rossi@example.it", "Milano", "Italy", "gold", 1, "2025-01-12"),
    ("Marco Bianchi", "marco.bianchi@example.it", "Roma", "Italy", "silver", 1, "2025-01-25"),
    ("Elena Conti", "elena.conti@example.it", "Torino", "Italy", "enterprise", 1, "2025-02-03"),
    ("Luca Ferrari", "luca.ferrari@example.it", "Bologna", "Italy", "standard", 1, "2025-02-19"),
    ("Sofia Romano", "sofia.romano@example.it", "Napoli", "Italy", "gold", 1, "2025-03-04"),
    ("Alessandro Marino", "a.marino@example.it", "Firenze", "Italy", "silver", 1, "2025-03-18"),
    ("Chiara Esposito", "chiara.esposito@example.it", "Palermo", "Italy", "standard", 1, "2025-04-02"),
    ("Matteo Ricci", "matteo.ricci@example.it", "Genova", "Italy", "standard", 0, "2025-04-15"),
    ("Hannah Weber", "hannah.weber@example.de", "Berlin", "Germany", "gold", 1, "2025-05-01"),
    ("Lukas Meyer", "lukas.meyer@example.de", "Munich", "Germany", "enterprise", 1, "2025-05-22"),
    ("Camille Laurent", "camille.laurent@example.fr", "Lyon", "France", "silver", 1, "2025-06-09"),
    ("Antoine Moreau", "antoine.moreau@example.fr", "Paris", "France", "standard", 1, "2025-06-27"),
    ("Oliver Grant", "oliver.grant@example.co.uk", "London", "UK", "gold", 1, "2025-07-11"),
    ("Emma Hughes", "emma.hughes@example.co.uk", "Bristol", "UK", "standard", 1, "2025-08-03"),
    ("Diego Navarro", "diego.navarro@example.es", "Madrid", "Spain", "silver", 1, "2025-08-19"),
    ("Marta Morales", "marta.morales@example.es", "Barcelona", "Spain", "enterprise", 1, "2025-09-07"),
    ("Noah Lindqvist", "noah.lindqvist@example.se", "Stockholm", "Sweden", "gold", 1, "2025-09-28"),
    ("Sara Novak", "sara.novak@example.cz", "Prague", "Czechia", "standard", 1, "2025-10-14"),
]

PRODUCTS = [
    # (category_id, sku, name, unit_price, stock_qty, active)
    (1, "EL-KB-001", "Mechanical Keyboard TKL", 129.90, 42, 1),
    (1, "EL-MN-002", "27-inch 4K IPS Monitor", 389.00, 18, 1),
    (1, "EL-MS-003", "Ergonomic Wireless Mouse", 69.50, 75, 1),
    (1, "EL-DK-004", "USB-C Thunderbolt Dock", 199.00, 24, 1),
    (1, "EL-WC-005", "4K Studio Webcam", 119.00, 31, 1),
    (2, "AU-HP-101", "Studio Open-Back Headphones", 179.00, 29, 1),
    (2, "AU-MC-102", "USB Condenser Microphone", 94.00, 47, 1),
    (2, "AU-SP-103", "Nearfield Desk Monitors (Pair)", 259.00, 12, 1),
    (3, "BK-DB-201", "SQLite Internals Handbook", 38.00, 64, 1),
    (3, "BK-AR-202", "Clean OOP Design Patterns", 44.50, 51, 1),
    (3, "BK-PY-203", "Modern Python Systems Guide", 49.00, 39, 1),
    (3, "BK-LX-204", "Linux Terminal Mastery", 34.00, 80, 1),
    (4, "OF-CH-301", "Mesh Ergonomic Office Chair", 329.00, 15, 1),
    (4, "OF-LP-302", "LED Monitor Light Bar", 54.00, 60, 1),
    (4, "OF-ST-303", "Aluminum Laptop Stand", 39.90, 90, 1),
    (4, "OF-MT-304", "Wool Felt Desk Mat", 28.00, 110, 1),
    (5, "NW-SW-401", "8-Port 2.5GbE Managed Switch", 109.00, 27, 1),
    (5, "NW-AP-402", "Wi-Fi 6E Ceiling Access Point", 149.00, 20, 1),
    (6, "ST-NV-501", "2TB PCIe Gen4 NVMe SSD", 139.00, 55, 1),
    (6, "ST-NS-502", "4-Bay Desktop NAS Enclosure", 449.00, 9, 1),
    (6, "ST-HD-503", "8TB NAS Enterprise HDD", 189.00, 33, 1),
    (1, "EL-LG-099", "Legacy VGA Adapter (Discontinued)", 12.00, 3, 0),
]

# Each sale: (customer_id, sale_date, status, payment_method, notes, items)
# Each item: (product_id, quantity, discount_pct)
SALES_DATA: list[tuple[int, str, str, str, str | None, list[tuple[int, int, float]]]] = [
    (1, "2025-10-01", "completed", "card", "Priority delivery", [(1, 1, 0.0), (3, 1, 0.0), (16, 1, 5.0)]),
    (3, "2025-10-03", "completed", "bank_transfer", "Team workstation batch", [(2, 3, 10.0), (4, 3, 10.0), (1, 3, 5.0)]),
    (2, "2025-10-05", "completed", "paypal", None, [(9, 1, 0.0), (10, 1, 0.0)]),
    (5, "2025-10-08", "completed", "card", "Gift wrap requested", [(6, 1, 0.0), (7, 1, 5.0)]),
    (9, "2025-10-11", "completed", "card", None, [(19, 2, 5.0), (15, 1, 0.0)]),
    (10, "2025-10-14", "completed", "bank_transfer", "PO-2025-881", [(20, 1, 5.0), (21, 4, 8.0), (17, 1, 0.0)]),
    (4, "2025-10-18", "cancelled", "card", "Customer changed order", [(13, 1, 0.0)]),
    (4, "2025-10-19", "completed", "card", "Replacement order", [(13, 1, 5.0), (14, 1, 0.0)]),
    (6, "2025-10-22", "completed", "paypal", None, [(11, 1, 0.0), (12, 1, 0.0), (16, 2, 0.0)]),
    (11, "2025-10-26", "completed", "card", None, [(8, 1, 0.0), (6, 1, 5.0)]),
    (13, "2025-11-01", "completed", "bank_transfer", "Studio upgrade", [(2, 2, 5.0), (5, 2, 0.0), (14, 2, 0.0)]),
    (7, "2025-11-04", "completed", "cash", "In-store pickup", [(3, 2, 0.0), (15, 1, 0.0)]),
    (15, "2025-11-08", "completed", "card", None, [(17, 1, 0.0), (18, 2, 5.0)]),
    (16, "2025-11-12", "completed", "bank_transfer", "Quarterly IT refresh", [(1, 5, 12.0), (3, 5, 12.0), (4, 2, 10.0)]),
    (1, "2025-11-16", "completed", "card", None, [(9, 1, 0.0), (19, 1, 0.0)]),
    (12, "2025-11-20", "completed", "paypal", None, [(7, 1, 0.0), (5, 1, 0.0)]),
    (17, "2025-11-24", "completed", "card", "Black Friday promo", [(2, 1, 15.0), (6, 1, 15.0), (19, 2, 10.0)]),
    (14, "2025-11-27", "completed", "card", None, [(10, 1, 0.0), (11, 1, 0.0), (16, 1, 0.0)]),
    (18, "2025-12-01", "shipped", "card", "Tracking #CZ-44019", [(1, 1, 0.0), (14, 1, 0.0)]),
    (5, "2025-12-04", "shipped", "paypal", "Leave at reception", [(20, 1, 0.0), (21, 2, 5.0)]),
    (3, "2025-12-08", "paid", "bank_transfer", "Awaiting courier", [(13, 4, 10.0), (15, 4, 10.0)]),
    (9, "2025-12-11", "paid", "card", None, [(8, 1, 0.0), (7, 1, 0.0)]),
    (2, "2025-12-15", "pending", "bank_transfer", "Proforma invoice sent", [(17, 2, 0.0), (18, 2, 0.0), (19, 1, 0.0)]),
    (13, "2025-12-18", "pending", "card", "Confirm delivery window", [(4, 1, 0.0), (12, 2, 0.0)]),
    (16, "2025-12-22", "completed", "bank_transfer", "Year-end backup expansion", [(21, 6, 10.0), (19, 4, 10.0)]),
    (1, "2025-12-28", "paid", "card", "New Year workstation", [(13, 1, 5.0), (14, 1, 0.0), (16, 1, 0.0)]),
]

APP_SETTINGS = [
    ("store_name", "Tabula Demo Store", "2025-10-01 09:00:00"),
    ("currency", "EUR", "2025-10-01 09:00:00"),
    ("default_vat_pct", "22.0", "2025-10-01 09:00:00"),
    ("low_stock_threshold", "15", "2025-11-10 14:30:00"),
    ("invoice_prefix", "INV-2025-", "2025-10-01 09:00:00"),
]

INITIAL_AUDIT_LOGS = [
    ("2025-10-01 09:00:00", "system", "SEED", "Initialized sample_store.sqlite catalog"),
    ("2025-11-24 08:00:00", "sales", "PROMO", "Enabled Black Friday discount campaign"),
    ("2025-12-20 17:15:00", "products", "DEPRECATE", "Marked EL-LG-099 as inactive"),
]


def create_sample_database(output_path: Path) -> Path:
    """Create (or recreate) the sample SQLite database at ``output_path``."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    conn = sqlite3.connect(str(output_path))
    try:
        conn.executescript(SCHEMA_SQL)
        conn.execute("PRAGMA foreign_keys = ON")

        conn.executemany(
            "INSERT INTO categories (name, description) VALUES (?, ?)",
            CATEGORIES,
        )
        conn.executemany(
            "INSERT INTO customers (full_name, email, city, country, tier, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            CUSTOMERS,
        )
        conn.executemany(
            "INSERT INTO products (category_id, sku, name, unit_price, stock_qty, active) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            PRODUCTS,
        )

        # Lookup unit prices by product_id (1-indexed)
        price_by_product = {
            row[0]: float(row[1])
            for row in conn.execute("SELECT id, unit_price FROM products").fetchall()
        }

        for cust_id, sale_date, status, payment_method, notes, items in SALES_DATA:
            total = 0.0
            for prod_id, qty, disc in items:
                unit_price = price_by_product[prod_id]
                total += qty * unit_price * (1.0 - disc / 100.0)
            total = round(total, 2)

            cur = conn.execute(
                "INSERT INTO sales (customer_id, sale_date, status, payment_method, total_amount, notes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cust_id, sale_date, status, payment_method, total, notes),
            )
            sale_id = cur.lastrowid
            for prod_id, qty, disc in items:
                conn.execute(
                    "INSERT INTO sale_items (sale_id, product_id, quantity, unit_price, discount_pct) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (sale_id, prod_id, qty, price_by_product[prod_id], disc),
                )

        conn.executemany(
            "INSERT INTO app_settings (setting_key, setting_value, updated_at) VALUES (?, ?, ?)",
            APP_SETTINGS,
        )
        conn.executemany(
            "INSERT INTO audit_log (event_time, entity, action, details) VALUES (?, ?, ?, ?)",
            INITIAL_AUDIT_LOGS,
        )

        # Exercise one price update so trg_products_price_audit records a real trigger event
        conn.execute("UPDATE products SET unit_price = 124.90 WHERE sku = 'EL-KB-001'")
        conn.commit()
    finally:
        conn.close()

    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Create Tabula's sample retail SQLite database.")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output SQLite file path (default: {DEFAULT_OUTPUT})",
    )
    args = parser.parse_args()
    path = create_sample_database(args.output)
    print(f"Created sample database: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
