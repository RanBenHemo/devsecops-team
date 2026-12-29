# CWE-95 Eval Injection

- source: https://cwe.mitre.org/data/definitions/95.html
- checked: 2026-12-29
- rules: B307

## problem

eval() runs its text as Python code. If the text comes from outside, whoever sent it can run any
code with the rights of our program: read files, change data and leave no record.

## fix

Write the code without eval: convert the text to the type you expect, for example with int() or
float(), and refuse anything else. ast.literal_eval reads only plain values and runs no code, but
very nested text can still use up the memory, so the source advises against it for text from
outside.

## safe

A list of forbidden words is not enough, because some dangerous text will pass it. Allow only text
of a known form. eval of a constant that is written in the code gets no text from outside.
