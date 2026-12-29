# CWE-78 OS Command Injection

- source: https://cheatsheetseries.owasp.org/cheatsheets/OS_Command_Injection_Defense_Cheat_Sheet.html
- checked: 2026-12-29
- rules: shell_injection, B602, B605

## problem

The command is one string that a shell reads (shell=True or os.system), and part of it comes from
outside. Characters such as ; | & let that text start another command, with the rights of our
program.

## fix

Smallest change: call subprocess.run with a list, one item per word, and without shell=True, so no
shell reads the text. Keep the same command. Put -- before the value if the program supports it.
Better, when a larger change is allowed: use a Python function and run no command, and allow only
values of a known form.

## safe

A command made only of constants in the code is safe: no text from outside reaches it. A list
without shell=True stops a second command, but not an extra option: a value that starts with -
can still change what the program does.
