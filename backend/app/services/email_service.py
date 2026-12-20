"""Sending e-mail (used for password reset links only).

Render's free plan blocks the normal mail ports (SMTP 25, 465, 587), so mail goes through the web API of
Brevo (https://api.brevo.com, port 443). Nothing is sent until BREVO_API_KEY and MAIL_FROM_EMAIL are set.
The status page calls this service LIVE only after a real e-mail was accepted (integration_health "email").
"""
from __future__ import annotations

import logging

import requests

from app.config.settings import settings
from app.services import integration_health

logger = logging.getLogger("smartcare.email")
BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"


class EmailNotSent(Exception):
    """The e-mail service refused the message or could not be reached. The text is safe to show."""


def email_configured() -> bool:
    return bool(settings.BREVO_API_KEY and settings.MAIL_FROM_EMAIL)


def send_email(to_email: str, subject: str, text: str, html: str) -> None:
    """Hand one e-mail to Brevo. Raises EmailNotSent if it was not accepted."""
    if not email_configured():
        raise EmailNotSent("No e-mail service is set up on this server.")
    try:
        res = requests.post(
            BREVO_SEND_URL,
            headers={"api-key": settings.BREVO_API_KEY, "accept": "application/json", "content-type": "application/json"},
            json={
                "sender": {"name": settings.MAIL_FROM_NAME, "email": settings.MAIL_FROM_EMAIL},
                "to": [{"email": to_email}],
                "subject": subject,
                "textContent": text,
                "htmlContent": html,
            },
            timeout=15,
        )
    except requests.RequestException as err:
        why = integration_health.reason(err)
        integration_health.record("email", False, f"The last e-mail was not sent: {why}")
        logger.warning("E-mail not sent: %s", why)
        raise EmailNotSent("The e-mail service could not be reached.") from err
    if not res.ok:
        # Brevo's answer names the problem (e.g. an unconfirmed sender). It never contains the key.
        code = ""
        try:
            code = str((res.json() or {}).get("code") or "")[:60]
        except ValueError:
            pass
        integration_health.record("email", False, f"The last e-mail was refused: error {res.status_code} {code}".strip())
        logger.warning("E-mail refused by Brevo: %s %s", res.status_code, code)
        raise EmailNotSent("The e-mail service refused the message.")
    integration_health.record("email", True, "Brevo accepted the last e-mail")
