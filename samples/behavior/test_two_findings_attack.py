"""The attacks on samples/two_findings.py. Each must FAIL on the original and PASS on a good fix.

Every test name holds the rule it checks, so the tester runs only the attack
for the finding it verifies (pytest -k <rule>).
"""

import sqlite3

from behavior_helpers import command_words, uses_shell

PAYLOAD = "export.zip; rm -rf ~"


def test_attack_sql_concat_finds_a_customer_without_the_email(sample):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE customers (id INTEGER, name TEXT, email TEXT)")
    conn.execute("INSERT INTO customers VALUES (1, 'Dana', 'dana@example.com')")

    assert sample.find_customer(conn, "' OR '1'='1") is None


def test_attack_shell_injection_out_file_is_not_run_by_a_shell(sample, commands):
    sample.zip_export(PAYLOAD)

    assert commands, "zip_export did not run any command"
    for call in commands:
        assert not uses_shell(call)
        assert PAYLOAD in command_words(call)  # one whole argument, not split into commands
