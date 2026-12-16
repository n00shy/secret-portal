import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")


def send_invitation(email: str, token: str) -> None:
    # The token goes in the URL fragment, which browsers never send to the server.
    link = f"{settings.app_url.rstrip('/')}/#invite={token}"
    if not settings.smtp_host:
        if settings.environment != "development":
            raise RuntimeError("SMTP is not configured.")
        logger.warning("SMTP not configured. Invitation link for %s: %s", email, link)
        return

    message = EmailMessage()
    message["Subject"] = "Your Secret Portal invitation"
    message["From"] = settings.smtp_from or settings.smtp_user
    message["To"] = email
    message.set_content(
        "You have been invited to Secret Portal.\n\n"
        f"{link}\n\n"
        "The link is valid for 24 hours and works once."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user and settings.smtp_password:
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        smtp.send_message(message)
