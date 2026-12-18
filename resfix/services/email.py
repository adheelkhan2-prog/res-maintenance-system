"""Email notifications over SMTP (any provider: Gmail, Outlook, SendGrid, Mailgun SMTP relay...).

Without MAIL_SERVER configured the message is written to the application log instead, so the app
works the same in development and tests. Sending runs on a background thread so a slow mail server
never slows the page down.
"""
import smtplib
import threading
from email.message import EmailMessage

from flask import current_app


def _send(app, msg):
    with app.app_context():
        cfg = app.config
        try:
            with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=15) as smtp:
                if cfg["MAIL_USE_TLS"]:
                    smtp.starttls()
                if cfg["MAIL_USERNAME"]:
                    smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                smtp.send_message(msg)
        except Exception:
            app.logger.exception("Email to %s failed", msg["To"])


def send_email(to, subject, body):
    app = current_app._get_current_object()
    msg = EmailMessage()
    msg["From"] = app.config["MAIL_DEFAULT_SENDER"]
    msg["To"] = to
    msg["Subject"] = f"[{app.config['APP_NAME']}] {subject}"
    msg.set_content(body + "\n\n--\nResFix maintenance requests. You can turn these emails off on your profile page.")

    if not app.config.get("MAIL_SERVER"):
        app.logger.info("Email (not sent, MAIL_SERVER unset) to %s: %s\n%s", to, subject, body)
        return False
    if app.testing:
        return True
    threading.Thread(target=_send, args=(app, msg), daemon=True).start()
    return True
