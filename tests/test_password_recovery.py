import unittest
from hashlib import sha256
from json import loads
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret', 'SESSION_SECRET': 'test-session-secret'}):
    from main import app as forum_app
    from routers.api import user_routers
    from routers.web import web_user_routers
    from services import users_service

from data.models.user import ForgotPassword, ResetPassword


TOKEN = 'a' * 43
TOKEN_HASH = sha256(TOKEN.encode()).hexdigest()


@patch('services.users_service._get_connection')
class PasswordResetService_Should(unittest.TestCase):

    @patch('services.users_service.delete_expired_password_reset_tokens')
    @patch('services.users_service.send_password_reset_email')
    def test_rollsBackAndDoesNotSend_whenTokenWriteFails(self, mock_send, mock_cleanup, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.side_effect = [(4, 'Test', 'test@example.com'), None]
        cursor.execute.side_effect = [None, None, None, RuntimeError('Token write failed')]

        with self.assertRaises(RuntimeError):
            users_service.forgot_password(ForgotPassword(email='test@example.com'))

        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()
        mock_send.assert_not_called()

    @patch('services.users_service.send_password_reset_notification')
    @patch('services.users_service.read_query', return_value=[])
    def test_rejectsMismatchAndMissingToken_beforeOpeningTransaction(self, mock_read, mock_notify, mock_conn):
        data = ResetPassword(token=TOKEN, new_password='new-password', confirm_password='other-password')

        self.assertEqual((False, 'passwords_do_not_match'), users_service.reset_password(data))
        mock_read.assert_not_called()
        data.confirm_password = data.new_password
        self.assertEqual((False, 'invalid_token'), users_service.reset_password(data))

        self.assertEqual((TOKEN_HASH,), mock_read.call_args.args[1])
        mock_conn.assert_not_called()
        mock_notify.assert_not_called()

    @patch('services.users_service.send_password_reset_notification')
    @patch('services.users_service.read_query', return_value=[(4,)])
    def test_rollsBack_whenUserIsUnavailableDuringReset(self, mock_read, mock_notify, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = None
        data = ResetPassword(token=TOKEN, new_password='new-password', confirm_password='new-password')

        self.assertEqual((False, 'invalid_token'), users_service.reset_password(data))

        cursor.execute.assert_called_once()
        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()
        mock_notify.assert_not_called()

    @patch('services.users_service.read_query', return_value=[(4,)])
    @patch('services.users_service.hash_password', return_value='new-hash')
    @patch('services.users_service.send_password_reset_notification', return_value=True)
    def test_returnsSuccess_whenNotificationIsSent(self, mock_notify, mock_hash, mock_read, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = ('Test', 'test@example.com')
        cursor.rowcount = 1
        data = ResetPassword(token=TOKEN, new_password='new-password', confirm_password='new-password')

        self.assertEqual((True, None), users_service.reset_password(data))

        conn.commit.assert_called_once_with()
        mock_notify.assert_called_once_with('Test', 'test@example.com', language='en')

    @patch('services.users_service.send_password_reset_email', return_value=False)
    @patch('services.users_service.token_urlsafe', return_value=TOKEN)
    @patch('services.users_service.update_query')
    @patch('services.users_service.PASSWORD_RESET_EXPIRE_MINUTES', 45)
    def test_storesHashWithMinuteExpiry_andCleansUpOnSmtpFailure(self, mock_update, mock_token, mock_send, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.side_effect = [(4, 'Test', 'test@example.com'), None]

        self.assertFalse(users_service.forgot_password(ForgotPassword(email='test@example.com')))

        lookup, cooldown, delete, insert = cursor.execute.call_args_list
        self.assertIn('is_email_verified = TRUE AND is_blocked = FALSE AND password_hash != ?', lookup.args[0])
        self.assertEqual(('test@example.com', 'deleted password'), lookup.args[1])
        self.assertIn('created_at > DATE_SUB(UTC_TIMESTAMP(), INTERVAL ? SECOND)', cooldown.args[0])
        self.assertEqual((4, 60), cooldown.args[1])
        self.assertEqual((4,), delete.args[1])
        self.assertIn('UTC_TIMESTAMP(), DATE_ADD(UTC_TIMESTAMP(), INTERVAL ? MINUTE)', insert.args[0])
        self.assertEqual((4, TOKEN_HASH, 45), insert.args[1])
        self.assertEqual((4, TOKEN_HASH), mock_update.call_args.args[1])
        conn.commit.assert_called_once_with()
        mock_send.assert_called_once_with('Test', 'test@example.com', TOKEN, language='en')

    @patch('services.users_service.delete_expired_password_reset_tokens')
    @patch('services.users_service.send_password_reset_email')
    @patch('services.users_service.token_urlsafe')
    def test_preservesRecentToken_duringCooldown(self, mock_token, mock_send, mock_cleanup, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.side_effect = [(4, 'Test', 'test@example.com'), (1,)]

        self.assertFalse(users_service.forgot_password(ForgotPassword(email='test@example.com')))

        self.assertEqual(2, cursor.execute.call_count)
        self.assertEqual((4, 60), cursor.execute.call_args.args[1])
        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()
        mock_token.assert_not_called()
        mock_send.assert_not_called()

    @patch('services.users_service.send_password_reset_email')
    @patch('services.users_service.token_urlsafe', return_value=TOKEN)
    @patch('services.users_service.update_query')
    def test_sendsAfterCommit_whenCooldownHasPassed(self, mock_update, mock_token, mock_send, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.side_effect = [(4, 'Test', 'test@example.com'), None]

        def send_after_commit(first_name, email, token, language):
            conn.commit.assert_called_once_with()
            return True

        mock_send.side_effect = send_after_commit

        self.assertTrue(users_service.forgot_password(ForgotPassword(email='test@example.com')))

        mock_send.assert_called_once_with('Test', 'test@example.com', TOKEN, language='en')
        mock_update.assert_called_once_with('DELETE FROM password_reset_tokens WHERE expires_at <= UTC_TIMESTAMP()')
        conn.rollback.assert_not_called()

    @patch('services.users_service.delete_expired_password_reset_tokens')
    @patch('services.users_service.send_password_reset_email')
    def test_doesNotSend_whenAccountIsUnavailable(self, mock_send, mock_cleanup, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        conn.cursor.return_value.fetchone.return_value = None

        self.assertFalse(users_service.forgot_password(ForgotPassword(email='missing@example.com')))
        conn.rollback.assert_called_once_with()
        mock_send.assert_not_called()

    @patch('services.users_service.read_query', return_value=[(4,)])
    @patch('services.users_service.hash_password', return_value='new-hash')
    @patch('services.users_service.send_password_reset_notification', return_value=False)
    def test_commitsPasswordTokenAndSessionChanges_beforeNotification(self, mock_notify, mock_hash, mock_read, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = ('Test', 'test@example.com')
        cursor.rowcount = 1

        def notification(first_name, email, language):
            conn.commit.assert_called_once_with()
            return False

        mock_notify.side_effect = notification
        data = ResetPassword(token=TOKEN, new_password='new-password', confirm_password='new-password')
        with self.assertLogs(level='WARNING'):
            self.assertEqual((True, None), users_service.reset_password(data))

        self.assertEqual((TOKEN_HASH,), mock_read.call_args.args[1])
        lock, delete, change, revoke = cursor.execute.call_args_list
        self.assertIn('FOR UPDATE', lock.args[0])
        self.assertIn('expires_at > UTC_TIMESTAMP()', delete.args[0])
        self.assertEqual((4, TOKEN_HASH), delete.args[1])
        self.assertEqual(('new-hash', 4), change.args[1])
        self.assertEqual(('DELETE FROM user_sessions WHERE user_id = ?', (4,)), revoke.args)
        conn.rollback.assert_not_called()
        mock_hash.assert_called_once_with('new-password')
        mock_notify.assert_called_once_with('Test', 'test@example.com', language='en')

    @patch('services.users_service.read_query', return_value=[(4,)])
    @patch('services.users_service.hash_password', return_value='new-hash')
    @patch('services.users_service.send_password_reset_notification')
    def test_rollsBackIfTokenWasConsumed_orSessionRevocationFails(self, mock_notify, mock_hash, mock_read, mock_conn):
        conn = mock_conn.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = ('Test', 'test@example.com')
        cursor.rowcount = 0
        data = ResetPassword(token=TOKEN, new_password='new-password', confirm_password='new-password')

        self.assertEqual((False, 'invalid_token'), users_service.reset_password(data))
        mock_hash.assert_not_called()
        conn.rollback.assert_called_once_with()

        cursor.rowcount = 1
        cursor.execute.side_effect = [None, None, None, RuntimeError('Could not revoke sessions')]
        with self.assertRaises(RuntimeError):
            users_service.reset_password(data)
        self.assertEqual(2, conn.rollback.call_count)
        conn.commit.assert_not_called()
        mock_notify.assert_not_called()


class ResetTokenValidity_Should(unittest.TestCase):

    @patch('services.users_service.read_query')
    def test_rejectsMalformedToken_beforeQueryingDatabase(self, mock_read):
        self.assertFalse(users_service.is_password_reset_token_valid('short'))
        mock_read.assert_not_called()

    @patch('services.users_service.read_query', side_effect=[[(1,)], []])
    def test_checksHashExpirationAndAccountEligibility(self, mock_read):
        self.assertTrue(users_service.is_password_reset_token_valid(TOKEN))
        self.assertFalse(users_service.is_password_reset_token_valid(TOKEN))

        for call in mock_read.call_args_list:
            sql, params = call.args
            self.assertEqual((TOKEN_HASH, 'deleted password'), params)
            self.assertIn('p.expires_at > UTC_TIMESTAMP()', sql)
            self.assertIn('u.is_blocked = FALSE AND u.is_email_verified = TRUE', sql)


class PasswordResetEmail_Should(unittest.TestCase):

    @patch('services.users_service.send_email', return_value=True)
    @patch('services.users_service.APP_BASE_URL', 'https://forum.example.com')
    @patch('services.users_service.PASSWORD_RESET_EXPIRE_MINUTES', 30)
    def test_sendsResetLinkAndSeparateNotification(self, mock_send):
        self.assertTrue(users_service.send_password_reset_email('Test', 'test@example.com', TOKEN))
        self.assertTrue(users_service.send_password_reset_notification('Test', 'test@example.com'))

        link, notification = mock_send.call_args_list
        self.assertEqual('test@example.com', link.args[0])
        self.assertIn(f'https://forum.example.com/reset-password?token={TOKEN}', link.args[2])
        self.assertIn('valid for 30 minutes', link.args[2])
        self.assertIn('successfully reset', notification.args[2])
        self.assertNotIn(TOKEN, notification.args[2])


class PasswordResetRoutes_Should(unittest.IsolatedAsyncioTestCase):

    async def request(self, router, path, method='GET', body=b'', query=b'', session=None,
                      content_type=b'application/json', root_path=''):
        app = FastAPI()
        app.exception_handlers.update(forum_app.exception_handlers)
        app.include_router(router)
        scope = {'type': 'http', 'method': method, 'path': root_path + path, 'root_path': root_path, 'query_string': query,
                 'headers': [(b'content-type', content_type)], 'session': session if session is not None else {}}
        receive = AsyncMock(return_value={'type': 'http.request', 'body': body})
        send = AsyncMock()
        await app(scope, receive, send)
        start, response = [call.args[0] for call in send.await_args_list]
        return start['status'], dict(start['headers']), response['body']

    def assert_recovery_headers(self, headers):
        self.assertEqual((b'no-store', b'no-referrer'),
                         (headers.get(b'cache-control'), headers.get(b'referrer-policy')))

    async def test_unrelatedLoginValidationUsesDefaultResponse(self):
        cases = (
            (user_routers.user_router, '/users/login', b'application/json', b'{}'),
            (web_user_routers.web_user_router, '/login', b'application/x-www-form-urlencoded', b''),
        )
        for root_path in ('', '/forum'):
            for router, path, content_type, form in cases:
                with self.subTest(root_path=root_path, path=path):
                    status, headers, body = await self.request(router, path, 'POST', form,
                                                               content_type=content_type, root_path=root_path)
                    self.assertEqual(422, status)
                    self.assertIn(b'"loc":["body","username"]', body)
                    self.assertNotIn(b'cache-control', headers)
                    self.assertNotIn(b'referrer-policy', headers)

    async def test_recoveryValidationHidesInputs_withAndWithoutRootPath(self):
        form_type = b'application/x-www-form-urlencoded'
        json_type = b'application/json'
        cases = (
            (user_routers.user_router, '/users/forgot-password', json_type, b'{"email":"invalid-email-marker"}'),
            (user_routers.user_router, '/users/reset-password', json_type,
             b'{"token":"private-token","new_password":"secret","confirm_password":"secret"}'),
            (web_user_routers.web_user_router, '/forgot-password', form_type, b'email=invalid-email-marker'),
            (web_user_routers.web_user_router, '/reset-password', form_type,
             b'token=private-token&new_password=secret'),
        )

        for root_path in ('', '/forum'):
            for router, path, content_type, form in cases:
                with self.subTest(root_path=root_path, path=path):
                    status, headers, body = await self.request(router, path, 'POST', form,
                                                               content_type=content_type, root_path=root_path)
                    self.assertEqual(422, status)
                    self.assert_recovery_headers(headers)
                    self.assertFalse(any(value in body for value in (b'private-token', b'secret', b'invalid-email-marker')),
                                     'Validation response contains submitted inputs')
                    self.assertEqual({'detail': 'Invalid password recovery data.'}, loads(body))

    @patch('routers.api.user_routers.forgot_password', side_effect=[True, False])
    async def test_apiForgotPasswordReturnsSameResponse_forAnyAccount(self, mock_forgot):
        first = await self.request(user_routers.user_router, '/users/forgot-password', 'POST', b'{"email":"test@example.com"}')
        second = await self.request(user_routers.user_router, '/users/forgot-password', 'POST', b'{"email":"missing@example.com"}')
        self.assertEqual(202, first[0])
        self.assertEqual(first[2], second[2])

    @patch('routers.api.user_routers.reset_password')
    async def test_apiResetDoesNotEchoSecretsInValidationErrors(self, mock_reset):
        status, _, body = await self.request(user_routers.user_router, '/users/reset-password', 'POST',
                                             b'{"token":"private-token","new_password":"secret","confirm_password":"secret"}')
        self.assertEqual(422, status)
        mock_reset.assert_not_called()
        self.assertFalse(b'private-token' in body or b'secret' in body, 'Validation response contains submitted secrets')

    @patch('routers.api.user_routers.forgot_password', return_value=True)
    @patch('routers.api.user_routers.reset_password', side_effect=[(True, None), (False, 'invalid_token')])
    async def test_apiRecoveryResponsesIncludeSecurityHeaders(self, mock_reset, mock_forgot):
        reset_form = f'{{"token":"{TOKEN}","new_password":"new-password","confirm_password":"new-password"}}'.encode()
        requests = (
            ('/users/forgot-password', b'{"email":"test@example.com"}', 202),
            ('/users/reset-password', reset_form, 200),
            ('/users/reset-password', reset_form, 400),
            ('/users/reset-password', b'{}', 422),
        )
        for path, form, expected in requests:
            with self.subTest(path=path, status=expected):
                status, headers, _ = await self.request(user_routers.user_router, path, 'POST', form)
                self.assertEqual(expected, status)
                self.assert_recovery_headers(headers)

    @patch('routers.api.user_routers.reset_password')
    async def test_apiResetReportsSuccessMismatchAndInvalidToken(self, mock_reset):
        form = f'{{"token":"{TOKEN}","new_password":"new-password","confirm_password":"new-password"}}'.encode()
        for result, expected_status, message in (
            ((True, None), 200, b'successfully reset'),
            ((False, 'passwords_do_not_match'), 400, b'Passwords do not match'),
            ((False, 'invalid_token'), 400, b'Invalid, expired or already used'),
            ((False, 'unexpected_error'), 500, b'Password reset failed.'),
        ):
            with self.subTest(result=result):
                mock_reset.return_value = result
                status, _, body = await self.request(user_routers.user_router, '/users/reset-password', 'POST', form)
                self.assertEqual(expected_status, status)
                self.assertIn(message, body)
                self.assertNotIn(TOKEN.encode(), body)

    @patch('routers.web.web_user_routers.is_password_reset_token_valid', return_value=False)
    async def test_webExpiredLinkRedirectsWithoutExposingToken(self, mock_valid):
        session = {}
        status, headers, _ = await self.request(web_user_routers.web_user_router, '/reset-password',
                                                query=f'token={TOKEN}'.encode(), session=session)
        self.assertEqual(303, status)
        self.assertEqual(b'/forgot-password', headers[b'location'])
        self.assertEqual('Invalid, expired or already used password reset link.', session['password_reset_error'])
        mock_valid.assert_called_once_with(TOKEN)
        self.assert_recovery_headers(headers)

    @patch('routers.web.web_user_routers.is_password_reset_token_valid', return_value=True)
    @patch('routers.web.web_user_routers.reset_password', return_value=(True, None))
    async def test_webGetRendersHiddenTokenWithoutConsumingIt_andPostRedirects(self, mock_reset, mock_valid):
        router = web_user_routers.web_user_router
        session = {'csrf_token': 'test-csrf'}
        for _ in range(2):
            status, headers, body = await self.request(router, '/reset-password', query=f'token={TOKEN}'.encode(), session=session)
            self.assertEqual(200, status)
            self.assertIn(b'type="hidden" name="token"', body)
            self.assertEqual(1, body.count(TOKEN.encode()))
            self.assertIn(b'action="/reset-password" method="post"', body)
            self.assertIn(b'name="csrf_token" value="test-csrf"', body)
            self.assertIn(b'name="new_password" type="password"', body)
            self.assertIn(b'name="confirm_password" type="password"', body)
            self.assert_recovery_headers(headers)
        mock_reset.assert_not_called()
        self.assertEqual(2, mock_valid.call_count)

        form = f'token={TOKEN}&new_password=new-password&confirm_password=new-password'.encode()
        form_type = b'application/x-www-form-urlencoded'
        status, headers, _ = await self.request(router, '/reset-password', 'POST', form + b'&csrf_token=test-csrf',
                                                session=session, content_type=form_type)
        self.assertEqual(303, status)
        self.assertEqual(b'/login', headers[b'location'])
        self.assert_recovery_headers(headers)
        self.assertIn('successfully reset', session['password_success_message'])
        self.assertNotIn('access_token', session)
        status, _, body = await self.request(router, '/login', session=session)
        self.assertEqual(200, status)
        self.assertIn(b'Your password has been successfully reset.', body)

    @patch('routers.web.web_user_routers.is_password_reset_token_valid', return_value=True)
    @patch('routers.web.web_user_routers.reset_password', return_value=(False, 'passwords_do_not_match'))
    async def test_webResetShowsErrorsWithoutRefillingPasswords(self, mock_reset, mock_valid):
        form = f'token={TOKEN}&csrf_token=test-csrf&confirm_password=other-password&new_password='.encode()
        for password, expected, message in ((b'short', 422, b'Invalid password data.'),
                                            (b'unique-recovery-password', 400, b'Passwords do not match.')):
            with self.subTest(status=expected):
                status, headers, body = await self.request(web_user_routers.web_user_router, '/reset-password', 'POST',
                                                          form + password, session={'csrf_token': 'test-csrf'},
                                                          content_type=b'application/x-www-form-urlencoded')
                self.assertEqual(expected, status)
                self.assertIn(message, body)
                self.assertFalse(password in body or b'other-password' in body, 'Password appears in the rendered form')
                self.assertEqual(1, body.count(TOKEN.encode()))
                self.assert_recovery_headers(headers)

        mock_reset.assert_called_once_with(ResetPassword(token=TOKEN, new_password='unique-recovery-password',
                                                        confirm_password='other-password'), language='en')

    @patch('routers.web.web_user_routers.reset_password')
    async def test_webResetCsrfRejectionIncludesSecurityHeaders(self, mock_reset):
        form = f'token={TOKEN}&new_password=new-password&confirm_password=new-password&csrf_token=wrong'.encode()
        status, headers, _ = await self.request(web_user_routers.web_user_router, '/reset-password', 'POST', form,
                                                session={'csrf_token': 'test-csrf'},
                                                content_type=b'application/x-www-form-urlencoded')
        self.assertEqual(403, status)
        mock_reset.assert_not_called()
        self.assert_recovery_headers(headers)

    @patch('routers.web.web_user_routers.forgot_password')
    async def test_webForgotPasswordRejectsBadCsrf(self, mock_forgot):
        status, headers, _ = await self.request(web_user_routers.web_user_router, '/forgot-password', 'POST',
                                                b'email=test%40example.com&csrf_token=wrong',
                                                session={'csrf_token': 'test-csrf'},
                                                content_type=b'application/x-www-form-urlencoded')
        self.assertEqual(403, status)
        self.assert_recovery_headers(headers)
        mock_forgot.assert_not_called()

    @patch('routers.web.web_user_routers.reset_password')
    @patch('routers.web.web_user_routers.is_password_reset_token_valid', side_effect=[False, True])
    async def test_webResetRedirects_whenTokenExpiresBeforeOrDuringSubmission(self, mock_valid, mock_reset):
        mock_reset.return_value = (False, 'invalid_token')
        form = f'token={TOKEN}&new_password=new-password&confirm_password=new-password&csrf_token=test-csrf'.encode()

        for service_calls in (0, 1):
            with self.subTest(service_calls=service_calls):
                session = {'csrf_token': 'test-csrf'}
                status, headers, _ = await self.request(web_user_routers.web_user_router, '/reset-password', 'POST', form,
                                                        session=session, content_type=b'application/x-www-form-urlencoded')
                self.assertEqual(303, status)
                self.assertEqual(b'/forgot-password', headers[b'location'])
                self.assert_recovery_headers(headers)
                self.assertIn('Invalid, expired or already used', session['password_reset_error'])
                self.assertEqual(service_calls, mock_reset.call_count)

    @patch('routers.web.web_user_routers.reset_password', return_value=(False, 'unexpected_error'))
    @patch('routers.web.web_user_routers.is_password_reset_token_valid', return_value=True)
    async def test_webResetReturnsGenericError_whenServiceFailsUnexpectedly(self, mock_valid, mock_reset):
        form = f'token={TOKEN}&new_password=new-password&confirm_password=new-password&csrf_token=test-csrf'.encode()
        status, _, body = await self.request(web_user_routers.web_user_router, '/reset-password', 'POST', form,
                                             session={'csrf_token': 'test-csrf'},
                                             content_type=b'application/x-www-form-urlencoded')

        self.assertEqual(500, status)
        self.assertEqual(b'{"detail":"Password reset failed."}', body)

    @patch('routers.web.web_user_routers.reset_password')
    async def test_webMissingFormFieldsKeepSubmittedSecretsOutOfResponse(self, mock_reset):
        status, headers, body = await self.request(web_user_routers.web_user_router, '/reset-password', 'POST',
                                                  b'token=private-token&new_password=secret',
                                                  content_type=b'application/x-www-form-urlencoded')
        self.assertEqual(422, status)
        mock_reset.assert_not_called()
        with self.subTest(check='submitted values'):
            self.assertFalse(b'private-token' in body or b'secret' in body, 'Validation response contains submitted secrets')
        with self.subTest(check='security headers'):
            self.assert_recovery_headers(headers)

    @patch('routers.web.web_user_routers.forgot_password', return_value=False)
    async def test_webForgotPasswordRedirectsWithGenericMessage(self, mock_forgot):
        session = {'csrf_token': 'test-csrf'}
        router = web_user_routers.web_user_router
        status, headers, _ = await self.request(router, '/forgot-password', 'POST',
                                                b'email=missing%40example.com&csrf_token=test-csrf',
                                                session=session, content_type=b'application/x-www-form-urlencoded')
        self.assertEqual(303, status)
        self.assertEqual(b'/forgot-password', headers[b'location'])
        self.assert_recovery_headers(headers)
        status, headers, body = await self.request(router, '/forgot-password', session=session)
        self.assertEqual(200, status)
        self.assert_recovery_headers(headers)
        self.assertIn(b'If an account exists', body)
        mock_forgot.assert_called_once_with(ForgotPassword(email='missing@example.com'), language='en')

        status, headers, _ = await self.request(router, '/forgot-password', 'POST',
                                                b'email=invalid&csrf_token=test-csrf',
                                                session=session, content_type=b'application/x-www-form-urlencoded')
        self.assertEqual(303, status)
        self.assert_recovery_headers(headers)
        status, headers, body = await self.request(router, '/forgot-password', session=session)
        self.assertEqual(200, status)
        self.assert_recovery_headers(headers)
        self.assertIn(b'Invalid email address.', body)
        self.assertEqual(1, mock_forgot.call_count)
