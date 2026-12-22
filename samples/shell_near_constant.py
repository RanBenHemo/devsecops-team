"""Show how much disk space is free."""

import subprocess


def disk_report():
    cmd = "df -h / | tail -n 1"
    print("Checking free disk space")
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return result.stdout.strip()
