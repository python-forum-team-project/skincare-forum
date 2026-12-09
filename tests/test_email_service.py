import unittest
from smtplib import SMTPAuthenticationError
from unittest.mock import call, patch

from services import email_service


@patch('services.email_service.SMTP_EMAIL', 'sender@example.com')
@patch('services.email_service.SMTP_PASSWORD', 'test-app-password')
@patch('services.email_service.SMTP')
class SendEmail_Should(unittest.TestCase):

    @patch('services.email_service.SMTP_HOST', 'smtp.example.com')
    @patch('services.email_service.SMTP_PORT', 587)
    @patch('services.email_service.create_default_context')
    def test_sendsEmail_afterStartingTls(self, mock_context, mock_smtp):
        server = mock_smtp.return_value.__enter__.return_value

        self.assertTrue(email_service.send_email('user@example.com', 'Verify email', 'Follow the verification link.'))

        mock_smtp.assert_called_once_with('smtp.example.com', 587, timeout=15)
        server.send_message.assert_called_once()
        message = server.send_message.call_args.args[0]
        self.assertEqual('sender@example.com', message['From'])
        self.assertEqual('user@example.com', message['To'])
        self.assertEqual('Verify email', message['Subject'])
        self.assertEqual('Follow the verification link.', message.get_content().strip())
        self.assertEqual([call.starttls(context=mock_context.return_value),
                          call.login('sender@example.com', 'test-app-password'),
                          call.send_message(message)], server.method_calls)

    def test_doesNotConnect_whenConfigurationIsMissing(self, mock_smtp):
        for name in ('SMTP_EMAIL', 'SMTP_PASSWORD'):
            with self.subTest(name=name), patch.object(email_service, name, None):
                self.assertFalse(email_service.send_email('user@example.com', 'Verify email', 'Verification link'))

        mock_smtp.assert_not_called()

    def test_returnsFalse_whenAuthenticationFails(self, mock_smtp):
        server = mock_smtp.return_value.__enter__.return_value
        server.login.side_effect = SMTPAuthenticationError(535, b'Authentication failed')

        with self.assertLogs(level='WARNING'):
            self.assertFalse(email_service.send_email('user@example.com', 'Verify email', 'Verification link'))

        server.send_message.assert_not_called()

    def test_returnsFalse_whenConnectionFails(self, mock_smtp):
        mock_smtp.side_effect = OSError('Connection failed')

        with self.assertLogs(level='WARNING'):
            self.assertFalse(email_service.send_email('user@example.com', 'Verify email', 'Verification link'))
