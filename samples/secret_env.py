"""Settings for the mail sender."""

import os

SMTP_HOST = os.environ.get("SMTP_HOST", "localhost")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
api_token = os.getenv("MAIL_API_TOKEN")


def smtp_settings():
    return {"host": SMTP_HOST, "password": SMTP_PASSWORD, "token": api_token}
