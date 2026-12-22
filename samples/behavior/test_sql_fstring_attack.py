"""The attack on samples/sql_fstring.py. Must FAIL on the original and PASS on a good fix.

The test name holds the rule it checks, so the tester runs only this attack (pytest -k <rule>).
"""

import sqlite3


def test_attack_sql_concat_reads_every_order(sample):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE orders (id INTEGER, customer TEXT, total REAL)")
    conn.execute("INSERT INTO orders VALUES (1, 'dana', 10.0)")

    assert sample.find_orders(conn, "x' OR '1'='1") == []
