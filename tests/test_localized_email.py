import unittest
from hashlib import sha256
from smtplib import SMTPException
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from common.translations import get_translations
from services import email_service

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.api import user_routers
    from routers.web import web_user_routers
    from services import users_service


EMAIL = 'fixture@example.com'
FIRST_NAME = 'Test Name'
TOKEN = 'a' * 43
TOKEN_HASH = sha256(TOKEN.encode()).hexdigest()
REGISTRATION = {'first_name': FIRST_NAME, 'last_name': 'Example', 'email': EMAIL,
                'username': 'fixture', 'password': 'fixture-password'}
RESET = {'token': TOKEN, 'new_password': 'fixture-new-password', 'confirm_password': 'fixture-new-password'}


class LocalizedEmail_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.mount('/static', StaticFiles(directory='static'), name='static')
        app.include_router(web_user_routers.web_user_router)
        app.include_router(user_routers.user_router)
        self.client = TestClient(SessionMiddleware(app, secret_key='test-email-session'), follow_redirects=False)
        self.addCleanup(self.client.close)
        self.csrf = self.client.get('/register').context['csrf_token']
        self.smtp = self.enterContext(patch.object(email_service, 'SMTP'))
        self.send = self.smtp.return_value.__enter__.return_value.send_message
        self.enterContext(patch.multiple(email_service, SMTP_EMAIL='sender@example.com', SMTP_PASSWORD='test-smtp'))
        self.enterContext(patch.object(email_service, 'read_query', return_value=[(5, 0)]))
        self.enterContext(patch.multiple(users_service, APP_BASE_URL='https://example.com',
                                          EMAIL_VERIFICATION_EXPIRE_MINUTES=47, PASSWORD_RESET_EXPIRE_MINUTES=23))
        self.enterContext(patch.object(users_service, 'token_urlsafe', return_value=TOKEN))
        self.enterContext(patch.object(users_service, 'hash_password', return_value='fixture-hash'))
        self.read = self.enterContext(patch.object(users_service, 'read_query'))
        self.insert = self.enterContext(patch.object(users_service, 'insert_query'))
        self.update = self.enterContext(patch.object(users_service, 'update_query', return_value=1))
        self.connection = self.enterContext(patch.object(users_service, '_get_connection'))
        self.conn = self.connection.return_value.__enter__.return_value
        self.cursor = self.conn.cursor.return_value

    def assert_email(self, language, kind, **values):
        self.send.assert_called_once()
        message = self.send.call_args.args[0]
        expected = get_translations(language)['emails']
        self.assertEqual(EMAIL, message['To'])
        self.assertEqual(expected[kind + '_subject'], message['Subject'])
        self.assertEqual(expected[kind + '_body'].format(first_name=FIRST_NAME, **values) + '\n',
                         message.get_content())
        self.assertIn(FIRST_NAME, message.get_content())
        for value in values.values():
            self.assertIn(str(value), message.get_content())
        self.send.reset_mock()

    def test_registrationSendsVerification_inSelectedLanguage(self):
        for language in ('en', 'bg', 'de', 'unsupported'):
            with self.subTest(language=language):
                self.client.cookies.set('language', language)
                self.read.side_effect = [[], []]

                response = self.client.post('/register', data={**REGISTRATION, 'csrf_token': self.csrf})

                self.assertEqual(303, response.status_code)
                self.assertEqual('/check-email', response.headers['location'])
                self.assertEqual((TOKEN_HASH, 47), self.insert.call_args.args[1][-2:])
                self.assert_email(language, 'verification', verification_link=f'https://example.com/verify-email?token={TOKEN}',
                                  expiry_minutes=47)

    def test_bothResendRoutesUseCurrentLanguage_afterRegistration(self):
        self.read.side_effect = [[], []]
        self.client.cookies.set('language', 'en')
        self.assertEqual(303, self.client.post('/register', data={**REGISTRATION, 'csrf_token': self.csrf}).status_code)
        self.send.reset_mock()
        self.read.side_effect = None
        self.read.return_value = [(5, FIRST_NAME, EMAIL, 'old-token-hash')]

        for path in ('/check-email/resend', '/resend-verification'):
            for language in ('bg', 'de', 'en'):
                with self.subTest(path=path, language=language):
                    self.client.cookies.set('language', language)

                    response = self.client.post(path, data={'email': EMAIL, 'csrf_token': self.csrf})

                    self.assertEqual(303, response.status_code)
                    self.assertIn('INTERVAL 60 SECOND', self.update.call_args.args[0])
                    self.assertNotIn('SET expires_at', self.update.call_args.args[0])
                    self.assert_email(language, 'verification',
                                      verification_link=f'https://example.com/verify-email?token={TOKEN}',
                                      expiry_minutes=47)

    def test_registrationSmtpFailure_removesToken_andRendersLocalizedError(self):
        self.client.cookies.set('language', 'bg')
        self.read.side_effect = [[], []]
        self.send.side_effect = SMTPException('mock delivery failure')

        with self.assertLogs(level='WARNING'):
            response = self.client.post('/register', data={**REGISTRATION, 'csrf_token': self.csrf})

        self.assertEqual(303, response.status_code)
        self.assertEqual('/register', response.headers['location'])
        self.assertIn('DELETE', self.update.call_args.args[0])
        self.assertEqual((TOKEN_HASH,), self.update.call_args.args[1])
        self.assert_email('bg', 'verification', verification_link=f'https://example.com/verify-email?token={TOKEN}',
                          expiry_minutes=47)
        page = self.client.get('/register')
        self.assertIn('Имейлът за потвърждение не можа да бъде изпратен. Опитай отново.', page.text)
        self.assertNotIn(TOKEN, page.text)

    def test_passwordResetRequestAndConfirmation_useSelectedLanguage_afterCommit(self):
        def send_after_commit(message):
            self.conn.commit.assert_called_once_with()
            self.conn.rollback.assert_not_called()

        self.send.side_effect = send_after_commit
        for language in ('en', 'bg', 'de'):
            with self.subTest(language=language):
                self.client.cookies.set('language', language)
                self.conn.commit.reset_mock()
                self.cursor.fetchone.side_effect = [(4, FIRST_NAME, EMAIL), None]

                requested = self.client.post('/forgot-password', data={'email': EMAIL, 'csrf_token': self.csrf})

                self.assertEqual(303, requested.status_code)
                self.assertEqual('/forgot-password', requested.headers['location'])
                self.assertEqual((4, TOKEN_HASH, 23), self.cursor.execute.call_args.args[1])
                self.assert_email(language, 'password_reset', reset_link=f'https://example.com/reset-password?token={TOKEN}',
                                  expiry_minutes=23)

                self.conn.commit.reset_mock()
                self.read.side_effect = [[(4,)], [(4,)]]
                self.cursor.fetchone.side_effect = [(FIRST_NAME, EMAIL)]
                self.cursor.rowcount = 1

                confirmed = self.client.post('/reset-password', data={**RESET, 'csrf_token': self.csrf})

                self.assertEqual(303, confirmed.status_code)
                self.assertEqual('/login', confirmed.headers['location'])
                self.assertEqual(('DELETE FROM user_sessions WHERE user_id = ?', (4,)), self.cursor.execute.call_args.args)
                self.assert_email(language, 'password_reset_notification')

    def test_restEmailActionsUseEnglish_evenWithGermanCookie(self):
        self.client.cookies.set('language', 'de')
        self.read.side_effect = [[], []]
        self.assertEqual(202, self.client.post('/users', json=REGISTRATION).status_code)
        verification_link = f'https://example.com/verify-email?token={TOKEN}'
        self.assert_email('en', 'verification', verification_link=verification_link, expiry_minutes=47)

        self.read.side_effect = None
        self.read.return_value = [(5, FIRST_NAME, EMAIL, 'old-token-hash')]
        self.assertEqual(202, self.client.post('/users/resend-verification', json={'email': EMAIL}).status_code)
        self.assert_email('en', 'verification', verification_link=verification_link, expiry_minutes=47)

        self.cursor.fetchone.side_effect = [(4, FIRST_NAME, EMAIL), None]
        self.assertEqual(202, self.client.post('/users/forgot-password', json={'email': EMAIL}).status_code)
        self.assert_email('en', 'password_reset', reset_link=f'https://example.com/reset-password?token={TOKEN}',
                          expiry_minutes=23)

        self.read.return_value = [(4,)]
        self.cursor.fetchone.side_effect = [(FIRST_NAME, EMAIL)]
        self.cursor.rowcount = 1
        self.assertEqual(200, self.client.post('/users/reset-password', json=RESET).status_code)
        self.assert_email('en', 'password_reset_notification')
