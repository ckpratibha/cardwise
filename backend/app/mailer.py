"""
CardWise — Transactional Email Helper (Password Resets).

Supports:
  1. Resend REST API (`RESEND_API_KEY`) via `httpx` — recommended for cloud SaaS
  2. Standard SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`) via `smtplib`
  3. Local dev fallback (logs reset link cleanly to stdout when neither provider is set)
"""

from email.message import EmailMessage
from email.utils import parseaddr
import logging
import smtplib
from typing import Tuple
import httpx

from . import config

logger = logging.getLogger("cardwise.mailer")


def is_email_delivery_configured() -> bool:
    """Return True only when a real transactional email provider (Brevo, Resend, or SMTP) is configured."""
    return bool(config.BREVO_API_KEY or config.RESEND_API_KEY or config.SMTP_HOST)


def send_payment_reminder_email(
    to_email: str,
    full_name: str,
    card_label: str,
    last4: str,
    due_date_str: str,
    days_before: int,
    status_label: str = "Payment due soon",
) -> Tuple[bool, str]:
    """Send a privacy-safe payment due reminder email (no financial amounts included by default)."""
    greeting = f"Hi {full_name}," if full_name else "Hi,"
    subject = f"CardWise Payment Reminder — {card_label} ending {last4}"
    day_phrase = "1 day" if days_before == 1 else f"{days_before} days"

    text_body = (
        f"{greeting}\n\n"
        f"This is your {day_phrase} advance payment reminder from CardWise.\n\n"
        f"Card: {card_label} (ending {last4})\n"
        f"Payment Due Date: {due_date_str} (UAE time)\n"
        f"Current Status: {status_label}\n\n"
        "Open CardWise to review your remaining payment due and mark it as paid once settled.\n"
        "You can change or pause email reminders anytime in CardWise > Rules & Budgets > Payment Reminders.\n\n"
        "— CardWise\n"
    )
    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 520px; margin: 0 auto; padding: 24px; background: #0f172a; color: #e2e8f0; border-radius: 16px;">
      <h2 style="margin: 0 0 12px; color: #ffffff;">CardWise Payment Reminder</h2>
      <p style="font-size: 14px; line-height: 1.6; color: #cbd5e1;">{greeting}</p>
      <p style="font-size: 14px; line-height: 1.6; color: #cbd5e1;">
        Your credit card payment due date is approaching ({day_phrase} advance reminder):
      </p>
      <div style="margin: 16px 0; padding: 14px 18px; background: #1e293b; border-radius: 12px; border: 1px solid #334155;">
        <p style="margin: 0 0 6px; font-size: 15px; font-weight: 700; color: #ffffff;">{card_label} (ending {last4})</p>
        <p style="margin: 0 0 4px; font-size: 13px; color: #94a3b8;">Due date: <strong style="color: #fbbf24;">{due_date_str}</strong> (UAE time)</p>
        <p style="margin: 0; font-size: 13px; color: #94a3b8;">Status: {status_label}</p>
      </div>
      <p style="font-size: 13px; color: #94a3b8;">
        For your privacy, exact statement amounts are hidden in reminder emails. Sign in to CardWise to check your balance or confirm payment.
      </p>
    </div>
    """.strip()
    return send_transactional_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        dev_log_hint=f"{card_label} *{last4} due {due_date_str}",
    )


def send_transactional_email(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    dev_log_hint: str = "",
) -> Tuple[bool, str]:
    """
    Send a transactional email via Resend HTTP API or standard SMTP (Gmail / Outlook / custom).
    Returns `(delivered, provider)`. Never raises unhandled exceptions.
    """
    # Provider 1: Brevo Transactional Email HTTP API (HTTPS 443 — works on Railway Free/Trial & with free Gmail sender!)
    if config.BREVO_API_KEY:
        try:
            from_name, from_email = parseaddr(config.MAIL_FROM_ADDRESS)
            if not from_email:
                from_email = config.MAIL_FROM_ADDRESS.strip()
            sender_obj = {"email": from_email}
            if from_name:
                sender_obj["name"] = from_name
            else:
                sender_obj["name"] = "CardWise"

            resp = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": config.BREVO_API_KEY,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "sender": sender_obj,
                    "to": [{"email": to_email}],
                    "subject": subject,
                    "textContent": text_body,
                    "htmlContent": html_body,
                },
                timeout=12.0,
            )
            if 200 <= resp.status_code < 300:
                return True, "brevo"
            logger.error("Brevo email delivery failed (%s): %s", resp.status_code, resp.text[:250])
            return False, "brevo_error"
        except Exception as exc:
            logger.error("Brevo request error: %s", exc)
            return False, "brevo_error"

    # Provider 2: Resend HTTP API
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

    # Provider 2: Standard SMTP (STARTTLS on 587 or SSL on 465 — works with free Gmail App Password)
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
            logger.error("SMTP email delivery error: %s", exc)
            return False, "smtp_error"

    # Local Dev Fallback
    logger.warning("[CardWise Dev Mailer] %s -> %s: %s", subject, to_email, dev_log_hint or text_body[:200])
    return False, "dev_console"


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

    return send_transactional_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        dev_log_hint=reset_url,
    )


def send_forwarding_verification_email(
    to_email: str,
    full_name: str,
    original_subject: str,
    verification_url: str = "",
    confirmation_code: str = "",
    raw_excerpt: str = "",
) -> Tuple[bool, str]:
    """
    Relay a Gmail / Outlook forwarding confirmation code & link to the CardWise user's
    registered email so they can complete 1-click Auto-Forward setup seamlessly.
    """
    greeting = f"Hi {full_name}," if full_name else "Hi,"
    subject = "Confirm your Gmail Auto-Forwarding for CardWise"

    lines = [
        greeting,
        "",
        "Your email provider sent a forwarding verification request to your private CardWise inbox.",
        "",
    ]
    if confirmation_code:
        lines.append(f"Confirmation Code: {confirmation_code}")
    if verification_url:
        lines.append(f"Verification Link: {verification_url}")
    if not confirmation_code and not verification_url and raw_excerpt:
        lines.append(raw_excerpt)
    lines.extend([
        "",
        f"Original Subject: {original_subject}",
        "",
        "Click the verification link (or paste the code in Gmail Settings -> Forwarding) to activate automatic bank statement imports.",
        "",
        "— CardWise",
    ])
    text_body = "\n".join(lines)

    code_block = (
        f'<div style="margin: 16px 0; padding: 14px 18px; background: #1e293b; border-radius: 10px; font-size: 18px; font-weight: 700; letter-spacing: 2px; color: #38bdf8; text-align: center;">{confirmation_code}</div>'
        if confirmation_code
        else ""
    )
    btn_block = (
        f'<div style="margin: 20px 0;"><a href="{verification_url}" style="display: inline-block; padding: 12px 24px; background: #2563eb; color: #ffffff; text-decoration: none; border-radius: 10px; font-weight: 600; font-size: 14px;">Confirm Auto-Forwarding</a></div>'
        if verification_url
        else ""
    )
    excerpt_block = (
        f'<p style="font-size: 12px; color: #94a3b8; white-space: pre-wrap;">{raw_excerpt}</p>'
        if (not confirmation_code and not verification_url and raw_excerpt)
        else ""
    )

    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 520px; margin: 0 auto; padding: 24px; background: #0f172a; color: #e2e8f0; border-radius: 16px;">
      <h2 style="margin: 0 0 12px; color: #ffffff;">Confirm Gmail Auto-Forwarding</h2>
      <p style="font-size: 14px; line-height: 1.6; color: #cbd5e1;">{greeting}</p>
      <p style="font-size: 14px; line-height: 1.6; color: #cbd5e1;">
        Your email provider sent a forwarding verification request to your private CardWise statement inbox.
      </p>
      {code_block}
      {btn_block}
      {excerpt_block}
      <hr style="border: 0; border-top: 1px solid #1e293b; margin: 20px 0;" />
      <p style="font-size: 12px; color: #64748b; margin: 0;">
        Original subject: {original_subject}
      </p>
    </div>
    """.strip()

    return send_transactional_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        dev_log_hint=f"code={confirmation_code} url={verification_url}",
    )
