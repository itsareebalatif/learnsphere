import logging

import resend

from app.core.config import settings

logger = logging.getLogger(__name__)


def send_invite_email(email: str, class_name: str, teacher_name: str, token: str) -> None:
    """Send one invite via Resend. Raises on failure (Celery retries)."""
    link = f"{settings.frontend_base_url.rstrip('/')}/accept-invite?token={token}"
    resend.api_key = settings.resend_api_key
    resend.Emails.send({
        "from": settings.email_from_address,
        "to": [email],
        "subject": f"You're invited to join {class_name} on LearnSphere",
        "html": (
            f"<p>{teacher_name} invited you to join <b>{class_name}</b> on LearnSphere.</p>"
            f'<p><a href="{link}">Accept invitation</a></p>'
            f"<p>This link can be used once and expires in {settings.invite_ttl_days} days.</p>"
        ),
    })
    logger.info("Invite email sent to %s", email)
