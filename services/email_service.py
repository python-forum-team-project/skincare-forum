from os import environ
from smtplib import SMTP, SMTPException
from email.message import EmailMessage
from ssl import create_default_context
from logging import warning
from data.database import read_query


SMTP_HOST = environ.get('SMTP_HOST', 'smtp.gmail.com')
SMTP_PORT = int(environ.get('SMTP_PORT', '587'))
SMTP_EMAIL = environ.get('SMTP_EMAIL')
SMTP_PASSWORD = environ.get('SMTP_PASSWORD')


def send_email(recipient: str, subject: str, body: str) -> bool:
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        return False

    message = EmailMessage()
    message['From'] = SMTP_EMAIL
    message['To'] = recipient
    message['Subject'] = subject
    message.set_content(body)

    try:
        with SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.starttls(context=create_default_context())
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.send_message(message)

    except (SMTPException, OSError):
        warning('Failed to send email.')
        return False

    return True


def get_pending_registration(email: str) -> tuple[int, int] | None:
    rows = read_query('''SELECT registration_id, GREATEST(0, TIMESTAMPDIFF(SECOND, UTC_TIMESTAMP(), last_sent_at + INTERVAL 60 SECOND)) FROM pending_registrations WHERE email = ? AND expires_at > UTC_TIMESTAMP()''',
                      (email,)
                      )

    return rows[0] if rows else None


def get_check_email_registration(session: dict) -> tuple[str, int, int] | None:
    pending = session.get('pending_registration')

    if pending is None:
        return None

    registration = get_pending_registration(pending['email'])

    if registration is None or registration[0] != pending['id']:
        session.pop('pending_registration', None)
        session.pop('check_email_message', None)
        return None

    registration_id, resend_seconds = registration
    return pending['email'], registration_id, resend_seconds
