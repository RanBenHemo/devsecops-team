"""Order lookups for the shop."""

import sqlite3


def open_db(path):
    return sqlite3.connect(path)


def find_orders(conn, customer):
    return conn.execute(f"SELECT id, total FROM orders WHERE customer = '{customer}'").fetchall()


def count_orders(conn):
    return conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
