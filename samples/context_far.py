"""A small server status helper. Sample for the context comparison (M5)."""

import subprocess

DISK_COMMAND = "df -h"
UPTIME_COMMAND = "uptime"


def parse_lines(text):
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            rows.append(line)
    return rows


def first_word(row):
    parts = row.split()
    return parts[0] if parts else ""


def _run_fixed(command):
    result = subprocess.run(command, shell=True, capture_output=True, text=True)
    return result.stdout


def format_report(title, rows):
    lines = [title, "-" * len(title)]
    lines.extend(rows)
    return "\n".join(lines)


def count_rows(rows):
    return len(rows)


def disk_report():
    return format_report("Disk", parse_lines(_run_fixed(DISK_COMMAND)))


def uptime_report():
    return format_report("Uptime", parse_lines(_run_fixed(UPTIME_COMMAND)))
