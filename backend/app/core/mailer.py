import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")


def _send(email: str, subject: str, intro: str, fragment: str, note: str) -> None:
    # The token goes in the URL fragment, which browsers never send to the server.
    link = f"{settings.app_url.rstrip('/')}/#{fragment}"
    if not settings.smtp_host:
        if settings.environment != "development":
            raise RuntimeError("SMTP is not configured.")
        logger.warning("SMTP not configured. Link for %s: %s", email, link)
        return

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.smtp_from or settings.smtp_user
    message["To"] = email
    message.set_content(f"{intro}\n\n{link}\n\n{note}")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user and settings.smtp_password:
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


def send_invitation(email: str, token: str) -> None:
    _send(
        email,
        "Your Secret Portal invitation",
        "You have been invited to Secret Portal.",
        f"invite={token}",
        "The link is valid for 24 hours and works once.",
    )


def send_password_reset(email: str, token: str) -> None:
    _send(
        email,
        "Reset your Secret Portal password",
        "Use this link to choose a new password.",
        f"reset={token}",
        "The link is valid for 30 minutes and works once. Ignore this email if you did not ask for it.",
    )
