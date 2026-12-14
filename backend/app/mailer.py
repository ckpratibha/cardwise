"""
CardWise — Transactional Email Helper (Password Resets).

Supports:
  1. Resend REST API (`RESEND_API_KEY`) via `httpx` — recommended for cloud SaaS
  2. Standard SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`) via `smtplib`
  3. Local dev fallback (logs reset link cleanly to stdout when neither provider is set)
"""

from email.message import EmailMessage
import logging
import smtplib
from typing import Tuple
import httpx

from . import config

logger = logging.getLogger("cardwise.mailer")


def send_password_reset_email(to_email: str, full_name: str, reset_url: str) -> Tuple[bool, str]:
    """
    Send a password reset email. Returns `(delivered, provider)`.
    Never raises unhandled exceptions so auth endpoints stay timing-safe.
    """
    greeting = f"Hi {full_name}," if full_name else "Hi,"
    subject = "Reset your CardWise password"
    expire_mins = config.PASSWORD_RESET_EXPIRE_MINUTES

    text_body = (
        f"{greeting}\n\n"
        "We received a request to reset your CardWise account password.\n"
        f"Click the link below within {expire_mins} minutes to choose a new password:\n\n"
        f"{reset_url}\n\n"
        "If you did not request a password reset, you can safely ignore this email — "
        "your password and credit card data remain untouched.\n\n"
        "— CardWise Security Team\n"
    )

    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 520px; margin: 0 auto; padding: 24px; background: #0f172a; color: #e2e8f0; border-radius: 16px;">
      <h2 style="margin: 0 0 12px; color: #ffffff;">Reset your CardWise password</h2>
      <p style="font-size: 14px; line-height: 1.6; color: #cbd5e1;">{greeting}</p>
      <p style="font-size: 14px; line-height: 1.6; color: #cbd5e1;">
        We received a request to reset your CardWise password. Use the button below within
        <strong>{expire_mins} minutes</strong> to set a new password:
      </p>
      <div style="margin: 24px 0;">
        <a href="{reset_url}"
           style="display: inline-block; padding: 12px 24px; background: #2563eb; color: #ffffff; text-decoration: none; border-radius: 10px; font-weight: 600; font-size: 14px;">
          Reset Password
        </a>
      </div>
      <p style="font-size: 12px; color: #94a3b8; word-break: break-all;">
        Or paste this link into your browser:<br />{reset_url}
      </p>
      <hr style="border: 0; border-top: 1px solid #1e293b; margin: 20px 0;" />
      <p style="font-size: 12px; color: #64748b; margin: 0;">
        If you didn't request this, you can safely ignore this email.
      </p>
    </div>
    """.strip()

    # Provider 1: Resend HTTP API
    if config.RESEND_API_KEY:
        try:
            resp = httpx.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {config.RESEND_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": config.MAIL_FROM_ADDRESS,
                    "to": [to_email],
                    "subject": subject,
                    "text": text_body,
                    "html": html_body,
                },
                timeout=12.0,
            )
            if 200 <= resp.status_code < 300:
                return True, "resend"
            logger.error("Resend email delivery failed (%s): %s", resp.status_code, resp.text[:250])
            return False, "resend_error"
        except Exception as exc:
            logger.error("Resend request error: %s", exc)
            return False, "resend_error"

    # Provider 2: Standard SMTP (STARTTLS on 587 or SSL on 465)
    if config.SMTP_HOST:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = config.MAIL_FROM_ADDRESS
            msg["To"] = to_email
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")

            if config.SMTP_PORT == 465:
                with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=12) as smtp:
                    if config.SMTP_USER and config.SMTP_PASSWORD:
                        smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
                    smtp.send_message(msg)
            else:
                with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=12) as smtp:
                    smtp.starttls()
                    if config.SMTP_USER and config.SMTP_PASSWORD:
                        smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
                    smtp.send_message(msg)
            return True, "smtp"
        except Exception as exc:
            logger.error("SMTP password reset delivery error: %s", exc)
            return False, "smtp_error"

    # Local Dev Fallback
    logger.warning("[CardWise Dev Mailer] Password reset link for %s: %s", to_email, reset_url)
    return False, "dev_console"
