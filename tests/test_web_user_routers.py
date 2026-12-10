import unittest
from datetime import datetime
from html import unescape
from io import BytesIO
from unittest.mock import AsyncMock, Mock, patch
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.web import web_user_routers
from common.translations import get_translations
from data.models.topics import TopicListItem
from data.models.reply import Reply
from data.models.user import User, UserProfile


def make_user(user_id=4, role='user'):
    return User(user_id=user_id, username='test_user', role_name=role, is_blocked=False)


def make_request():
    request = Mock()
    request.session = {'csrf_token': 'test-csrf'}
    request.cookies = {}
    return request


@patch('routers.web.web_user_routers.templates.TemplateResponse')
class WebRegister_Should(unittest.TestCase):

    @patch('routers.web.web_user_routers.get_pending_registration', return_value=None)
    @patch('routers.web.web_user_routers.create_pending_registration', return_value=(True, None))
    def test_clearsStalePendingRegistration_whenNewRecordIsUnavailable(self, mock_register, mock_pending, mock_template):
        request = make_request()
        request.session['pending_registration'] = {'id': 7, 'email': 'old@example.com'}
        request.session['check_email_message'] = 'Old message'

        response = web_user_routers.register_user(request, 'Test', 'User', 'test@example.com',
                                                 'test_user', 'password123', 'test-csrf')

        self.assertEqual('/check-email', response.headers['location'])
        self.assertNotIn('pending_registration', request.session)
        self.assertNotIn('check_email_message', request.session)
        mock_pending.assert_called_once_with('test@example.com')

    def test_loadsRegistrationPage(self, mock_template):
        request = make_request()
        request.session['error_message'] = 'Registration failed.'

        result = web_user_routers.register_page(request)

        self.assertEqual(mock_template.return_value, result)
        mock_template.assert_called_once_with(request=request, name='register.html',
                                               context={'error': 'Registration failed.', 'current_user': None})
        self.assertNotIn('error_message', request.session)

    @patch('routers.web.web_user_routers.get_pending_registration', return_value=(7, 60))
    @patch('routers.web.web_user_routers.create_pending_registration', return_value=(True, None))
    def test_redirectsToCheckEmail_whenRegistrationSucceeds(self, mock_register, mock_pending, mock_template):
        request = make_request()
        response = web_user_routers.register_user(request, 'Test', 'User', 'test@example.com',
                                                  'test_user', 'password123', 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/check-email', response.headers['location'])
        self.assertEqual('test_user', mock_register.call_args[0][0].username)
        mock_pending.assert_called_once_with('test@example.com')
        self.assertEqual({'id': 7, 'email': 'test@example.com'}, request.session['pending_registration'])

    @patch('routers.web.web_user_routers.create_pending_registration')
    def test_returns422_whenRegistrationDataIsInvalid(self, mock_register, mock_template):
        web_user_routers.register_user(make_request(), 'Test', 'User', 'invalid-email',
                                      'test_user', 'password123', 'test-csrf')

        self.assertEqual(422, mock_template.call_args.kwargs['status_code'])
        mock_register.assert_not_called()

    @patch('routers.web.web_user_routers.create_pending_registration')
    def test_redirectsToRegister_withErrorWhenRegistrationFails(self, mock_register, mock_template):
        cases = (
            ('existing_user', 'Username or email already exists.'),
            ('pending_registration', 'Registration is already pending. Please check your email.'),
            ('email_failed', 'Unable to send verification email. Please try again.'),
            ('unknown', 'Registration failed.'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                request = make_request()
                mock_register.return_value = (False, service_error)
                response = web_user_routers.register_user(request, 'Test', 'User', 'test@example.com',
                                                          'test_user', 'password123', 'test-csrf')

                self.assertEqual(303, response.status_code)
                self.assertEqual('/register', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])

    @patch('routers.web.web_user_routers.create_pending_registration')
    def test_rejectsInvalidCsrf_beforeRegistration(self, mock_register, mock_template):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.register_user(make_request(), 'Test', 'User', 'test@example.com',
                                          'test_user', 'password123', 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_register.assert_not_called()


class CheckEmail_Should(unittest.TestCase):

    @patch('services.email_service.get_pending_registration')
    def test_redirectsToRegister_whenSessionHasNoPendingRegistration(self, mock_pending):
        response = web_user_routers.check_email_page(make_request())

        self.assertEqual('/register', response.headers['location'])
        mock_pending.assert_not_called()

    @patch('services.email_service.get_pending_registration')
    def test_clearsExpiredOrReplacedRegistration(self, mock_pending):
        for registration in (None, (8, 60)):
            with self.subTest(registration=registration):
                request = make_request()
                request.session['pending_registration'] = {'id': 7, 'email': 'test@example.com'}
                mock_pending.return_value = registration

                response = web_user_routers.check_email_page(request)

                self.assertEqual('/register', response.headers['location'])
                self.assertNotIn('pending_registration', request.session)

    @patch('routers.web.web_user_routers.EMAIL_VERIFICATION_EXPIRE_MINUTES', 45)
    @patch('routers.web.web_user_routers.resend_verification_email')
    @patch('services.email_service.get_pending_registration')
    def test_rendersCheckEmailWithoutCountdown_whenPageIsRefreshed(self, mock_pending, mock_resend):
        request = make_request()
        request.scope = {'type': 'http'}
        request.url_for.return_value = '/static/css/styles.css'
        request.session['pending_registration'] = {'id': 7, 'email': 'test@example.com'}
        mock_pending.side_effect = [(7, 60), (7, 0)]

        for seconds in (60, 0):
            with self.subTest(seconds=seconds):
                response = web_user_routers.check_email_page(request)
                html = response.body.decode()

                self.assertIn('<strong>test@example.com</strong>', html)
                self.assertIn('The verification link is valid for 45 minutes.', html)
                self.assertIn('class="button-link" href="/login">Back to Login</a>', html)
                self.assertIn('<form action="/check-email/resend" method="post">', html)
                self.assertIn('<button type="submit">Resend verification email</button>', html)
                self.assertIn('Wrong email address?', html)
                self.assertNotIn('data-seconds', html)
                self.assertNotIn('verification-countdown.js', html)
                self.assertIn('name="csrf_token" value="test-csrf"', html)
                self.assertNotIn('name="email"', html)
                self.assertEqual('no-store', response.headers['cache-control'])

        mock_resend.assert_not_called()
        self.assertEqual({'id': 7, 'email': 'test@example.com'}, request.session['pending_registration'])

    @patch('routers.web.web_user_routers.resend_verification_email', return_value=(True, None))
    @patch('services.email_service.get_pending_registration', return_value=(7, 0))
    def test_resendsOnlyForPendingRegistrationInSession(self, mock_pending, mock_resend):
        request = make_request()
        request.session['pending_registration'] = {'id': 7, 'email': 'test@example.com'}

        response = web_user_routers.resend_pending_verification(request, 'test-csrf')

        self.assertEqual('/check-email', response.headers['location'])
        mock_resend.assert_called_once_with('test@example.com', expected_registration_id=7, language='en')

    @patch('routers.web.web_user_routers.resend_verification_email')
    @patch('services.email_service.get_pending_registration', return_value=(7, 0))
    def test_displaysResendResult_once(self, mock_pending, mock_resend):
        cases = (
            ((True, None), 'success', 'A new verification email has been sent. Please check your inbox.'),
            ((False, 'resend_not_available'), 'error', 'Please wait a moment before requesting another verification email.'),
            ((False, 'email_failed'), 'error', 'Unable to send verification email. Please try again.'),
        )

        for result, style, message in cases:
            with self.subTest(result=result):
                mock_resend.return_value = result
                request = make_request()
                request.scope = {'type': 'http'}
                request.url_for.return_value = '/static/css/styles.css'
                request.session['pending_registration'] = {'id': 7, 'email': 'test@example.com'}

                response = web_user_routers.resend_pending_verification(request, 'test-csrf')
                self.assertEqual(303, response.status_code)
                self.assertEqual('/check-email', response.headers['location'])

                html = web_user_routers.check_email_page(request).body.decode()
                self.assertIn(f'<p class="{style}">{message}</p>', html)
                if not result[0]:
                    self.assertNotIn('A new verification email has been sent.', html)
                self.assertNotIn('check_email_message', request.session)

    @patch('routers.web.web_user_routers.resend_verification_email', return_value=(False, 'registration_not_found'))
    @patch('services.email_service.get_pending_registration', return_value=(7, 0))
    def test_redirectsToRegister_whenRegistrationExpiresDuringResend(self, mock_pending, mock_resend):
        request = make_request()
        request.session['pending_registration'] = {'id': 7, 'email': 'test@example.com'}

        response = web_user_routers.resend_pending_verification(request, 'test-csrf')

        self.assertEqual('/register', response.headers['location'])
        self.assertNotIn('pending_registration', request.session)
        self.assertEqual('This pending registration is no longer available. Please register again.',
                         request.session['error_message'])

    @patch('routers.web.web_user_routers.resend_verification_email')
    def test_rejectsResend_whenCsrfIsInvalidOrRegistrationIsMissing(self, mock_resend):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.resend_pending_verification(make_request(), 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        response = web_user_routers.resend_pending_verification(make_request(), 'test-csrf')
        self.assertEqual('/register', response.headers['location'])
        mock_resend.assert_not_called()


class CheckEmailForm_Should(unittest.IsolatedAsyncioTestCase):

    @patch('routers.web.web_user_routers.resend_verification_email', return_value=(True, None))
    @patch('services.email_service.get_pending_registration', return_value=(7, 0))
    async def test_ignoresEmailSuppliedInModifiedForm(self, mock_pending, mock_resend):
        app = FastAPI()
        app.include_router(web_user_routers.web_user_router)
        scope = {'type': 'http', 'method': 'POST', 'path': '/check-email/resend', 'query_string': b'',
                 'headers': [(b'content-type', b'application/x-www-form-urlencoded')],
                 'session': {'csrf_token': 'test-csrf', 'pending_registration': {'id': 7, 'email': 'test@example.com'}}}
        receive = AsyncMock(return_value={'type': 'http.request',
                                          'body': b'csrf_token=test-csrf&email=other%40example.com'})
        send = AsyncMock()

        await app(scope, receive, send)

        self.assertEqual(303, send.await_args_list[0].args[0]['status'])
        mock_pending.assert_called_once_with('test@example.com')
        mock_resend.assert_called_once_with('test@example.com', expected_registration_id=7, language='en')


class WebEmailVerification_Should(unittest.TestCase):

    @patch('routers.web.web_user_routers.verify_registration', return_value=(7, None))
    def test_redirectsToLogin_withoutSigningIn_whenVerificationSucceeds(self, mock_verify):
        request = make_request()

        response = web_user_routers.verify_email(request, 'a' * 43)

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        self.assertNotIn('set-cookie', response.headers)
        self.assertIn('successfully verified', request.session['success_message'])
        mock_verify.assert_called_once_with('a' * 43)

    @patch('services.email_service.get_pending_registration')
    @patch('routers.web.web_user_routers.verify_registration', return_value=(7, None))
    def test_clearsOnlyCompletedPendingRegistration(self, mock_verify, mock_pending):
        for registration in (None, (8, 20)):
            with self.subTest(registration=registration):
                request = make_request()
                request.session['pending_registration'] = {'id': 8, 'email': 'test@example.com'}
                mock_pending.return_value = registration

                response = web_user_routers.verify_email(request, 'a' * 43)

                self.assertEqual('/login', response.headers['location'])
                self.assertEqual(registration is not None, 'pending_registration' in request.session)

    @patch('routers.web.web_user_routers.verify_registration')
    def test_redirectsToLogin_withVerificationErrors(self, mock_verify):
        request = make_request()
        response = web_user_routers.verify_email(request, 'short')
        self.assertEqual('/login', response.headers['location'])
        self.assertEqual('Invalid or expired verification link.', request.session['error_message'])
        mock_verify.assert_not_called()

        cases = (
            ('invalid_token', 'Invalid, expired or already used verification link.'),
            ('existing_user', 'Username or email already exists.'),
            ('unknown', 'Email verification failed.'),
        )
        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                mock_verify.return_value = (None, service_error)
                response = web_user_routers.verify_email(request, 'a' * 43)
                self.assertEqual('/login', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])

    @patch('routers.web.web_user_routers.resend_verification_email')
    def test_resendUsesSameFlashMessage_forEveryOutcome(self, mock_resend):
        for result in ((True, None), (False, 'registration_not_found'), (False, 'resend_not_available'), (False, 'email_failed')):
            with self.subTest(result=result):
                mock_resend.return_value = result
                request = make_request()
                response = web_user_routers.resend_verification(request, 'test@example.com', 'test-csrf')
                self.assertEqual('/login', response.headers['location'])
                self.assertEqual('If a pending registration exists, a verification email will be sent when available.',
                                 request.session['success_message'])

        mock_resend.assert_called_with('test@example.com', language='en')

    @patch('routers.web.web_user_routers.resend_verification_email')
    def test_rejectsInvalidEmailOrCsrf_beforeResending(self, mock_resend):
        request = make_request()
        response = web_user_routers.resend_verification(request, 'invalid', 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        self.assertEqual('Invalid email address.', request.session['error_message'])
        with self.assertRaises(HTTPException) as error:
            web_user_routers.resend_verification(request, 'test@example.com', 'wrong-csrf')
        self.assertEqual(403, error.exception.status_code)
        mock_resend.assert_not_called()

    def test_rendersLoginWithRecoveryLinkAndFlashMessages(self):
        request = make_request()
        request.session['success_message'] = 'Please check your email.'
        request.session['error_message'] = 'Invalid email address.'
        request.scope = {'type': 'http'}

        response = web_user_routers.login_page(request)
        html = response.body.decode()

        self.assertIn('Please check your email.', html)
        self.assertIn('Invalid email address.', html)
        self.assertIn('name="csrf_token" value="test-csrf"', html.split('action="/login"', 1)[1])
        self.assertIn('href="/forgot-password"', html)
        self.assertNotIn('action="/resend-verification"', html)
        self.assertNotIn('success_message', request.session)
        self.assertNotIn('error_message', request.session)

    def test_rendersRegistrationInstructionsAndError(self):
        template = web_user_routers.templates.get_template('register.html')
        html = template.render(language='en', t=get_translations('en'), error='Registration failed.', csrf_token='test-csrf',
                               url_for=lambda name, path: '/static' + path)

        self.assertIn('verification email', html)
        self.assertIn('Follow the link before it expires', html)
        self.assertIn('Registration failed.', html)

    def test_rendersProfileAndAdminEmailStatus(self):
        profile_template = web_user_routers.templates.get_template('profile.html')
        admin_template = web_user_routers.templates.get_template('admin_panel.html')
        admin = make_user(role='admin')

        for verified, deleted, expected in ((True, False, 'Verified</small>'),
                                            (False, False, 'Unverified</small>'),
                                            (False, True, '&mdash;</small>')):
            with self.subTest(verified=verified, deleted=deleted):
                profile = UserProfile.from_query_result(7, 'test_user', 'user', deleted, 'Test', 'User',
                                                        'test@example.com', verified)
                profile.is_deleted = deleted
                if not deleted:
                    html = profile_template.render(language='en', t=get_translations('en'), profile=profile, current_user=admin,
                                                   request=make_request(), csrf_token='test-csrf')
                    self.assertIn(expected, html)

                html = admin_template.render(language='en', t=get_translations('en'), result=[profile], current_user=admin, online_user_ids=set(),
                                             offset=0, limit=20, csrf_token='test-csrf',
                                             url_for=lambda name, path: '/static' + path)
                self.assertLess(html.index('test@example.com'), html.index(expected))


@patch('routers.web.web_user_routers.templates.TemplateResponse')
@patch('routers.web.web_user_routers.create_token', return_value=('test-token', None))
@patch('routers.web.web_user_routers.login')
class WebLogin_Should(unittest.TestCase):

    def test_loadsLoginPage_withoutAuthenticating(self, mock_login, mock_token, mock_template):
        request = make_request()

        result = web_user_routers.login_page(request)

        self.assertEqual(mock_template.return_value, result)
        mock_template.assert_called_once_with(request=request, name='login.html',
                                               context={'error': None, 'current_user': None, 'message': None})
        mock_login.assert_not_called()
        mock_token.assert_not_called()

    def test_setsHttpOnlyCookie_whenLoginSucceeds(self, mock_login, mock_token, mock_template):
        mock_login.return_value = (make_user(), 'hashed-password')

        response = web_user_routers.login_user(make_request(), 'test_user', 'password123', 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/', response.headers['location'])
        cookie = response.headers['set-cookie']
        self.assertIn('access_token=test-token', cookie)
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=lax', cookie)
        self.assertIn(f'Max-Age={web_user_routers.EXPIRE_MINUTES * 60}', cookie)
        mock_token.assert_called_once_with(4, 'hashed-password')

    def test_setsSecureFlag_onlyWhenConfigured(self, mock_login, mock_token, mock_template):
        mock_login.return_value = (make_user(), 'hashed-password')

        for secure in (False, True):
            with self.subTest(secure=secure), patch.object(web_user_routers, 'COOKIE_SECURE', secure):
                response = web_user_routers.login_user(make_request(), 'test_user', 'password123', 'test-csrf')

                cookie = response.headers['set-cookie']
                self.assertEqual(secure, 'Secure' in cookie)

    def test_returns401_whenCredentialsAreWrong(self, mock_login, mock_token, mock_template):
        mock_login.return_value = None

        web_user_routers.login_user(make_request(), 'test_user', 'wrong', 'test-csrf')

        self.assertEqual(401, mock_template.call_args.kwargs['status_code'])
        mock_token.assert_not_called()

    def test_returns500_whenSessionCannotBeCreated(self, mock_login, mock_token, mock_template):
        mock_login.return_value = (make_user(), 'hashed-password')
        mock_token.return_value = (None, 'session_failed')

        web_user_routers.login_user(make_request(), 'test_user', 'password123', 'test-csrf')

        self.assertEqual(500, mock_template.call_args.kwargs['status_code'])

    def test_returns422_whenUsernameIsInvalid(self, mock_login, mock_token, mock_template):
        web_user_routers.login_user(make_request(), 'a', 'password123', 'test-csrf')

        self.assertEqual(422, mock_template.call_args.kwargs['status_code'])
        mock_login.assert_not_called()

    def test_returns401_whenPasswordChangedBeforeSessionCreation(self, mock_login, mock_token, mock_template):
        mock_login.return_value = (make_user(), 'old-hash')
        mock_token.return_value = (None, 'invalid_credentials')

        web_user_routers.login_user(make_request(), 'test_user', 'password123', 'test-csrf')

        response = mock_template.call_args.kwargs
        self.assertEqual(401, response['status_code'])
        self.assertNotIn('old-hash', str(response['context']))
        mock_token.assert_called_once_with(4, 'old-hash')

    def test_rejectsInvalidCsrf_beforeLogin(self, mock_login, mock_token, mock_template):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.login_user(make_request(), 'test_user', 'password123', 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_login.assert_not_called()


class WebLogout_Should(unittest.TestCase):

    def test_deletesCookie_andRedirectsHome(self):
        response = web_user_routers.logout(make_request(), 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/', response.headers['location'])
        self.assertIn('access_token=', response.headers['set-cookie'])
        self.assertIn('Max-Age=0', response.headers['set-cookie'])

    def test_rejectsInvalidCsrf(self):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.logout(make_request(), 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)

    @patch('routers.web.web_user_routers.delete_session')
    @patch('routers.web.web_user_routers.get_session_from_token', return_value=(4, 'session-id'))
    def test_deletesSessionFromCookie_andClearsCookie(self, mock_token, mock_delete):
        request = make_request()
        request.cookies = {'access_token': 'test-token'}

        response = web_user_routers.logout(request, 'test-csrf')

        self.assertEqual('/', response.headers['location'])
        self.assertIn('Max-Age=0', response.headers['set-cookie'])
        mock_token.assert_called_once_with('test-token')
        mock_delete.assert_called_once_with(4, 'session-id')

    @patch('routers.web.web_user_routers.delete_session')
    @patch('routers.web.web_user_routers.get_session_from_token', return_value=None)
    def test_clearsCookie_withoutDeletingSession_whenTokenIsInvalid(self, mock_token, mock_delete):
        request = make_request()
        request.cookies = {'access_token': 'invalid-token'}

        response = web_user_routers.logout(request, 'test-csrf')

        self.assertIn('Max-Age=0', response.headers['set-cookie'])
        mock_delete.assert_not_called()


@patch('routers.web.web_user_routers.change_password')
@patch('routers.web.web_user_routers.get_web_current_user')
class WebPasswordChange_Should(unittest.TestCase):

    def test_redirectsToLogin_andClearsCookie_whenPasswordChanges(self, mock_user, mock_change):
        mock_user.return_value = make_user()
        mock_change.return_value = (True, None)
        request = make_request()

        response = web_user_routers.update_password(request, 'old-password', 'new-password', 'new-password', 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        self.assertIn('Max-Age=0', response.headers['set-cookie'])
        mock_change.assert_called_once()
        user, data = mock_change.call_args.args
        self.assertEqual(make_user(), user)
        self.assertEqual('new-password', data.new_password)
        with patch('routers.web.web_user_routers.templates') as mock_templates:
            web_user_routers.login_page(request)
            context = mock_templates.TemplateResponse.call_args.kwargs['context']

        self.assertEqual('Password changed successfully. Please log in again', context['message'])
        self.assertNotIn('password_success_message', request.session)

    def test_redirectsGuest_withoutChangingPassword(self, mock_user, mock_change):
        mock_user.return_value = None

        response = web_user_routers.update_password(make_request(), 'old-password', 'new-password',
                                                    'new-password', 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_change.assert_not_called()

    def test_rejectsInvalidCsrf_withoutChangingPassword(self, mock_user, mock_change):
        mock_user.return_value = make_user()

        with self.assertRaises(HTTPException) as error:
            web_user_routers.update_password(make_request(), 'old-password', 'new-password', 'new-password', 'wrong')

        self.assertEqual(403, error.exception.status_code)
        mock_change.assert_not_called()

    def test_rejectsInvalidNewPassword_withoutCallingService(self, mock_user, mock_change):
        mock_user.return_value = make_user()
        request = make_request()

        response = web_user_routers.update_password(request, 'old-password', 'short', 'short', 'test-csrf')

        self.assertEqual('/profile', response.headers['location'])
        self.assertNotIn('set-cookie', response.headers)
        self.assertIn('8 to 128 characters', request.session['password_error_message'])
        mock_change.assert_not_called()

    def test_showsError_andKeepsCookie_whenPasswordCannotBeChanged(self, mock_user, mock_change):
        mock_user.return_value = make_user()
        cases = (
            ('unavailable_user', 'User is unavailable'),
            ('incorrect_password', 'Current password is incorrect'),
            ('password_mismatch', 'New passwords do not match'),
            ('same_password', 'New password must differ from the current password'),
            ('password_not_changed', 'Could not change password'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                mock_change.return_value = (False, service_error)
                request = make_request()

                response = web_user_routers.update_password(request, 'old-password', 'new-password',
                                                            'new-password', 'test-csrf')

                self.assertEqual('/profile', response.headers['location'])
                self.assertNotIn('set-cookie', response.headers)
                self.assertEqual(message, request.session['password_error_message'])


class WebMyReplies_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.add_middleware(SessionMiddleware, secret_key='test-session-secret')
        app.mount('/static', StaticFiles(directory='static'), name='static')
        app.include_router(web_user_routers.web_user_router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

        self.user = make_user()
        auth_patch = patch.multiple('common.auth',
                                    get_session_from_token=Mock(return_value=(4, 'test-session')),
                                    get_user_by_id=Mock(return_value=self.user),
                                    is_session_valid=Mock(return_value=True),
                                    update_last_seen=Mock())
        auth_patch.start()
        self.addCleanup(auth_patch.stop)

    @patch('routers.web.web_user_routers.get_user_topics', return_value=[])
    @patch('routers.web.web_user_routers.get_user_profile')
    @patch('services.replies_service.read_query')
    def test_profileLinksToOwnReplies_inEachLanguage(self, mock_read, mock_profile, mock_topics):
        mock_profile.return_value = UserProfile(**self.user.model_dump(), first_name='Test', last_name='User',
                                                email='test@example.com')
        created_at = datetime(2026, 11, 23, 12, 0)
        mock_read.return_value = [(6, 42, 4, 'My original reply.', created_at, 'Original topic title')]
        self.client.cookies.set('access_token', 'test-token')

        for language, heading, topic_link in (('en', 'My Replies', 'View Topic'),
                                              ('bg', 'Моите отговори', 'Към темата'),
                                              ('de', 'Meine Antworten', 'Zum Thema')):
            with self.subTest(language=language):
                self.client.cookies.set('language', language)
                profile = self.client.get('/profile')
                response = self.client.get('/profile/replies?user_id=99')

                self.assertEqual(200, profile.status_code)
                translations = get_translations(language)
                self.assertIn(f'<h2>{translations["profile"]["my_activity"]}</h2>', profile.text)
                self.assertIn(f'<summary>{heading} (1)</summary>', profile.text)
                self.assertIn(f'href="/profile/replies">{translations["profile"]["open_my_replies"]}</a>', profile.text)
                self.assertIn(f'href="/forum/topics/42#reply-6">{topic_link}</a>', profile.text)
                actions = profile.text.split('class="profile-actions"', 1)[1].split('</div>', 1)[0]
                self.assertNotIn('/profile/replies', actions)
                self.assertEqual(200, response.status_code)
                self.assertIn(f'<html lang="{language}">', response.text)
                self.assertIn(f'<h1>{heading}</h1>', response.text)
                self.assertIn(f'href="/forum/topics/42#reply-6">{topic_link}</a>', response.text)
                self.assertIn('name="return_to" value="/profile/replies"', response.text)
                self.assertIn('Original topic title', response.text)
                self.assertIn('My original reply.', response.text)
                self.assertIn(created_at.strftime(translations['common']['date_time_format']), response.text)
                self.assertIn(f'href="/profile">{translations["profile"]["back"]}</a>', response.text)
                self.assertIn(translations['profile']['my_replies_intro'], response.text)
                self.assertEqual((4, False, 4, 4), mock_read.call_args.args[1])

        self.assertEqual(6, mock_read.call_count)

    @patch('services.replies_service.read_query')
    def test_escapesTopicTitlesAndReplyContent(self, mock_read):
        mock_read.return_value = [(6, 42, 4, '<script>alert(1)</script>', datetime(2026, 11, 23), '<b>Topic</b>')]
        self.client.cookies.set('access_token', 'test-token')

        response = self.client.get('/profile/replies')

        self.assertEqual(200, response.status_code)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', response.text)
        self.assertIn('&lt;b&gt;Topic&lt;/b&gt;', response.text)
        self.assertNotIn('<script>alert(1)</script>', response.text)
        self.assertNotIn('<b>Topic</b>', response.text)

    @patch('services.replies_service.read_query', return_value=[])
    def test_displaysLocalizedEmptyState_whenNoRepliesAreAccessible(self, mock_read):
        self.client.cookies.set('access_token', 'test-token')

        for language in ('en', 'bg', 'de'):
            with self.subTest(language=language):
                self.client.cookies.set('language', language)
                response = self.client.get('/profile/replies')

                self.assertEqual(200, response.status_code)
                self.assertIn(get_translations(language)['profile']['no_replies'], unescape(response.text))
                self.assertNotIn('#reply-', response.text)

    @patch('services.replies_service.read_query')
    def test_redirectsGuestToLogin_beforeLoadingReplies(self, mock_read):
        response = self.client.get('/profile/replies', follow_redirects=False)

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_read.assert_not_called()

    @patch('services.replies_service.read_query')
    def test_redirectsBlockedUserToLogin_beforeLoadingReplies(self, mock_read):
        self.user.is_blocked = True
        self.client.cookies.set('access_token', 'test-token')

        response = self.client.get('/profile/replies', follow_redirects=False)

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_read.assert_not_called()


class WebProfile_Should(unittest.TestCase):

    def setUp(self):
        self.request = make_request()
        self.user = make_user()
        self.profile = UserProfile(user_id=4, username='test_user', role_name='user', is_blocked=False,
                                   first_name='Test', last_name='User', email='test@example.com')

        user_patch = patch('routers.web.web_user_routers.get_web_current_user', return_value=self.user)
        self.mock_user = user_patch.start()
        self.addCleanup(user_patch.stop)

        profile_patch = patch('routers.web.web_user_routers.get_user_profile', return_value=self.profile)
        self.mock_profile = profile_patch.start()
        self.addCleanup(profile_patch.stop)

        topics_patch = patch('routers.web.web_user_routers.get_user_topics', return_value=[])
        self.mock_topics = topics_patch.start()
        self.addCleanup(topics_patch.stop)

        replies_patch = patch('routers.web.web_user_routers.get_own_replies', return_value=[])
        self.mock_replies = replies_patch.start()
        self.addCleanup(replies_patch.stop)

        template_patch = patch('routers.web.web_user_routers.templates.TemplateResponse')
        self.mock_template = template_patch.start()
        self.addCleanup(template_patch.stop)

    def test_redirectsToLogin_whenProfileVisitorIsGuest(self):
        self.mock_user.return_value = None

        response = web_user_routers.user_profile(self.request)

        self.assertEqual('/login', response.headers['location'])
        self.mock_profile.assert_not_called()
        self.mock_topics.assert_not_called()
        self.mock_replies.assert_not_called()

    def test_loadsTopicsForAuthenticatedUser(self):
        self.request.query_params = {'user_id': '7'}
        self.mock_topics.return_value = [TopicListItem.from_query_results(
            8, 'test_user', 'My private topic', '2026-11-22 12:00:00', False, True, 0)]

        web_user_routers.user_profile(self.request)

        self.mock_topics.assert_called_once_with(self.user.user_id)
        context = self.mock_template.call_args.kwargs['context']
        self.assertEqual(self.mock_topics.return_value, context['my_topics'])
        self.mock_replies.assert_called_once_with(self.user)
        self.assertEqual(self.mock_replies.return_value, context['my_replies'])
        self.assertTrue(context['can_create_topic'])

    def test_showsSuccessMessage_onceOnProfile(self):
        self.request.session['success_message'] = 'Profile updated successfully'

        web_user_routers.user_profile(self.request)

        context = self.mock_template.call_args.kwargs['context']
        self.assertEqual(self.profile, context['profile'])
        self.assertEqual('Profile updated successfully', context['message'])
        self.assertNotIn('success_message', self.request.session)

    def test_loadsEditProfile_withCurrentProfile(self):
        web_user_routers.edit_profile_page(self.request)

        self.assertEqual('edit_profile.html', self.mock_template.call_args.kwargs['name'])
        self.assertEqual(self.profile, self.mock_template.call_args.kwargs['context']['profile'])

    def test_redirectsGuest_beforeLoadingEditProfile(self):
        self.mock_user.return_value = None

        response = web_user_routers.edit_profile_page(self.request)

        self.assertEqual('/login', response.headers['location'])
        self.mock_profile.assert_not_called()

    @patch('routers.web.web_user_routers.self_delete_user')
    def test_redirectsGuest_beforeDeletingProfile(self, mock_delete):
        self.mock_user.return_value = None

        response = web_user_routers.delete_user(self.request, 'test_user', 'password123', 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        self.mock_profile.assert_not_called()
        mock_delete.assert_not_called()

    @patch('routers.web.web_user_routers.update_user_profile')
    def test_redirectsGuest_beforeUpdatingProfile(self, mock_update):
        self.mock_user.return_value = None

        response = web_user_routers.update_user(self.request, 'New', None, None, 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_update.assert_not_called()

    @patch('routers.web.web_user_routers.update_user_profile', return_value=True)
    def test_stripsInput_andStoresSuccessMessage(self, mock_update):
        response = web_user_routers.update_user(self.request, ' New ', ' ', '', 'test-csrf')

        data = mock_update.call_args[0][1]
        self.assertEqual('New', data.first_name)
        self.assertIsNone(data.last_name)
        self.assertIsNone(data.email)
        self.assertEqual('/profile', response.headers['location'])
        self.assertEqual('Profile updated successfully', self.request.session['success_message'])

    @patch('routers.web.web_user_routers.update_user_profile')
    def test_returns422_withoutUpdatingInvalidData(self, mock_update):
        web_user_routers.update_user(self.request, None, None, 'invalid-email', 'test-csrf')

        self.assertEqual(422, self.mock_template.call_args.kwargs['status_code'])
        mock_update.assert_not_called()

    @patch('routers.web.web_user_routers.update_user_profile', return_value=False)
    def test_returns409_whenEmailAlreadyExists(self, mock_update):
        web_user_routers.update_user(self.request, None, None, 'used@example.com', 'test-csrf')

        self.assertEqual(409, self.mock_template.call_args.kwargs['status_code'])
        self.assertNotIn('success_message', self.request.session)

    @patch('routers.web.web_user_routers.update_user_profile', return_value=None)
    def test_redirectsHome_whenUpdatedUserNoLongerExists(self, mock_update):
        response = web_user_routers.update_user(self.request, 'New', None, None, 'test-csrf')

        self.assertEqual('/', response.headers['location'])

    @patch('routers.web.web_user_routers.update_user_profile')
    def test_rejectsInvalidCsrf_beforeUpdatingProfile(self, mock_update):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.update_user(self.request, 'New', None, None, 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_update.assert_not_called()

    @patch('routers.web.web_user_routers.self_delete_user')
    @patch('routers.web.web_user_routers.login', return_value=None)
    def test_doesNotDelete_whenPasswordIsWrong(self, mock_login, mock_delete):
        web_user_routers.delete_user(self.request, 'test_user', 'wrong', 'test-csrf')

        self.assertEqual(401, self.mock_template.call_args.kwargs['status_code'])
        mock_delete.assert_not_called()

    @patch('routers.web.web_user_routers.self_delete_user')
    @patch('routers.web.web_user_routers.login')
    def test_doesNotDelete_whenConfirmedUserIsAnotherAccount(self, mock_login, mock_delete):
        mock_login.return_value = (make_user(user_id=7), 'hashed-password')

        web_user_routers.delete_user(self.request, 'other_user', 'password123', 'test-csrf')

        self.assertEqual(401, self.mock_template.call_args.kwargs['status_code'])
        mock_delete.assert_not_called()

    @patch('routers.web.web_user_routers.self_delete_user')
    @patch('routers.web.web_user_routers.login')
    def test_doesNotDelete_whenConfirmationDataIsInvalid(self, mock_login, mock_delete):
        web_user_routers.delete_user(self.request, 'a', 'password123', 'test-csrf')

        self.assertEqual(401, self.mock_template.call_args.kwargs['status_code'])
        mock_login.assert_not_called()
        mock_delete.assert_not_called()

    @patch('routers.web.web_user_routers.self_delete_user', return_value=True)
    @patch('routers.web.web_user_routers.login')
    def test_deletesCookie_whenOwnAccountIsDeactivated(self, mock_login, mock_delete):
        mock_login.return_value = (self.user, 'hashed-password')

        response = web_user_routers.delete_user(self.request, 'test_user', 'password123', 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/', response.headers['location'])
        self.assertIn('Max-Age=0', response.headers['set-cookie'])
        mock_delete.assert_called_once_with(self.user)

    @patch('routers.web.web_user_routers.self_delete_user', return_value=False)
    @patch('routers.web.web_user_routers.login')
    def test_redirectsToProfile_whenDeactivationFails(self, mock_login, mock_delete):
        mock_login.return_value = (self.user, 'hashed-password')

        response = web_user_routers.delete_user(self.request, 'test_user', 'password123', 'test-csrf')

        self.assertEqual('/profile', response.headers['location'])
        self.assertNotIn('set-cookie', response.headers)

    @patch('routers.web.web_user_routers.self_delete_user', return_value=False)
    @patch('routers.web.web_user_routers.login')
    def test_showsDeactivationError_onceOnOwnerProfile(self, mock_login, mock_delete):
        owner = make_user(role='owner')
        self.mock_user.return_value = owner
        mock_login.return_value = (owner, 'hashed-password')

        response = web_user_routers.delete_user(self.request, 'test_user', 'password123', 'test-csrf')
        web_user_routers.user_profile(self.request)

        self.assertEqual(303, response.status_code)
        self.assertEqual('/profile', response.headers['location'])
        self.assertNotIn('set-cookie', response.headers)
        mock_delete.assert_called_once_with(owner)
        context = self.mock_template.call_args.kwargs['context']
        self.assertEqual('Account could not be deactivated', context['error'])
        self.assertNotIn('delete_error_message', self.request.session)

    @patch('routers.web.web_user_routers.self_delete_user')
    def test_rejectsInvalidCsrf_beforeDeletingProfile(self, mock_delete):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.delete_user(self.request, 'test_user', 'password123', 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_delete.assert_not_called()


@patch('routers.web.web_user_routers.save_avatar')
@patch('routers.web.web_user_routers.get_web_current_user')
class WebUploadAvatar_Should(unittest.TestCase):

    def test_redirectsGuest_beforeUploadingAvatar(self, mock_user, mock_save):
        mock_user.return_value = None

        with BytesIO() as file:
            response = web_user_routers.upload_profile_avatar(make_request(), UploadFile(file), 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_save.assert_not_called()

    def test_rejectsInvalidCsrf_beforeUploadingAvatar(self, mock_user, mock_save):
        mock_user.return_value = make_user()

        with BytesIO() as file, self.assertRaises(HTTPException) as error:
            web_user_routers.upload_profile_avatar(make_request(), UploadFile(file), 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_save.assert_not_called()

    def test_redirectsToProfile_andStoresSuccess_whenAvatarIsUploaded(self, mock_user, mock_save):
        mock_user.return_value = make_user()
        mock_save.return_value = ('https://res.cloudinary.com/test/image/upload/avatar-4.jpg', None)
        request = make_request()

        with BytesIO(b'image') as file:
            response = web_user_routers.upload_profile_avatar(request, UploadFile(file), 'test-csrf')
            mock_save.assert_called_once_with(4, file)

        self.assertEqual(303, response.status_code)
        self.assertEqual('/profile', response.headers['location'])
        self.assertEqual('Avatar updated successfully', request.session['success_message'])

    def test_redirectsToProfile_andStoresError_whenUploadFails(self, mock_user, mock_save):
        mock_user.return_value = make_user()
        cases = (
            ('too_large', 'Image must be at most 5 MiB'),
            ('invalid_image', 'Invalid image. Please upload JPEG or PNG'),
            ('not_configured', 'Avatar service is unavailable'),
            ('upload_failed', 'Avatar upload failed'),
            ('inactive_user', 'User is inactive'),
            ('unexpected', 'Something went wrong'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error), BytesIO() as file:
                mock_save.return_value = (None, service_error)
                request = make_request()

                response = web_user_routers.upload_profile_avatar(request, UploadFile(file), 'test-csrf')

                self.assertEqual(303, response.status_code)
                self.assertEqual('/profile', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])
                self.assertNotIn('success_message', request.session)


@patch('routers.web.web_user_routers.delete_avatar')
@patch('routers.web.web_user_routers.get_web_current_user')
class WebRemoveAvatar_Should(unittest.TestCase):

    def test_redirectsGuest_beforeDeletingAvatar(self, mock_user, mock_delete):
        mock_user.return_value = None

        response = web_user_routers.remove_profile_avatar(make_request(), 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_delete.assert_not_called()

    def test_rejectsInvalidCsrf_beforeDeletingAvatar(self, mock_user, mock_delete):
        mock_user.return_value = make_user()

        with self.assertRaises(HTTPException) as error:
            web_user_routers.remove_profile_avatar(make_request(), 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_delete.assert_not_called()

    def test_redirectsToProfile_andStoresSuccess_whenAvatarIsDeleted(self, mock_user, mock_delete):
        mock_user.return_value = make_user()
        mock_delete.return_value = (True, None)
        request = make_request()

        response = web_user_routers.remove_profile_avatar(request, 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/profile', response.headers['location'])
        self.assertEqual('Avatar deleted successfully', request.session['success_message'])
        mock_delete.assert_called_once_with(4)

    def test_redirectsToProfile_andStoresError_whenDeletionFails(self, mock_user, mock_delete):
        mock_user.return_value = make_user()
        cases = (
            ('not_found', 'User not found'),
            ('not_configured', 'Avatar service is unavailable'),
            ('delete_failed', 'Avatar deletion failed'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                mock_delete.return_value = (False, service_error)
                request = make_request()

                response = web_user_routers.remove_profile_avatar(request, 'test-csrf')

                self.assertEqual(303, response.status_code)
                self.assertEqual('/profile', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])
                self.assertNotIn('success_message', request.session)


class ProfileTopicsTemplate_Should(unittest.TestCase):

    def test_showsRoleBadgeBesideName_forPrivilegedUsers(self):
        template = web_user_routers.templates.get_template('profile.html')

        for role, badge in (('owner', 'Owner'), ('admin', 'Admin'), ('moderator', 'Moderator'), ('user', None)):
            with self.subTest(role=role):
                profile = UserProfile.from_query_result(4, 'test_user', role, False, 'Test', 'User', 'test@example.com', True)
                html = template.render(language='en', t=get_translations('en'), request=make_request(), current_user=profile, profile=profile)
                heading = html.split('<h1>', 1)[1].split('</h1>', 1)[0]

                self.assertIn('Test User', heading)
                if badge:
                    self.assertRegex(heading, rf'<span class="badge profile-role[^"]*">{badge}</span>')
                else:
                    self.assertNotIn('profile-role', heading)

    def test_showsTopicLinksAndDetails_inCollapsedSection(self):
        template = web_user_routers.templates.get_template('profile.html')
        profile = UserProfile.from_query_result(4, 'test_user', 'user', False, 'Test', 'User', 'test@example.com', True)
        topics = [TopicListItem.from_query_results(8, 'test_user', 'New private topic', '2026-11-22 12:00:00', True, True, 1),
                  TopicListItem.from_query_results(4, 'test_user', 'Older topic', '2026-11-21 12:00:00', False, False, 0)]

        html = template.render(language='en', t=get_translations('en'), request=make_request(), current_user=profile, profile=profile,
                               my_topics=topics, can_create_topic=True)

        activity = html.split('<h2>My Activity</h2>', 1)[1].split('</section>', 1)[0]
        self.assertEqual(2, activity.count('<details class="profile-setting">'))
        self.assertIn('<summary>My Topics (2)</summary>', html)
        self.assertLess(html.index('href="/forum/topics/8">New private topic'), html.index('href="/forum/topics/4">Older topic'))
        self.assertLess(html.index('My Topics (2)'), html.index('Account Settings'))
        self.assertIn('22 Nov 2026, 12:00', html)
        self.assertIn('1 reply', html)
        self.assertIn('0 replies', html)
        self.assertIn('>Private</span>', html)
        self.assertIn('>Locked</span>', html)
        self.assertIn('href="/forum/topics/create">Create Topic', html)

    def test_showsEmptyState_withoutCreateLink_whenCreationIsUnavailable(self):
        template = web_user_routers.templates.get_template('profile.html')
        profile = UserProfile.from_query_result(4, 'test_user', 'user', True, 'Test', 'User', 'test@example.com', True)

        html = template.render(language='en', t=get_translations('en'), request=make_request(), current_user=profile, profile=profile,
                               my_topics=[], can_create_topic=False)

        self.assertIn('<summary>My Topics (0)</summary>', html)
        self.assertIn("You haven't created any topics yet.", unescape(html))
        self.assertNotIn('href="/forum/topics/create"', html)


class ProfileAvatarTemplate_Should(unittest.TestCase):

    def test_showsUploadFormAndError_once_whenThereIsNoAvatar(self):
        request = make_request()
        request.session['error_message'] = 'Avatar upload failed'
        profile = UserProfile.from_query_result(4, 'test_user', 'user', False, 'Test', 'User', 'test@example.com', False)
        template = web_user_routers.templates.get_template('profile.html')

        html = template.render(language='en', t=get_translations('en'), request=request, current_user=profile, profile=profile, csrf_token='test-csrf')

        self.assertIn('action="/profile/avatar" method="post" enctype="multipart/form-data"', html)
        self.assertIn('type="file" id="avatar" name="file"', html)
        self.assertIn('Avatar upload failed', html)
        self.assertRegex(html, r'id="profile-photo"\s+open>')
        self.assertIn('profile-avatar-fallback', html)
        self.assertNotIn('error_message', request.session)
        self.assertNotIn('action="/profile/avatar/delete"', html)

    def test_showsAvatarAndRemoveForm_whenProfileHasAvatar(self):
        avatar_url = 'https://res.cloudinary.com/test/image/upload/avatar-4.jpg'
        profile = UserProfile.from_query_result(4, 'test_user', 'user', False, 'Test', 'User', 'test@example.com', True, avatar_url)
        template = web_user_routers.templates.get_template('profile.html')

        html = template.render(language='en', t=get_translations('en'), request=make_request(), current_user=profile, profile=profile, csrf_token='test-csrf')

        self.assertIn(f'src="{avatar_url}"', html)
        self.assertRegex(html, r'<h1>\s*Test User\s*</h1>')
        self.assertIn('href="/profile/edit">Edit Profile', html)
        self.assertIn('href="#profile-photo">Change Photo', html)
        self.assertNotRegex(html, r'<details[^>]+\sopen>')
        self.assertIn('action="/profile/avatar/delete" method="post"', html)
        self.assertIn('action="/profile/password" method="post"', html)
        self.assertIn('autocomplete="current-password"', html)
        self.assertEqual(2, html.count('autocomplete="new-password"'))
        self.assertEqual(6, html.count('name="csrf_token" value="test-csrf"'))
        self.assertRegex(html, r'<form[^>]+action="/language"[^>]*>\s*'
                               r'<input[^>]+name="csrf_token" value="test-csrf">')

    def test_opensRelevantSection_whenProfileHasFeedback(self):
        profile = UserProfile.from_query_result(4, 'test_user', 'user', False, 'Test', 'User', 'test@example.com', False)
        template = web_user_routers.templates.get_template('profile.html')
        cases = (
            ('profile-photo', {}, 'Avatar updated successfully', None),
            ('profile-photo', {}, 'Avatar deleted successfully', None),
            ('profile-password', {'password_error_message': 'New passwords do not match'}, None, None),
            ('delete-account', {}, None, 'Invalid username or password'),
        )

        for section, session, message, error in cases:
            with self.subTest(section=section, message=message):
                request = make_request()
                request.session.update(session)
                html = template.render(language='en', t=get_translations('en'), request=request, current_user=profile, profile=profile,
                                       csrf_token='test-csrf', message=message, error=error)

                self.assertRegex(html, rf'id="{section}"\s+open>')
                self.assertEqual(1, html.count('open>'))
                self.assertIn(message or error or session['password_error_message'], html)
                self.assertNotIn('password_error_message', request.session)


@patch('routers.web.web_user_routers.delete_avatar', return_value=(True, None))
@patch('routers.web.web_user_routers.save_avatar')
@patch('services.users_service.is_deleted_user', return_value=False)
@patch('services.users_service.get_user_by_id')
@patch('routers.web.web_user_routers.get_web_current_user', return_value=make_user(role='admin'))
class WebAdminAvatar_Should(unittest.TestCase):

    def test_redirectsGuest_beforeChangingAvatar(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_user.return_value = None

        response = web_user_routers.admin_update_avatar(make_request(), 7, 'delete', None, 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_get.assert_not_called()
        mock_delete.assert_not_called()

    def test_storesError_whenTargetUserIsMissing(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = None
        request = make_request()

        response = web_user_routers.admin_update_avatar(request, 7, 'delete', None, 'test-csrf')

        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('User not found', request.session['error_message'])
        mock_delete.assert_not_called()

    def test_doesNotChangeAvatar_whenFormDataIsIncomplete(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user(user_id=7)
        cases = (('upload', 'Please choose a photo'), ('invalid', 'Invalid avatar action'))

        for action, message in cases:
            with self.subTest(action=action):
                request = make_request()

                response = web_user_routers.admin_update_avatar(request, 7, action, None, 'test-csrf')

                self.assertEqual('/admin/users', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])

        mock_save.assert_not_called()
        mock_delete.assert_not_called()

    def test_storesExpectedError_whenAdminUploadFails(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user(user_id=7)
        cases = (
            ('too_large', 'Image must be at most 5 MiB'),
            ('invalid_image', 'Invalid image. Please upload JPEG or PNG'),
            ('not_configured', 'Avatar service is unavailable'),
            ('upload_failed', 'Avatar upload failed'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error), BytesIO(b'image') as file:
                request = make_request()
                mock_save.return_value = (None, service_error)

                response = web_user_routers.admin_update_avatar(request, 7, 'upload', UploadFile(file), 'test-csrf')

                self.assertEqual('/admin/users', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])
                self.assertNotIn('success_message', request.session)

    def test_storesExpectedError_whenAdminRemovalFails(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user(user_id=7)
        cases = (
            ('not_configured', 'Avatar service is unavailable'),
            ('delete_failed', 'Avatar deletion failed'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                request = make_request()
                mock_delete.return_value = (False, service_error)

                response = web_user_routers.admin_update_avatar(request, 7, 'delete', None, 'test-csrf')

                self.assertEqual('/admin/users', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])
                self.assertNotIn('success_message', request.session)

    def test_allowsAdminToReplaceModeratorAvatar(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user(user_id=7, role='moderator')
        mock_save.return_value = ('https://res.cloudinary.com/test/image/upload/avatar-7.jpg', None)
        request = make_request()

        with BytesIO(b'image') as file:
            response = web_user_routers.admin_update_avatar(request, 7, 'upload', UploadFile(file), 'test-csrf')
            mock_save.assert_called_once_with(7, file, allow_blocked=True)

        self.assertEqual(303, response.status_code)
        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('Avatar updated successfully', request.session['success_message'])
        mock_delete.assert_not_called()

    def test_allowsOwnerToReplaceAnotherOwnerAvatar(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_user.return_value = make_user(role='owner')
        mock_get.return_value = make_user(user_id=7, role='owner')
        mock_save.return_value = ('https://res.cloudinary.com/test/image/upload/avatar-7.jpg', None)
        request = make_request()

        with BytesIO(b'image') as file:
            web_user_routers.admin_update_avatar(request, 7, 'upload', UploadFile(file), 'test-csrf')
            mock_save.assert_called_once_with(7, file, allow_blocked=True)

        self.assertEqual('Avatar updated successfully', request.session['success_message'])

    def test_allowsOwnerToRemoveBlockedAdminAvatar(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_user.return_value = make_user(role='owner')
        mock_get.return_value = make_user(user_id=7, role='admin')
        mock_get.return_value.is_blocked = True
        request = make_request()

        response = web_user_routers.admin_update_avatar(request, 7, 'delete', None, 'test-csrf')

        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('Avatar deleted successfully', request.session['success_message'])
        mock_delete.assert_called_once_with(7)
        mock_save.assert_not_called()

    def test_rejectsAdminChangingAdminOrOwnerAvatar(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        for role in ('admin', 'owner'):
            for action in ('upload', 'delete'):
                with self.subTest(role=role, action=action), BytesIO(b'image') as file:
                    mock_get.return_value = make_user(user_id=7, role=role)
                    request = make_request()

                    web_user_routers.admin_update_avatar(request, 7, action, UploadFile(file), 'test-csrf')

                    self.assertEqual('Cannot manage the avatar of an Admin or Owner', request.session['error_message'])

        mock_save.assert_not_called()
        mock_delete.assert_not_called()

    def test_rejectsDeletedAccount(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user(user_id=7)
        mock_deleted.return_value = True
        request = make_request()

        web_user_routers.admin_update_avatar(request, 7, 'delete', None, 'test-csrf')

        self.assertEqual('Cannot manage the avatar of a deleted user', request.session['error_message'])
        mock_save.assert_not_called()
        mock_delete.assert_not_called()

    def test_rejectsOwnAccount(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = mock_user.return_value
        request = make_request()

        web_user_routers.admin_update_avatar(request, 4, 'delete', None, 'test-csrf')

        self.assertEqual('Manage your own avatar from your profile', request.session['error_message'])
        mock_delete.assert_not_called()

    def test_allowsAdminToReplaceBlockedUserAvatar(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user(user_id=7)
        mock_get.return_value.is_blocked = True
        mock_save.return_value = ('https://res.cloudinary.com/test/image/upload/avatar-7.jpg', None)
        request = make_request()

        with BytesIO(b'image') as file:
            web_user_routers.admin_update_avatar(request, 7, 'upload', UploadFile(file), 'test-csrf')
            mock_save.assert_called_once_with(7, file, allow_blocked=True)

        self.assertEqual('Avatar updated successfully', request.session['success_message'])

    def test_rejectsNonAdmin(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        mock_user.return_value = make_user(role='moderator')

        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_update_avatar(make_request(), 7, 'delete', None, 'test-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_get.assert_not_called()
        mock_delete.assert_not_called()

    def test_rejectsInvalidCsrf(self, mock_user, mock_get, mock_deleted, mock_save, mock_delete):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_update_avatar(make_request(), 7, 'delete', None, 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_get.assert_not_called()
        mock_delete.assert_not_called()


@patch('routers.web.web_user_routers.get_admin_replies_by_author', return_value=[])
@patch('routers.web.web_user_routers.get_user_topics', return_value=[])
@patch('routers.web.web_user_routers.get_admin_user_profile')
@patch('routers.web.web_user_routers.get_web_current_user')
class WebAdminActivity_Should(unittest.TestCase):

    def test_redirectsGuests_andRejectsOtherRoles(self, mock_user, mock_profile, mock_topics, mock_replies):
        mock_user.return_value = None
        self.assertEqual('/login', web_user_routers.admin_user_activity(make_request(), 7).headers['location'])

        for role in ('user', 'moderator'):
            with self.subTest(role=role):
                mock_user.return_value = make_user(role=role)
                with self.assertRaises(HTTPException) as error:
                    web_user_routers.admin_user_activity(make_request(), 7)

                self.assertEqual(403, error.exception.status_code)

        mock_profile.assert_not_called()
        mock_topics.assert_not_called()
        mock_replies.assert_not_called()

    def test_rejectsProtectedAndMissingUsers_beforeLoadingContent(self, mock_user, mock_profile, mock_topics, mock_replies):
        mock_user.return_value = make_user(role='admin')

        for profile, status in ((make_user(7, 'admin'), 403), (make_user(7, 'owner'), 403), (None, 404)):
            with self.subTest(profile=profile):
                mock_profile.return_value = profile
                with self.assertRaises(HTTPException) as error:
                    web_user_routers.admin_user_activity(make_request(), 7)

                self.assertEqual(status, error.exception.status_code)

        mock_topics.assert_not_called()
        mock_replies.assert_not_called()

    @patch('routers.web.web_user_routers.get_online_user_ids', return_value={7})
    @patch('routers.web.web_user_routers.get_last_active_times', return_value={7: datetime(2026, 12, 7, 18, 35)})
    def test_rendersActivityAndTopicLinks_forSelectedUser(self, mock_active, mock_online, mock_user, mock_profile, mock_topics, mock_replies):
        mock_user.return_value = make_user(role='admin')
        mock_profile.return_value = UserProfile.from_query_result(7, 'selected_user', 'user', False, 'Test', 'User', 'test@example.com', True)
        mock_topics.return_value = [TopicListItem.from_query_results(8, 'selected_user', 'Newest topic', '2026-12-07 12:00:00', True, True, 2),
                                    TopicListItem.from_query_results(4, 'selected_user', 'Older topic', '2026-12-06 12:00:00', False, False, 0)]
        mock_replies.return_value = [(Reply.from_query_result(3, 8, 7, 'Newest reply', '2026-12-07 16:00:00'), 'Newest topic'),
                                     (Reply.from_query_result(2, 4, 7, 'Older reply', '2026-12-06 16:00:00'), 'Older topic')]
        request = make_request()
        request.scope = {'type': 'http'}
        request.url_for.return_value = '/static/css/styles.css'

        response = web_user_routers.admin_user_activity(request, 7)
        html = response.body.decode()

        self.assertEqual(200, response.status_code)
        self.assertIn('selected_user', html)
        self.assertIn('07.12.2026 18:35', html)
        self.assertIn('Topics (2)', html)
        self.assertIn('Replies (2)', html)
        self.assertLess(html.index('href="/forum/topics/8">Newest topic'), html.index('href="/forum/topics/4">Older topic'))
        self.assertLess(html.index('Newest reply'), html.index('Older reply'))
        self.assertEqual(2, html.count('href="/forum/topics/8"'))
        self.assertIn('>Online</small>', html)
        mock_profile.assert_called_once_with(7)
        mock_topics.assert_called_once_with(7)
        mock_replies.assert_called_once_with(7)
        mock_active.assert_called_once_with([7])
        mock_online.assert_called_once_with([7])

    @patch('routers.web.web_user_routers.get_online_user_ids', return_value=set())
    @patch('routers.web.web_user_routers.get_last_active_times', return_value={7: None})
    def test_ownerCanViewProtectedAccount_withNoRecordedActivity(self, mock_active, mock_online, mock_user, mock_profile, mock_topics, mock_replies):
        mock_user.return_value = make_user(role='owner')
        mock_profile.return_value = UserProfile.from_query_result(7, 'selected_user', 'admin', False, 'Test', 'User', 'test@example.com', False)
        request = make_request()
        request.scope = {'type': 'http'}
        request.url_for.return_value = '/static/css/styles.css'

        html = web_user_routers.admin_user_activity(request, 7).body.decode()

        self.assertIn("This user hasn't created any topics yet.", unescape(html))
        self.assertIn("This user hasn't posted any replies yet.", unescape(html))
        self.assertIn('Never', html)
        self.assertIn('>Offline</small>', html)


class WebAdmin_Should(unittest.TestCase):

    def setUp(self):
        self.request = make_request()
        self.admin = make_user(role='admin')
        user_patch = patch('routers.web.web_user_routers.get_web_current_user', return_value=self.admin)
        self.mock_user = user_patch.start()
        self.addCleanup(user_patch.stop)

    @patch('routers.web.web_user_routers.templates.TemplateResponse')
    @patch('routers.web.web_user_routers.get_last_active_times', return_value={})
    @patch('routers.web.web_user_routers.get_online_user_ids', return_value=set())
    @patch('routers.web.web_user_routers.admin_search_users', return_value=None)
    def test_usesEmptyActivityLookups_whenSearchReturnsNoResult(self, mock_search, mock_online, mock_active, mock_template):
        web_user_routers.admin_search(self.request, '', 20, 0)

        mock_online.assert_called_once_with([])
        mock_active.assert_called_once_with([])
        self.assertEqual(set(), mock_template.call_args.kwargs['context']['online_user_ids'])
        self.assertEqual({}, mock_template.call_args.kwargs['context']['last_active_times'])

    @patch('routers.web.web_user_routers.admin_search_users')
    def test_redirectsGuest_toLogin(self, mock_search):
        self.mock_user.return_value = None

        response = web_user_routers.admin_search(self.request, '', 20, 0)

        self.assertEqual('/login', response.headers['location'])
        mock_search.assert_not_called()

    @patch('routers.web.web_user_routers.admin_search_users')
    def test_rejectsNonAdmin_beforeSearching(self, mock_search):
        self.mock_user.return_value = make_user()

        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_search(self.request, '', 20, 0)

        self.assertEqual(403, error.exception.status_code)
        mock_search.assert_not_called()

    @patch('routers.web.web_user_routers.templates.TemplateResponse')
    @patch('routers.web.web_user_routers.admin_search_users', return_value=[])
    def test_passesResultsAndMessages_toAdminTemplate(self, mock_search, mock_template):
        self.request.session['success_message'] = 'User blocked successfully'
        self.request.session['error_message'] = 'Cannot demote an administrator'

        web_user_routers.admin_search(self.request, 'Test', 10, 20)

        mock_search.assert_called_once_with(self.admin, 'Test', 10, 20)
        context = mock_template.call_args.kwargs['context']
        self.assertEqual([], context['result'])
        self.assertEqual(set(), context['online_user_ids'])
        self.assertEqual('Test', context['search'])
        self.assertEqual(10, context['limit'])
        self.assertEqual(20, context['offset'])
        self.assertEqual('User blocked successfully', context['message'])
        self.assertEqual('Cannot demote an administrator', context['error'])
        self.assertNotIn('success_message', self.request.session)
        self.assertNotIn('error_message', self.request.session)

    @patch('routers.web.web_user_routers.templates')
    @patch('routers.web.web_user_routers.get_last_active_times', return_value={7: datetime(2026, 12, 7, 18, 35)})
    @patch('routers.web.web_user_routers.get_online_user_ids', return_value={7})
    @patch('routers.web.web_user_routers.admin_search_users')
    def test_passesActivityForUsersOnCurrentPage(self, mock_search, mock_online, mock_active, mock_templates):
        mock_search.return_value = [make_user(7), make_user(8)]

        web_user_routers.admin_search(self.request, '', 20, 0)

        mock_online.assert_called_once_with([7, 8])
        mock_active.assert_called_once_with([7, 8])
        context = mock_templates.TemplateResponse.call_args.kwargs['context']
        self.assertEqual({7}, context['online_user_ids'])
        self.assertEqual(mock_active.return_value, context['last_active_times'])

    @patch('routers.web.web_user_routers.admin_set_blocked', return_value=(True, None))
    def test_storesSuccessMessage_whenUserIsBlocked(self, mock_block):
        response = web_user_routers.admin_block(self.request, 7, True, 'test-csrf')

        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('User blocked successfully', self.request.session['success_message'])
        mock_block.assert_called_once_with(self.admin, 7, True)

    @patch('routers.web.web_user_routers.admin_set_blocked', return_value=(True, None))
    def test_storesSuccessMessage_whenUserIsUnblocked(self, mock_block):
        web_user_routers.admin_block(self.request, 7, False, 'test-csrf')

        self.assertEqual('User unblocked successfully', self.request.session['success_message'])
        mock_block.assert_called_once_with(self.admin, 7, False)

    @patch('routers.web.web_user_routers.admin_set_blocked')
    def test_rejectsNonAdmin_beforeBlockingUser(self, mock_block):
        self.mock_user.return_value = make_user()

        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_block(self.request, 7, True, 'test-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_block.assert_not_called()

    @patch('routers.web.web_user_routers.admin_set_blocked', return_value=(False, 'self_change'))
    def test_storesErrorMessage_whenAdminChangesOwnStatus(self, mock_block):
        response = web_user_routers.admin_block(self.request, 4, True, 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('Cannot change your own status', self.request.session['error_message'])

    @patch('routers.web.web_user_routers.admin_set_blocked', return_value=(False, 'not_found'))
    def test_storesErrorMessage_whenUserDoesNotExist(self, mock_block):
        response = web_user_routers.admin_block(self.request, 99, True, 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('User not found', self.request.session['error_message'])

    @patch('routers.web.web_user_routers.admin_set_blocked')
    def test_rejectsInvalidCsrf_beforeBlockingUser(self, mock_block):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_block(self.request, 7, True, 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_block.assert_not_called()

    @patch('routers.web.web_user_routers.admin_set_role', return_value=(True, None))
    def test_storesSuccessMessage_whenRoleIsChanged(self, mock_role):
        response = web_user_routers.admin_role_update(self.request, 7, 'moderator', 'test-csrf')

        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('User role updated successfully', self.request.session['success_message'])
        mock_role.assert_called_once_with(self.admin, 7, 'moderator')

    @patch('routers.web.web_user_routers.admin_set_role')
    def test_rejectsNonAdmin_beforeChangingRole(self, mock_role):
        self.mock_user.return_value = make_user()

        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_role_update(self.request, 7, 'admin', 'test-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_role.assert_not_called()

    @patch('routers.web.web_user_routers.admin_set_role', return_value=(False, 'invalid_change'))
    def test_storesErrorMessage_whenTargetIsAdmin(self, mock_role):
        response = web_user_routers.admin_role_update(self.request, 7, 'user', 'test-csrf')

        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('You do not have permission to perform this role change', self.request.session['error_message'])
        self.assertNotIn('success_message', self.request.session)

    @patch('routers.web.web_user_routers.admin_set_role', return_value=(False, 'invalid_role'))
    def test_storesErrorMessage_whenRoleIsInvalid(self, mock_role):
        response = web_user_routers.admin_role_update(self.request, 7, 'unknown', 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('Invalid role', self.request.session['error_message'])

    @patch('routers.web.web_user_routers.admin_set_role')
    def test_rejectsInvalidCsrf_beforeChangingRole(self, mock_role):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_role_update(self.request, 7, 'admin', 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_role.assert_not_called()

    @patch('routers.web.web_user_routers.admin_set_role', return_value=(True, None))
    def test_storesSuccessMessage_whenOwnerAssignsOwnerRole(self, mock_role):
        owner = make_user(role='owner')
        self.mock_user.return_value = owner

        response = web_user_routers.admin_role_update(self.request, 7, 'owner', 'test-csrf')

        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('User role updated successfully', self.request.session['success_message'])
        mock_role.assert_called_once_with(owner, 7, 'owner')

    @patch('routers.web.web_user_routers.admin_delete_user', return_value=(True, None))
    def test_storesSuccessMessage_whenOwnerDeletesUser(self, mock_delete):
        owner = make_user(role='owner')
        self.mock_user.return_value = owner

        response = web_user_routers.admin_delete(self.request, 7, 'test-csrf')

        self.assertEqual('/admin/users', response.headers['location'])
        self.assertEqual('User deleted successfully', self.request.session['success_message'])
        mock_delete.assert_called_once_with(owner, 7)

    @patch('routers.web.web_user_routers.admin_delete_user')
    def test_redirectsGuest_beforeDeletingUser(self, mock_delete):
        self.mock_user.return_value = None

        response = web_user_routers.admin_delete(self.request, 7, 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_delete.assert_not_called()

    @patch('routers.web.web_user_routers.admin_delete_user')
    def test_rejectsNonAdmin_beforeDeletingUser(self, mock_delete):
        self.mock_user.return_value = make_user()

        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_delete(self.request, 7, 'test-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_delete.assert_not_called()

    @patch('routers.web.web_user_routers.admin_delete_user')
    def test_rejectsInvalidCsrf_beforeDeletingUser(self, mock_delete):
        with self.assertRaises(HTTPException) as error:
            web_user_routers.admin_delete(self.request, 7, 'wrong-csrf')

        self.assertEqual(403, error.exception.status_code)
        mock_delete.assert_not_called()

    @patch('routers.web.web_user_routers.admin_delete_user')
    def test_storesExpectedError_whenUserCannotBeDeleted(self, mock_delete):
        cases = (
            ('self_change', 'Cannot delete your own account'),
            ('not_found', 'User not found'),
            ('deleted_user', 'User account is already deleted'),
            ('invalid_change', 'Cannot delete an Admin or Owner'),
            ('delete_failed', 'Could not delete user account'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                request = make_request()
                mock_delete.return_value = (False, service_error)

                response = web_user_routers.admin_delete(request, 7, 'test-csrf')

                self.assertEqual(303, response.status_code)
                self.assertEqual('/admin/users', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])
                self.assertNotIn('success_message', request.session)

    @patch('routers.web.web_user_routers.admin_set_blocked')
    def test_redirectsGuest_beforeBlockingUser(self, mock_block):
        self.mock_user.return_value = None

        response = web_user_routers.admin_block(self.request, 7, True, 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_block.assert_not_called()

    @patch('routers.web.web_user_routers.admin_set_blocked')
    def test_storesExpectedError_whenStatusCannotBeChanged(self, mock_block):
        cases = (
            ('deleted_user', 'Cannot change the status of a deleted user'),
            ('invalid_change', 'Cannot block or unblock an Admin or Owner'),
            ('update_failed', 'Could not update user status'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                request = make_request()
                mock_block.return_value = (False, service_error)

                response = web_user_routers.admin_block(request, 7, True, 'test-csrf')

                self.assertEqual('/admin/users', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])
                self.assertNotIn('success_message', request.session)

    @patch('routers.web.web_user_routers.admin_set_role')
    def test_redirectsGuest_beforeChangingRole(self, mock_role):
        self.mock_user.return_value = None

        response = web_user_routers.admin_role_update(self.request, 7, 'user', 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_role.assert_not_called()

    @patch('routers.web.web_user_routers.admin_set_role')
    def test_storesExpectedError_whenRoleCannotBeChanged(self, mock_role):
        cases = (
            ('self_change', 'Cannot change your own role'),
            ('not_found', 'User not found'),
            ('deleted_user', 'Cannot change the role of a deleted user'),
            ('blocked_user', 'Cannot change the role of a blocked user'),
            ('update_failed', 'Could not update user role'),
        )

        for service_error, message in cases:
            with self.subTest(service_error=service_error):
                request = make_request()
                mock_role.return_value = (False, service_error)

                response = web_user_routers.admin_role_update(request, 7, 'user', 'test-csrf')

                self.assertEqual('/admin/users', response.headers['location'])
                self.assertEqual(message, request.session['error_message'])
                self.assertNotIn('success_message', request.session)

    @patch('routers.web.web_user_routers.admin_delete_user', return_value=(False, 'not_admin'))
    @patch('routers.web.web_user_routers.admin_set_role', return_value=(False, 'not_admin'))
    @patch('routers.web.web_user_routers.admin_set_blocked', return_value=(False, 'not_admin'))
    def test_raises403_whenAdminServiceRejectsAccess(self, mock_block, mock_role, mock_delete):
        with self.assertRaises(HTTPException) as block_error:
            web_user_routers.admin_block(self.request, 7, True, 'test-csrf')

        with self.assertRaises(HTTPException) as role_error:
            web_user_routers.admin_role_update(self.request, 7, 'user', 'test-csrf')

        with self.assertRaises(HTTPException) as delete_error:
            web_user_routers.admin_delete(self.request, 7, 'test-csrf')

        for error in (block_error, role_error, delete_error):
            self.assertEqual(403, error.exception.status_code)
            self.assertEqual('Admin access required', error.exception.detail)
