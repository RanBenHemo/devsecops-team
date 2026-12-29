# CWE-89 SQL Injection

- source: https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html
- checked: 2026-12-29
- rules: sql_concat, B608

## problem

Text from outside is joined into the SQL string, with +, an f-string or format(). The database
cannot tell the value from the query, so the text can change what the query does: read or change
rows that it should not reach.

## fix

Keep the SQL text fixed and bind every value as a parameter, for example in sqlite3:
execute("SELECT id FROM users WHERE name = ?", (name,)). Do not escape quotes by hand. A table or
column name cannot be a parameter: choose it from a fixed list in the code.

## safe

A query of constant text only is safe, and so is a query that binds all its values as parameters.
Binding does not check permissions: the code must still decide who may see the rows.
