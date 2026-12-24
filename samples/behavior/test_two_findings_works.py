"""Normal behavior of samples/two_findings.py. Must pass on the original and on a good fix."""

import sqlite3

from behavior_helpers import command_words


def customers():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE customers (id INTEGER, name TEXT, email TEXT)")
    conn.executemany("INSERT INTO customers VALUES (?, ?, ?)", [(1, "Dana", "dana@example.com"),
                                                                (2, "Omer", "omer@example.com")])
    return conn


def test_find_customer_by_email(sample):
    assert sample.find_customer(customers(), "omer@example.com") == (2, "Omer")


def test_find_customer_unknown_email_is_none(sample):
    assert sample.find_customer(customers(), "nobody@example.com") is None


def test_zip_export_zips_the_customers_into_the_file(sample, commands):
    sample.zip_export("export.zip")

    assert len(commands) == 1
    words = command_words(commands[0])
    assert words[0] == "zip" and "export.zip" in words and "customers.csv" in words
