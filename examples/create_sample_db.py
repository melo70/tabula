#!/usr/bin/env python3
"""Generate a realistic, large-scale sample SQLite retail database for exploring Tabula.

Creates ``examples/sample_store.sqlite`` with:
- 24 product categories (``categories``)
- 1,000 distinct products & realistic variants (``products``)
- 1,000 realistic international customers (``customers``)
- 10 normalized payment types (``payment_types``) linked via FK from ``sales``
- 400 sales orders (``sales``) and ~1,100 order lines (``sale_items``)
- Edge-case tables: ``app_settings`` (WITHOUT ROWID) and ``audit_log`` (no explicit PK, uses _rowid_)
- 6 Indexes, Foreign Keys (ON DELETE CASCADE / RESTRICT), 3 Views, and 2 Triggers

Usage:
    python3 examples/create_sample_db.py
    python3 examples/create_sample_db.py --output /path/to/custom.sqlite
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DEFAULT_OUTPUT = Path(__file__).resolve().parent / "sample_store.sqlite"

TARGET_CUSTOMERS = 1000
TARGET_PRODUCTS = 1000
TARGET_SALES = 400

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL
);

CREATE TABLE payment_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL,
    fee_pct REAL NOT NULL DEFAULT 0.0 CHECK (fee_pct >= 0 AND fee_pct <= 25),
    is_instant INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1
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
    payment_type_id INTEGER NOT NULL,
    sale_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('pending', 'paid', 'shipped', 'completed', 'cancelled')),
    total_amount REAL NOT NULL DEFAULT 0.0,
    notes TEXT,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (payment_type_id) REFERENCES payment_types(id) ON UPDATE CASCADE ON DELETE RESTRICT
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
CREATE INDEX idx_sales_payment_type ON sales(payment_type_id);
CREATE INDEX idx_sale_items_sale_id ON sale_items(sale_id);
CREATE INDEX idx_sale_items_product_id ON sale_items(product_id);

CREATE VIEW v_sales_summary AS
SELECT
    s.id AS sale_id,
    s.sale_date,
    c.full_name AS customer_name,
    c.city,
    c.country,
    c.tier AS customer_tier,
    pt.code AS payment_code,
    pt.name AS payment_type,
    s.status,
    COUNT(si.id) AS line_items,
    COALESCE(SUM(si.quantity), 0) AS total_units,
    ROUND(s.total_amount, 2) AS total_amount,
    ROUND(s.total_amount * pt.fee_pct / 100.0, 2) AS payment_fee
FROM sales s
JOIN customers c ON c.id = s.customer_id
JOIN payment_types pt ON pt.id = s.payment_type_id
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
    COALESCE(SUM(CASE WHEN s.status != 'cancelled' THEN si.quantity ELSE 0 END), 0) AS units_sold,
    ROUND(
        COALESCE(
            SUM(
                CASE
                    WHEN s.status != 'cancelled'
                    THEN si.quantity * si.unit_price * (1.0 - si.discount_pct / 100.0)
                    ELSE 0.0
                END
            ),
            0.0
        ),
        2
    ) AS net_revenue
FROM products p
JOIN categories cat ON cat.id = p.category_id
LEFT JOIN sale_items si ON si.product_id = p.id
LEFT JOIN sales s ON s.id = si.sale_id
GROUP BY p.id;

CREATE VIEW v_payment_type_stats AS
SELECT
    pt.id AS payment_type_id,
    pt.code,
    pt.name,
    pt.provider,
    pt.fee_pct,
    COUNT(s.id) AS total_orders,
    ROUND(COALESCE(SUM(CASE WHEN s.status != 'cancelled' THEN s.total_amount ELSE 0.0 END), 0.0), 2) AS gross_volume,
    ROUND(COALESCE(SUM(CASE WHEN s.status != 'cancelled' THEN s.total_amount * pt.fee_pct / 100.0 ELSE 0.0 END), 0.0), 2) AS estimated_fees
FROM payment_types pt
LEFT JOIN sales s ON s.payment_type_id = pt.id
GROUP BY pt.id;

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

# 24 balanced retail/tech/office categories (proportional to 1,000 products)
CATEGORIES: list[tuple[str, str, str]] = [
    ("LP", "Laptops & Workstations", "Mobile workstations, ultrabooks, and developer laptops"),
    ("MN", "Monitors & Displays", "4K IPS, OLED, ultrawide, and portable displays"),
    ("KB", "Keyboards & Input", "Mechanical keyboards, keycap sets, and macro pads"),
    ("MS", "Mice & Trackballs", "Ergonomic mice, wireless trackballs, and precision pads"),
    ("DK", "Docks & Hubs", "Thunderbolt 4 docks, USB-C hubs, and KVM switches"),
    ("WC", "Webcams & Video", "4K webcams, capture cards, and conference cameras"),
    ("HP", "Headphones & IEMs", "Studio headphones, ANC over-ears, and in-ear monitors"),
    ("MC", "Microphones & Audio", "USB/XLR condenser mics, boom arms, and audio interfaces"),
    ("SP", "Studio Speakers", "Nearfield monitors, desktop speakers, and DAC amps"),
    ("BK", "Technical Books", "Software architecture, SQLite, Linux, and systems guides"),
    ("CH", "Ergonomic Seating", "Mesh chairs, drafting stools, and lumbar supports"),
    ("DS", "Standing Desks", "Dual-motor frames, solid wood tops, and converters"),
    ("LT", "Desk Lighting", "Monitor light bars, bias LEDs, and architect lamps"),
    ("AC", "Desk Accessories", "Laptop stands, felt mats, monitor arms, and organizers"),
    ("RT", "Routers & Switches", "Managed 2.5GbE/10GbE switches, firewalls, and routers"),
    ("WF", "Wi-Fi & Wireless", "Wi-Fi 6E/7 access points, mesh kits, and antennas"),
    ("CB", "Cables & Adapters", "USB4, Thunderbolt, fiber SFP+, and DisplayPort cables"),
    ("NV", "NVMe & SSD Storage", "PCIe Gen4/Gen5 NVMe drives and SATA enterprise SSDs"),
    ("NS", "NAS & Backup", "Multi-bay NAS enclosures, enterprise HDDs, and tape gear"),
    ("EX", "External Drives", "Rugged portable SSDs, RAID arrays, and enclosures"),
    ("SH", "Smart Home & IoT", "Matter sensors, smart plugs, and edge controllers"),
    ("PW", "Power & UPS", "Pure sine-wave UPS, GaN chargers, and metered PDUs"),
    ("CL", "Cooling & Cases", "Quiet workstation cases, AIO coolers, and PWM fans"),
    ("SR", "Server & Rack Gear", "1U/2U rack servers, rails, patch panels, and console cables"),
]

PAYMENT_TYPES: list[tuple[str, str, str, float, int, int]] = [
    ("card_visa", "Visa Credit/Debit", "Stripe", 1.5, 1, 1),
    ("card_mc", "Mastercard Credit/Debit", "Stripe", 1.5, 1, 1),
    ("card_amex", "American Express", "Adyen", 2.4, 1, 1),
    ("sepa_transfer", "SEPA Bank Transfer", "ECB SEPA", 0.0, 0, 1),
    ("sepa_instant", "SEPA Instant Transfer", "ECB TIPS", 0.2, 1, 1),
    ("paypal", "PayPal Express", "PayPal", 2.9, 1, 1),
    ("apple_pay", "Apple Pay", "Apple", 1.4, 1, 1),
    ("google_pay", "Google Pay", "Google", 1.4, 1, 1),
    ("invoice_30", "B2B Net-30 Invoice", "Internal AR", 0.0, 0, 1),
    ("cash_pickup", "Cash on Pickup", "POS Register", 0.0, 1, 1),
]

# Per-category product blueprints: (brands, base_models, variants, min_price, max_price)
_CATEGORY_TEMPLATES: dict[str, tuple[list[str], list[str], list[str], float, float]] = {
    "LP": (
        ["ThinkCore", "AeroBook", "NovaStation", "ProSlate"],
        ["14-inch Dev Laptop", "16-inch Workstation", "Ultrabook Air", "Linux Creator Book"],
        ["16GB/512GB", "32GB/1TB", "64GB/2TB", "Matte Black", "Silver OLED", "32GB/2TB"],
        899.0, 2899.0,
    ),
    "MN": (
        ["UltraView", "ChromaPro", "LumaScreen", "PixelEdge"],
        ["27-inch 4K IPS Monitor", "32-inch 4K OLED Display", "34-inch Ultrawide QHD", "16-inch Portable USB-C Monitor"],
        ["60Hz sRGB", "144Hz HDR", "USB-C 90W PD", "Anti-Glare", "Factory Calibrated", "Pivot Stand"],
        219.0, 1199.0,
    ),
    "KB": (
        ["KeyChronix", "TactileLab", "ApexType", "NordKey"],
        ["Mechanical Keyboard TKL", "75% Aluminum Keyboard", "Split Ergonomic Keyboard", "Full-Size ISO Keyboard"],
        ["Tactile Brown", "Linear Red", "Silent Peach", "Low-Profile Wireless", "Graphite PBT", "Retro Beige"],
        69.0, 279.0,
    ),
    "MS": (
        ["ErgoGlide", "TrackPro", "SwiftPoint", "PrecisionX"],
        ["Vertical Wireless Mouse", "Master Precision Mouse", "Thumb Trackball", "Ultralight Studio Mouse"],
        ["Graphite", "Matte White", "USB-C Receiver", "Bluetooth Multi-Host", "Left-Handed", "Silent Click"],
        34.0, 149.0,
    ),
    "DK": (
        ["DockForge", "PortHub", "LinkStation", "VoltBridge"],
        ["Thunderbolt 4 Dock", "11-in-1 USB-C Hub", "Dual-4K KVM Switch", "2.5GbE Desktop Dock"],
        ["100W PD", "140W PD", "Dual HDMI", "DisplayPort 1.4", "Aluminum Space Gray", "Compact Travel"],
        49.0, 349.0,
    ),
    "WC": (
        ["OptiCam", "ClearFrame", "StreamLens", "VisionLab"],
        ["4K HDR Studio Webcam", "1080p60 Autofocus Webcam", "USB-C HDMI Capture Card", "Conference Bar Camera"],
        ["Privacy Shutter", "Dual Mic", "Low-Light Sony Sensor", "Tripod Bundle", "Wide 90deg", "USB-C"],
        49.0, 299.0,
    ),
    "HP": (
        ["SonicCraft", "Auralis", "StudioRef", "QuietWave"],
        ["Open-Back Reference Headphones", "Closed-Back Monitor Headphones", "ANC Wireless Over-Ear", "Planar Studio IEMs"],
        ["80 Ohm", "250 Ohm", "Velour Pads", "Midnight Black", "Silver Edition", "Balanced Cable"],
        79.0, 499.0,
    ),
    "MC": (
        ["VoxLine", "WaveCast", "ToneLab", "StudioMic"],
        ["USB-C Condenser Microphone", "Dynamic Broadcast XLR Mic", "2x2 USB Audio Interface", "Low-Profile Boom Arm"],
        ["Cardioid", "Shock Mount Kit", "Matte Black", "Pop Filter Bundle", "48V Phantom", "Desktop Stand"],
        44.0, 319.0,
    ),
    "SP": (
        ["AcoustiCore", "NearField", "Harmoniq", "SoundBox"],
        ["4-inch Studio Monitors (Pair)", "5-inch Reference Monitors", "Desktop Headphone DAC/Amp", "Compact Subwoofer"],
        ["Active Bi-Amp", "Bluetooth 5.3", "Balanced TRS", "Matte Black", "Walnut Finish", "Isolation Pads"],
        99.0, 549.0,
    ),
    "BK": (
        ["O'Reilly Style", "Pragmatic Press", "Systems House", "ByteCraft"],
        ["SQLite Internals Handbook", "Clean OOP Design Patterns", "Modern Python Systems", "Linux Terminal Mastery"],
        ["1st Ed. Paperback", "2nd Ed. Hardcover", "3rd Ed. Revised", "Annotated Edition", "Pocket Reference", "Workshop Bundle"],
        24.0, 74.0,
    ),
    "CH": (
        ["ErgoSpine", "Postura", "FlexSeat", "NordChair"],
        ["Mesh Ergonomic Office Chair", "Executive Lumbar Chair", "Active Drafting Stool", "Kneeling Balance Chair"],
        ["4D Armrests", "Headrest Included", "Charcoal Mesh", "Slate Gray", "Aluminum Base", "Rollerblade Casters"],
        159.0, 799.0,
    ),
    "DS": (
        ["RiseDesk", "FlexFrame", "NordWood", "LiftPro"],
        ["Dual-Motor Standing Desk", "Solid Oak Desk Top", "Desktop Riser Converter", "L-Shaped Corner Desk"],
        ["120x60cm", "140x70cm", "160x80cm", "Walnut/Black", "Bamboo/White", "Memory Keypad"],
        199.0, 949.0,
    ),
    "LT": (
        ["LumenBar", "GlowArc", "DeskRay", "HaloTech"],
        ["LED Monitor Light Bar", "Architect Clamp Lamp", "CRI95 Bias Light Strip", "Key Light Streaming Panel"],
        ["Wireless Puck", "USB-C Powered", "2700K-6500K", "Matte Black", "Asymmetric Optics", "Wi-Fi Dimmer"],
        29.0, 189.0,
    ),
    "AC": (
        ["DeskCraft", "TidyLab", "NordFelt", "MountPro"],
        ["Aluminum Laptop Stand", "Merino Wool Desk Mat", "Gas-Spring Monitor Arm", "Under-Desk Cable Tray"],
        ["Large 90x40cm", "Medium 70x30cm", "Space Gray", "Charcoal", "Dual VESA", "Clamp Mount"],
        19.0, 139.0,
    ),
    "RT": (
        ["NetForge", "PacketCore", "RouteGrid", "LinkSysPro"],
        ["8-Port 2.5GbE Managed Switch", "16-Port PoE+ Switch", "10GbE SFP+ Aggregation Switch", "Multi-WAN VPN Router"],
        ["Fanless Metal", "Rackmount", "Layer 2+ VLAN", "PoE 120W", "Dual 10G Uplink", "Desktop"],
        69.0, 489.0,
    ),
    "WF": (
        ["AirMesh", "SignalPro", "WaveNet", "SkyLink"],
        ["Wi-Fi 6E Ceiling Access Point", "Wi-Fi 7 Tri-Band Mesh Node", "Outdoor PoE Access Point", "PCIe Wi-Fi 7 Adapter"],
        ["2.5G PoE+", "Single Pack", "2-Pack Kit", "Wall Mount", "External Antennas", "Enterprise"],
        59.0, 399.0,
    ),
    "CB": (
        ["WireCraft", "SignalFlex", "VoltLine", "FiberLink"],
        ["USB4 40Gbps Braided Cable", "DisplayPort 2.1 Cable", "Cat6A Slim Patch Cable", "10G SFP+ DAC Twinax Cable"],
        ["0.5m Black", "1.0m Braided", "2.0m 240W", "3.0m Shielded", "5-Pack Bundle", "Right-Angle"],
        9.0, 64.0,
    ),
    "NV": (
        ["HyperCore", "FlashVault", "SiliconDrive", "SpeedDisk"],
        ["PCIe Gen4 NVMe SSD", "PCIe Gen5 NVMe SSD", "Enterprise SATA SSD", "M.2 2230 Compact NVMe"],
        ["500GB", "1TB", "2TB", "4TB", "2TB w/ Heatsink", "4TB Pro Endurance"],
        49.0, 469.0,
    ),
    "NS": (
        ["VaultBox", "DataArk", "SynCore", "RaidSafe"],
        ["2-Bay Desktop NAS", "4-Bay Desktop NAS", "8-Bay Rack NAS", "Enterprise NAS HDD"],
        ["Diskless", "4TB IronDrive", "8TB IronDrive", "16TB IronDrive", "10GbE Ready", "ECC RAM Edition"],
        139.0, 1299.0,
    ),
    "EX": (
        ["RuggedDisk", "PocketSSD", "CarryVault", "DataPod"],
        ["Portable USB4 SSD", "IP67 Rugged External SSD", "Dual-Bay RAID Enclosure", "NVMe USB-C Toolless Enclosure"],
        ["1TB", "2TB", "4TB", "20Gbps Aluminum", "40Gbps Thermal Pad", "Hardware Encrypted"],
        34.0, 429.0,
    ),
    "SH": (
        ["SenseNode", "HomeEdge", "MatterHub", "AutoGrid"],
        ["Matter Energy Smart Plug", "Temp & Humidity Zigbee Sensor", "Thread Border Router Hub", "PoE Presence Sensor"],
        ["Single", "2-Pack", "4-Pack", "EU Type-F", "USB-C Powered", "Local API"],
        18.0, 149.0,
    ),
    "PW": (
        ["VoltGuard", "SinePower", "GaNCharge", "SurgePro"],
        ["Pure Sine-Wave UPS", "140W 4-Port GaN Charger", "8-Outlet Metered PDU", "65W Travel GaN Adapter"],
        ["850VA LCD", "1500VA Rack/Tower", "EU Plug", "USB-C 100W", "Surge 2000J", "Switched Outlets"],
        29.0, 449.0,
    ),
    "CL": (
        ["AirFlow", "QuietBox", "FrostCore", "ThermalLab"],
        ["Silent Mid-Tower Case", "SFF Mini-ITX Aluminum Case", "120mm Fluid-Bearing PWM Fan", "280mm Quiet AIO Cooler"],
        ["Matte Black", "Mesh Front", "3-Pack PWM", "140mm Edition", "No-RGB Stealth", "Tempered Glass"],
        19.0, 249.0,
    ),
    "SR": (
        ["RackForge", "MetalGrid", "CoreUnit", "SysRack"],
        ["1U Short-Depth Server Chassis", "24-Port Keystone Patch Panel", "Sliding Rack Rail Kit", "USB-C to RJ45 Console Cable"],
        ["19-inch Standard", "Toolless", "Shielded Cat6A", "2U Vented Shelf", "FTDI Chipset", "4-Post Kit"],
        16.0, 389.0,
    ),
}

_COUNTRY_DATA: list[tuple[str, str, list[str], list[str], list[str]]] = [
    (
        "Italy",
        "example.it",
        ["Milano", "Roma", "Torino", "Bologna", "Napoli", "Firenze", "Palermo", "Genova", "Verona", "Padova", "Bari", "Cagliari"],
        ["Giulia", "Marco", "Elena", "Luca", "Sofia", "Alessandro", "Chiara", "Matteo", "Francesca", "Davide", "Sara", "Andrea", "Valentina", "Federico", "Martina", "Lorenzo"],
        ["Rossi", "Bianchi", "Conti", "Ferrari", "Romano", "Marino", "Esposito", "Ricci", "Greco", "Bruno", "Gallo", "Costa", "Fontana", "Moretti", "Barbieri", "Rinaldi"],
    ),
    (
        "Germany",
        "example.de",
        ["Berlin", "Munich", "Hamburg", "Frankfurt", "Cologne", "Stuttgart", "Leipzig", "Dresden"],
        ["Hannah", "Lukas", "Mia", "Leon", "Emma", "Jonas", "Lea", "Felix", "Clara", "Maximilian"],
        ["Weber", "Meyer", "Schmidt", "Schneider", "Fischer", "Wagner", "Becker", "Hoffmann", "Koch", "Richter"],
    ),
    (
        "France",
        "example.fr",
        ["Paris", "Lyon", "Marseille", "Toulouse", "Bordeaux", "Nantes", "Lille", "Strasbourg"],
        ["Camille", "Antoine", "Chloe", "Lucas", "Manon", "Hugo", "Ines", "Gabriel", "Louise", "Arthur"],
        ["Laurent", "Moreau", "Martin", "Bernard", "Dubois", "Thomas", "Robert", "Richard", "Petit", "Durand"],
    ),
    (
        "Spain",
        "example.es",
        ["Madrid", "Barcelona", "Valencia", "Sevilla", "Bilbao", "Malaga", "Zaragoza"],
        ["Diego", "Marta", "Lucia", "Carlos", "Paula", "Javier", "Alba", "Pablo", "Elena", "Sergio"],
        ["Navarro", "Morales", "Garcia", "Martinez", "Lopez", "Sanchez", "Perez", "Gomez", "Ruiz", "Diaz"],
    ),
    (
        "UK",
        "example.co.uk",
        ["London", "Bristol", "Manchester", "Edinburgh", "Leeds", "Cambridge", "Oxford"],
        ["Oliver", "Emma", "George", "Amelia", "Harry", "Isla", "Jack", "Olivia", "Charlie", "Sophie"],
        ["Grant", "Hughes", "Smith", "Jones", "Taylor", "Brown", "Wilson", "Evans", "Walker", "Wright"],
    ),
    (
        "Netherlands",
        "example.nl",
        ["Amsterdam", "Rotterdam", "Utrecht", "Eindhoven", "Delft", "Haarlem"],
        ["Daan", "Sanne", "Sem", "Lotte", "Bram", "Eva", "Milan", "Fleur"],
        ["De Vries", "Bakker", "Jansen", "Visser", "Smit", "Meijer", "Mulder", "Bos"],
    ),
    (
        "Sweden",
        "example.se",
        ["Stockholm", "Gothenburg", "Malmo", "Uppsala", "Lund"],
        ["Noah", "Astrid", "Liam", "Maja", "Elias", "Freja", "Hugo", "Elsa"],
        ["Lindqvist", "Andersson", "Johansson", "Karlsson", "Nilsson", "Eriksson", "Larsson", "Berg"],
    ),
    (
        "Switzerland",
        "example.ch",
        ["Zurich", "Geneva", "Basel", "Bern", "Lausanne", "Lugano"],
        ["Luka", "Nina", "Nico", "Lara", "Tim", "Lea", "Fabio", "Elena"],
        ["Keller", "Meier", "Schmid", "Brunner", "Baumann", "Frei", "Moser", "Graf"],
    ),
    (
        "Austria",
        "example.at",
        ["Vienna", "Graz", "Linz", "Salzburg", "Innsbruck"],
        ["Jakob", "Anna", "Tobias", "Sophie", "Paul", "Marie"],
        ["Gruber", "Huber", "Bauer", "Wagner", "Pichler", "Steiner"],
    ),
    (
        "Belgium",
        "example.be",
        ["Brussels", "Antwerp", "Ghent", "Leuven", "Liege"],
        ["Jules", "Nora", "Louis", "Julie", "Victor", "Marie"],
        ["Peeters", "Janssens", "Maes", "Jacobs", "Mertens", "Willems"],
    ),
    (
        "Poland",
        "example.pl",
        ["Warsaw", "Krakow", "Wroclaw", "Gdansk", "Poznan"],
        ["Jan", "Zuzanna", "Jakub", "Julia", "Kacper", "Maja"],
        ["Nowak", "Kowalski", "Wisniewski", "Wojcik", "Kaminski", "Lewandowski"],
    ),
    (
        "Czechia",
        "example.cz",
        ["Prague", "Brno", "Ostrava", "Plzen", "Olomouc"],
        ["Tomas", "Sara", "Jan", "Tereza", "Martin", "Klara"],
        ["Novak", "Svoboda", "Novotny", "Dvorak", "Cerny", "Prochazka"],
    ),
]

APP_SETTINGS = [
    ("store_name", "Tabula Demo Store", "2025-10-01 09:00:00"),
    ("currency", "EUR", "2025-10-01 09:00:00"),
    ("default_vat_pct", "22.0", "2025-10-01 09:00:00"),
    ("low_stock_threshold", "15", "2025-11-10 14:30:00"),
    ("invoice_prefix", "INV-2025-", "2025-10-01 09:00:00"),
    ("catalog_size_target", "1000", "2025-12-01 10:00:00"),
]

INITIAL_AUDIT_LOGS = [
    ("2025-10-01 09:00:00", "system", "SEED", "Initialized sample_store.sqlite (24 categories, 1000 products, 1000 customers)"),
    ("2025-11-24 08:00:00", "sales", "PROMO", "Enabled Black Friday discount campaign"),
    ("2025-12-20 17:15:00", "payment_types", "CONFIG", "Enabled SEPA Instant and B2B Net-30 invoicing"),
]


def _generate_products(rng: random.Random) -> list[tuple[int, str, str, float, int, int]]:
    """Deterministically generate exactly ``TARGET_PRODUCTS`` (1,000) products across 24 categories."""
    rows: list[tuple[int, str, str, float, int, int]] = []
    per_cat_base = TARGET_PRODUCTS // len(CATEGORIES)
    remainder = TARGET_PRODUCTS % len(CATEGORIES)
    global_idx = 1

    for cat_idx, (cat_code, _cat_name, _cat_desc) in enumerate(CATEGORIES, start=1):
        cat_count = per_cat_base + (1 if cat_idx <= remainder else 0)
        brands, models, variants, min_p, max_p = _CATEGORY_TEMPLATES[cat_code]
        editions = ["Std", "Pro", "SE", "v2", "Max", "Studio"]

        # Build deterministic unique combinations per category
        combos: list[tuple[str, str, str]] = [
            (b, m, v) for b in brands for m in models for v in variants
        ]
        rng.shuffle(combos)

        for i in range(cat_count):
            brand, model, variant = combos[i % len(combos)]
            extra = f" {editions[(i // len(combos)) % len(editions)]}" if i >= len(combos) else ""
            name = f"{brand} {model} ({variant}){extra}"
            sku = f"{cat_code}-{global_idx:04d}"
            price = round(rng.uniform(min_p, max_p), 2)
            # Snap prices nicely to .00, .50, or .90 for realism
            cents = rng.choice((0.0, 0.0, 0.5, 0.9))
            price = round(max(5.0, int(price) + cents), 2)
            active = 0 if rng.random() < 0.04 else 1
            stock = rng.randint(0, 8) if active == 0 else rng.randint(3, 180)
            rows.append((cat_idx, sku, name, price, stock, active))
            global_idx += 1

    assert len(rows) == TARGET_PRODUCTS
    return rows


def _generate_customers(rng: random.Random) -> list[tuple[str, str, str, str, str, int, str]]:
    """Deterministically generate exactly ``TARGET_CUSTOMERS`` (1,000) unique customers."""
    rows: list[tuple[str, str, str, str, str, int, str]] = []
    # Keep first customer recognizable for docs/examples
    rows.append(
        ("Giulia Rossi", "giulia.rossi@example.it", "Milano", "Italy", "gold", 1, "2024-01-12")
    )
    used_emails: set[str] = {"giulia.rossi@example.it"}

    country_weights = [26, 14, 12, 10, 10, 6, 5, 5, 3, 3, 3, 3]
    tiers = ["standard", "silver", "gold", "enterprise"]
    tier_weights = [50, 26, 16, 8]
    start_date = date(2023, 1, 1)

    seq = 2
    while len(rows) < TARGET_CUSTOMERS:
        country, domain, cities, firsts, lasts = rng.choices(_COUNTRY_DATA, weights=country_weights, k=1)[0]
        first = rng.choice(firsts)
        last = rng.choice(lasts)
        full_name = f"{first} {last}"
        slug_first = first.lower().replace(" ", "")
        slug_last = last.lower().replace(" ", "")
        email = f"{slug_first}.{slug_last}{seq}@{domain}"
        while email in used_emails:
            seq += 1
            email = f"{slug_first}.{slug_last}{seq}@{domain}"
        used_emails.add(email)

        city = rng.choice(cities)
        tier = rng.choices(tiers, weights=tier_weights, k=1)[0]
        active = 0 if rng.random() < 0.05 else 1
        created = (start_date + timedelta(days=rng.randint(0, 1080))).isoformat()
        rows.append((full_name, email, city, country, tier, active, created))
        seq += 1

    assert len(rows) == TARGET_CUSTOMERS
    return rows


def _generate_sales_and_items(
    rng: random.Random,
    price_by_product: dict[int, float],
) -> tuple[
    list[tuple[int, int, str, str, float, str | None]],
    list[tuple[int, int, int, float, float]],
]:
    """Generate ``TARGET_SALES`` orders and matching ``sale_items`` rows."""
    statuses = ["completed", "shipped", "paid", "pending", "cancelled"]
    status_weights = [64, 12, 10, 8, 6]
    payment_weights = [24, 20, 6, 12, 10, 10, 6, 5, 5, 2]
    notes_pool: list[str | None] = [
        None,
        None,
        None,
        "Priority courier delivery",
        "Leave at reception desk",
        "Corporate workstation batch",
        "Gift wrap requested",
        "Quarterly IT refresh",
        "Proforma invoice issued",
        "In-store pickup confirmed",
        "Black Friday promo applied",
    ]
    discounts = [0.0, 0.0, 0.0, 5.0, 8.0, 10.0, 15.0]

    sales_rows: list[tuple[int, int, str, str, float, str | None]] = []
    item_rows: list[tuple[int, int, int, float, float]] = []
    start_date = date(2024, 6, 1)

    for sale_id in range(1, TARGET_SALES + 1):
        customer_id = rng.randint(1, TARGET_CUSTOMERS)
        payment_type_id = rng.choices(range(1, len(PAYMENT_TYPES) + 1), weights=payment_weights, k=1)[0]
        sale_date = (start_date + timedelta(days=rng.randint(0, 575))).isoformat()
        status = rng.choices(statuses, weights=status_weights, k=1)[0]
        note = rng.choice(notes_pool)

        n_items = rng.choices([1, 2, 3, 4, 5], weights=[22, 32, 24, 14, 8], k=1)[0]
        chosen_products = rng.sample(range(1, TARGET_PRODUCTS + 1), k=n_items)

        total = 0.0
        for prod_id in chosen_products:
            qty = rng.choices([1, 2, 3, 4, 5], weights=[55, 25, 10, 6, 4], k=1)[0]
            disc = rng.choice(discounts)
            unit_price = price_by_product[prod_id]
            total += qty * unit_price * (1.0 - disc / 100.0)
            item_rows.append((sale_id, prod_id, qty, unit_price, disc))

        sales_rows.append((customer_id, payment_type_id, sale_date, status, round(total, 2), note))

    return sales_rows, item_rows


def create_sample_database(output_path: Path) -> Path:
    """Create (or recreate) the sample SQLite database at ``output_path``."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    rng = random.Random(20250101)
    conn = sqlite3.connect(str(output_path))
    try:
        conn.executescript(SCHEMA_SQL)
        conn.execute("PRAGMA foreign_keys = ON")

        conn.executemany(
            "INSERT INTO categories (code, name, description) VALUES (?, ?, ?)",
            CATEGORIES,
        )
        conn.executemany(
            "INSERT INTO payment_types (code, name, provider, fee_pct, is_instant, active) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            PAYMENT_TYPES,
        )

        customers = _generate_customers(rng)
        conn.executemany(
            "INSERT INTO customers (full_name, email, city, country, tier, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            customers,
        )

        products = _generate_products(rng)
        conn.executemany(
            "INSERT INTO products (category_id, sku, name, unit_price, stock_qty, active) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            products,
        )

        price_by_product = {
            row[0]: float(row[1])
            for row in conn.execute("SELECT id, unit_price FROM products").fetchall()
        }

        sales_rows, item_rows = _generate_sales_and_items(rng, price_by_product)
        conn.executemany(
            "INSERT INTO sales (customer_id, payment_type_id, sale_date, status, total_amount, notes) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            sales_rows,
        )
        conn.executemany(
            "INSERT INTO sale_items (sale_id, product_id, quantity, unit_price, discount_pct) "
            "VALUES (?, ?, ?, ?, ?)",
            item_rows,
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
        first_sku = conn.execute("SELECT sku, unit_price FROM products WHERE id = 1").fetchone()
        if first_sku is not None:
            new_p = round(float(first_sku[1]) - 5.0, 2)
            conn.execute("UPDATE products SET unit_price = ? WHERE id = 1", (max(1.0, new_p),))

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
