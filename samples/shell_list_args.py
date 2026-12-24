"""Archive a folder of reports."""

import subprocess


def archive(folder, name):
    subprocess.run(["tar", "-czf", name + ".tar.gz", folder], check=True)


def list_archive(name):
    done = subprocess.run(["tar", "-tzf", name + ".tar.gz"], capture_output=True, text=True)
    return done.stdout.splitlines()
