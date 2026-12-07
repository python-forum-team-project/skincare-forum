from os import environ
from smtplib import SMTP, SMTPException
from email.message import EmailMessage
from ssl import create_default_context
from logging import warning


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