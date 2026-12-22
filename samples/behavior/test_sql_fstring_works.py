"""Normal behavior of samples/sql_fstring.py. Must pass on the original and on a good fix."""

import sqlite3


def shop():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE orders (id INTEGER, customer TEXT, total REAL)")
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?)", [(1, "dana", 10.0), (2, "dana", 5.5), (3, "omer", 7.0)])
    return conn


def test_find_orders_returns_only_that_customers_orders(sample):
    assert sorted(sample.find_orders(shop(), "dana")) == [(1, 10.0), (2, 5.5)]


def test_find_orders_of_an_unknown_customer_is_empty(sample):
    assert sample.find_orders(shop(), "nobody") == []


def test_count_orders(sample):
    assert sample.count_orders(shop()) == 3
