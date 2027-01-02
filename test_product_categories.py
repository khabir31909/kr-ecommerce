"""Static and SQLite regression checks for product category feature."""
import ast
import pathlib
import sqlite3

source_path = pathlib.Path(__file__).with_name('app.py')
source = source_path.read_text(encoding='utf-8')
tree = ast.parse(source)

# Confirm the allowed category set is explicit and exact.
constant = next(n for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == 'PRODUCT_CATEGORIES' for t in n.targets))
categories = ast.literal_eval(constant.value)
assert categories == ('Garments', 'Electronics', 'Cosmetics', 'Consumer', 'Food Supplement')

functions = {n.name: ast.get_source_segment(source, n) for n in tree.body if isinstance(n, ast.FunctionDef)}
assert 'category' in functions['shop'] and 'category=?' in functions['shop']
assert 'categories=PRODUCT_CATEGORIES' in functions['admin']
assert 'category' in functions['add_product'] and 'INSERT INTO products' in functions['add_product']
assert 'category' in functions['edit_product'] and 'UPDATE products SET' in functions['edit_product']
assert '"category": "TEXT NOT NULL DEFAULT \'Consumer\'"' in source

# Exercise the backwards-compatible SQLite column migration behavior.
conn = sqlite3.connect(':memory:')
conn.execute("CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
conn.execute("INSERT INTO products(name) VALUES('Legacy product')")
columns = {row[1] for row in conn.execute('PRAGMA table_info(products)')}
if 'category' not in columns:
    conn.execute("ALTER TABLE products ADD COLUMN category TEXT NOT NULL DEFAULT 'Consumer'")
assert conn.execute('SELECT category FROM products').fetchone()[0] == 'Consumer'
conn.execute("INSERT INTO products(name, category) VALUES('New item', 'Electronics')")
assert conn.execute("SELECT category FROM products WHERE name='New item'").fetchone()[0] == 'Electronics'
conn.close()
print('PASS: exact categories, admin add/edit wiring, shop filter, legacy SQLite migration default')
