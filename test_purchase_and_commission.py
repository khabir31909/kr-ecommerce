"""Isolated SQLite regression checks for KR E-COMMERCE candidate logic."""
import ast
import pathlib
import sqlite3

SOURCE = pathlib.Path(__file__).with_name("app.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
WANTED = {"calculate_order_commissions", "refresh_member_purchase_qualification"}
FUNCTIONS = "\n\n".join(
    ast.get_source_segment(SOURCE, node)
    for node in TREE.body
    if isinstance(node, ast.FunctionDef) and node.name in WANTED
)
NS = {
    "RANK_RATE": {"Starter": .01, "Bronze": .01, "Silver": .008,
                  "Gold": .007, "Platinum": .006, "Diamond": .005},
    "get_setting": lambda conn, key, default="": default,
}
exec(FUNCTIONS, NS)

conn = sqlite3.connect(":memory:")
conn.row_factory = sqlite3.Row
conn.executescript("""
CREATE TABLE members(id INTEGER PRIMARY KEY, referrer_id INTEGER, active INTEGER,
                     purchase_qualified INTEGER, rank TEXT);
CREATE TABLE orders(id INTEGER PRIMARY KEY, member_id INTEGER, unit_price REAL,
                    unit_cost REAL, quantity INTEGER, status TEXT, advertiser_id INTEGER);
CREATE TABLE commission_entries(id INTEGER PRIMARY KEY, order_id INTEGER, member_id INTEGER,
    commission_key TEXT, generation INTEGER, amount REAL, status TEXT,
    UNIQUE(order_id, commission_key));
CREATE TABLE commissions(id INTEGER PRIMARY KEY, order_id INTEGER, status TEXT);
INSERT INTO members VALUES(1,NULL,1,0,''),(2,1,1,0,''),(3,2,1,0,'Starter'),(4,NULL,1,0,'');
INSERT INTO orders VALUES(1,2,999,500,1,'delivered',4),(2,2,1,0,1,'delivered',4);
""")

# Qualification is cumulative across delivered product values.
assert NS["refresh_member_purchase_qualification"](conn, 2) is True
assert conn.execute("SELECT purchase_qualified FROM members WHERE id=2").fetchone()[0] == 1
conn.execute("UPDATE orders SET status='returned' WHERE id=2")
assert NS["refresh_member_purchase_qualification"](conn, 2) is False
conn.execute("UPDATE orders SET status='delivered' WHERE id=2")
assert NS["refresh_member_purchase_qualification"](conn, 2) is True

# Buyer, first generation, and advertiser allocations are generated once.
row = conn.execute("SELECT * FROM orders WHERE id=1").fetchone()
NS["calculate_order_commissions"](conn, row)
keys = {r["commission_key"]: r["amount"] for r in conn.execute("SELECT * FROM commission_entries")}
assert "buyer_5_percent" in keys
assert "generation_1_5_percent" in keys
assert "advertiser_5_percent_from_reserve" in keys
assert keys["buyer_5_percent"] == 24.95
assert keys["generation_1_5_percent"] == 24.95
assert keys["advertiser_5_percent_from_reserve"] == 24.95

# Recalculation is idempotent: no duplicate commission rows.
NS["calculate_order_commissions"](conn, row)
assert conn.execute("SELECT COUNT(*) FROM commission_entries WHERE order_id=1").fetchone()[0] == 3

# Account-disabled members do not receive buyer commission.
conn.execute("UPDATE members SET active=0 WHERE id=2")
NS["calculate_order_commissions"](conn, row)
keys = {r["commission_key"] for r in conn.execute("SELECT * FROM commission_entries")}
assert "buyer_5_percent" not in keys
# Configured generation depth supports the full 20 slots.
conn2 = sqlite3.connect(":memory:")
conn2.row_factory = sqlite3.Row
conn2.executescript("""
CREATE TABLE members(id INTEGER PRIMARY KEY, referrer_id INTEGER, active INTEGER,
                     purchase_qualified INTEGER, rank TEXT);
CREATE TABLE orders(id INTEGER PRIMARY KEY, member_id INTEGER, unit_price REAL,
                    unit_cost REAL, quantity INTEGER, status TEXT, advertiser_id INTEGER);
CREATE TABLE commission_entries(id INTEGER PRIMARY KEY, order_id INTEGER, member_id INTEGER,
    commission_key TEXT, generation INTEGER, amount REAL, status TEXT,
    UNIQUE(order_id, commission_key));
CREATE TABLE commissions(id INTEGER PRIMARY KEY, order_id INTEGER, status TEXT);
CREATE TABLE app_settings(setting_key TEXT PRIMARY KEY, setting_value TEXT);
INSERT INTO app_settings VALUES('commission_generation_count','20');
""")
for member_id in range(1, 22):
    conn2.execute("INSERT INTO members VALUES(?,?,?,?,?)",
                  (member_id, member_id-1 if member_id > 1 else None, 1, 1, ''))
conn2.execute("INSERT INTO orders VALUES(1,21,2000,1000,1,'delivered',NULL)")
NS['get_setting'] = lambda db, key, default='': (db.execute(
    "SELECT setting_value FROM app_settings WHERE setting_key=?", (key,)
).fetchone() or [default])[0]
NS['calculate_order_commissions'](conn2, conn2.execute("SELECT * FROM orders WHERE id=1").fetchone())
assert conn2.execute("SELECT COUNT(*) FROM commission_entries WHERE generation BETWEEN 1 AND 20").fetchone()[0] == 20
print("PASS: cumulative threshold, return reversal, buyer eligibility, advertiser reserve key, idempotency, 20 generations")
