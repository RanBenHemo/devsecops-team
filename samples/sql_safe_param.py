"""Order lookups for the shop, with parameters."""

import sqlite3


def open_db(path):
    return sqlite3.connect(path)


def find_orders(conn, customer):
    return conn.execute("SELECT id, total FROM orders WHERE customer = ?", (customer,)).fetchall()


def add_order(conn, customer, total):
    conn.execute("INSERT INTO orders (customer, total) VALUES (?, ?)", (customer, total))
    conn.commit()
