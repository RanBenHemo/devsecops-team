"""Customer tools for the support team."""

import os


def find_customer(conn, email):
    return conn.execute("SELECT id, name FROM customers WHERE email = '" + email + "'").fetchone()


def zip_export(out_file):
    os.system("zip -q " + out_file + " customers.csv")
