import unittest
from http.cookies import SimpleCookie
from io import BytesIO
from unittest.mock import AsyncMock, Mock, patch
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.security import HTTPAuthorizationCredentials

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.api import user_routers
    from routers.web import web_user_routers
from data.models.user import User, UserCreate, UserUpdate, LoginData, BlockUpdate, RoleUpdate, PasswordUpdate, EmailVerification, EmailResend


def make_user(role='user'):
    return User(user_id=4, username='test_user', role_name=role, is_blocked=False)


class RegisterUser_Should(unittest.TestCase):

    @patch('routers.api.user_routers.create_pending_registration', return_value=(True, None))
    def test_returnsMessage_whenPendingRegistrationIsCreated(self, mock_register):
        data = UserCreate(first_name='Test', last_name='User', email='test@example.com',
                          username='test_user', password='password123')
        self.assertEqual({'message': 'Please check your email to complete your registration'},
                         user_routers.register_user(data))
        mock_register.assert_called_once_with(data)

    @patch('routers.api.user_routers.create_pending_registration')
    def test_raisesExpectedError_whenRegistrationFails(self, mock_register):
        data = UserCreate(first_name='Test', last_name='User', email='test@example.com',
                          username='test_user', password='password123')
        cases = (('existing_user', 409), ('pending_registration', 409), ('email_failed', 503), ('unknown', 500))

        for service_error, status in cases:
            with self.subTest(service_error=service_error):
                mock_register.return_value = (False, service_error)
                with self.assertRaises(HTTPException) as error:
                    user_routers.register_user(data)

                self.assertEqual(status, error.exception.status_code)


class EmailVerification_Should(unittest.TestCase):

    @patch('routers.api.user_routers.verify_registration', return_value=(7, None))
    def test_returnsUserId_whenEmailIsVerified(self, mock_verify):
        data = EmailVerification(token='a' * 43)

        self.assertEqual({'user_id': 7, 'message': 'Email successfully verified. You can now log in.'},
                         user_routers.verify_email(data))
        mock_verify.assert_called_once_with(data.token)

    @patch('routers.api.user_routers.verify_registration')
    def test_raisesExpectedError_whenVerificationFails(self, mock_verify):
        data = EmailVerification(token='a' * 43)

        for service_error, status in (('invalid_token', 400), ('existing_user', 409), ('unknown', 500)):
            with self.subTest(service_error=service_error):
                mock_verify.return_value = (None, service_error)
                with self.assertRaises(HTTPException) as error:
                    user_routers.verify_email(data)

                self.assertEqual(status, error.exception.status_code)

    @patch('routers.api.user_routers.resend_verification_email')
    def test_returnsSameMessage_regardlessOfResendResult(self, mock_resend):
        data = EmailResend(email='test@example.com')
        expected = {'message': 'If a pending registration exists, a verification email will be sent when available'}

        for result in ((True, None), (False, 'registration_not_found'), (False, 'resend_not_available'), (False, 'email_failed')):
            with self.subTest(result=result):
                mock_resend.return_value = result
                self.assertEqual(expected, user_routers.resend_verification(data))

        mock_resend.assert_called_with('test@example.com')


@patch('routers.api.user_routers.create_token')
@patch('routers.api.user_routers.login')
class LoginUser_Should(unittest.TestCase):

    def test_returnsBearerToken_whenCredentialsAreValid(self, mock_login, mock_token):
        data = LoginData(username='test_user', password='password123')
        mock_login.return_value = (make_user(), 'hashed-password')
        mock_token.return_value = ('test-token', None)

        result = user_routers.login_user(data)

        self.assertEqual({'access_token': 'test-token', 'token_type': 'bearer'}, result)
        mock_login.assert_called_once_with(data)
        mock_token.assert_called_once_with(4, 'hashed-password')

    def test_raises401_whenCredentialsAreInvalid(self, mock_login, mock_token):
        mock_login.return_value = None

        with self.assertRaises(HTTPException) as error:
            user_routers.login_user(LoginData(username='test_user', password='wrong'))

        self.assertEqual(401, error.exception.status_code)
        mock_token.assert_not_called()

    def test_raises500_whenSessionCannotBeCreated(self, mock_login, mock_token):
        mock_login.return_value = (make_user(), 'hashed-password')
        mock_token.return_value = (None, 'session_failed')

        with self.assertRaises(HTTPException) as error:
            user_routers.login_user(LoginData(username='test_user', password='password123'))

        self.assertEqual(500, error.exception.status_code)

    def test_raises401_whenPasswordChangedBeforeSessionCreation(self, mock_login, mock_token):
        mock_login.return_value = (make_user(), 'old-hash')
        mock_token.return_value = (None, 'invalid_credentials')

        with self.assertRaises(HTTPException) as error:
            user_routers.login_user(LoginData(username='test_user', password='password123'))

        self.assertEqual(401, error.exception.status_code)
        self.assertEqual('Invalid username or password', error.exception.detail)
        mock_token.assert_called_once_with(4, 'old-hash')


@patch('services.auth_service.SECRET_KEY', 'test-secret-for-shared-session-tests')
@patch('services.sessions_service.update_query')
@patch('services.sessions_service._get_connection')
@patch('routers.web.web_user_routers.login', return_value=(make_user(), 'hashed-password'))
@patch('routers.api.user_routers.login', return_value=(make_user(), 'hashed-password'))
class SharedLoginSession_Should(unittest.TestCase):

    def test_bothLoginRoutesCreateIndependentSessions(self, mock_api_login, mock_web_login, mock_connection, mock_update):
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = ('hashed-password', False)
        request = Mock()
        request.session = {'csrf_token': 'test-csrf'}
        data = LoginData(username='test_user', password='password123')

        api_login = user_routers.login_user(data)
        response = web_user_routers.login_user(request, data.username, data.password, 'test-csrf')

        self.assertEqual('bearer', api_login['token_type'])
        self.assertEqual(303, response.status_code)
        web_token = SimpleCookie(response.headers['set-cookie'])['access_token'].value
        api_session = user_routers.get_session_from_token(api_login['access_token'])
        web_session = user_routers.get_session_from_token(web_token)

        api_lock, first_cleanup, api_insert, web_lock, second_cleanup, web_insert = cursor.execute.call_args_list
        self.assertIn('FOR UPDATE', api_lock.args[0])
        self.assertEqual(api_lock, web_lock)
        self.assertEqual(2, conn.commit.call_count)
        self.assertEqual(api_session, api_insert.args[1][:2])
        self.assertEqual(web_session, web_insert.args[1][:2])
        self.assertEqual(4, api_session[0])
        self.assertEqual(4, web_session[0])
        self.assertNotEqual(api_session[1], web_session[1])
        first_activity, second_activity = mock_update.call_args_list
        for call in (first_cleanup, second_cleanup):
            self.assertIn('WHERE user_id = ? AND expires_at <= UTC_TIMESTAMP()', call.args[0])
            self.assertEqual((4,), call.args[1])
        self.assertEqual(api_session, first_activity.args[1])
        self.assertEqual(web_session, second_activity.args[1])


@patch('routers.api.user_routers.delete_session')
@patch('routers.api.user_routers.get_session_from_token')
class LogoutUser_Should(unittest.TestCase):

    def test_deletesSessionFromBearerToken(self, mock_token, mock_delete):
        mock_token.return_value = (4, 'session-id')
        credentials = HTTPAuthorizationCredentials(scheme='Bearer', credentials='test-token')

        self.assertEqual({'message': 'Successfully logged out'}, user_routers.logout_user(credentials))
        mock_token.assert_called_once_with('test-token')
        mock_delete.assert_called_once_with(4, 'session-id')

    def test_raises401_whenBearerTokenIsInvalid(self, mock_token, mock_delete):
        mock_token.return_value = None
        credentials = HTTPAuthorizationCredentials(scheme='Bearer', credentials='invalid')

        with self.assertRaises(HTTPException) as error:
            user_routers.logout_user(credentials)

        self.assertEqual(401, error.exception.status_code)
        mock_delete.assert_not_called()

    def test_raises401_whenCredentialsAreMissing(self, mock_token, mock_delete):
        with self.assertRaises(HTTPException) as error:
            user_routers.logout_user(None)

        self.assertEqual(401, error.exception.status_code)
        mock_token.assert_not_called()
        mock_delete.assert_not_called()


class TerminatedSession_Should(unittest.TestCase):

    @patch('services.sessions_service.update_query', return_value=1)
    @patch('services.sessions_service.read_query')
    @patch('common.auth.get_user_by_id', return_value=make_user())
    @patch('services.auth_service.create_session', side_effect=[('first-session', None), ('second-session', None)])
    @patch('services.auth_service.SECRET_KEY', 'test-secret-for-shared-session-tests')
    def test_rejectsOnlyTheTokenThatLoggedOut(self, mock_create, mock_get, mock_read, mock_update):
        token, error = user_routers.create_token(4, 'hashed-password')
        other_token, other_error = user_routers.create_token(4, 'hashed-password')
        self.assertIsNone(error)
        self.assertIsNone(other_error)
        assert isinstance(token, str)
        assert isinstance(other_token, str)
        credentials = HTTPAuthorizationCredentials(scheme='Bearer', credentials=token)
        other_credentials = HTTPAuthorizationCredentials(scheme='Bearer', credentials=other_token)
        mock_read.side_effect = [[('first-session',)], [], [('second-session',)]]

        self.assertEqual(make_user(), user_routers.get_current_user(credentials))
        self.assertEqual({'message': 'Successfully logged out'}, user_routers.logout_user(credentials))

        with self.assertRaises(HTTPException) as rejected:
            user_routers.get_current_user(credentials)

        self.assertEqual(401, rejected.exception.status_code)
        self.assertEqual(make_user(), user_routers.get_current_user(other_credentials))
        first_seen, deleted, second_seen = mock_update.call_args_list
        self.assertEqual((4, 'first-session'), first_seen.args[1])
        self.assertEqual(('DELETE FROM user_sessions WHERE user_id = ? AND session_id = ?', (4, 'first-session')),
                         deleted.args)
        self.assertEqual((4, 'second-session'), second_seen.args[1])
        self.assertEqual([(4, 'first-session'), (4, 'first-session'), (4, 'second-session')],
                         [call.args[1] for call in mock_read.call_args_list])


class OnlineUsers_Should(unittest.TestCase):

    @patch('routers.api.user_routers.get_online_users_count', return_value=3)
    def test_returnsOnlineUserCount(self, mock_count):
        self.assertEqual({'online_users': 3}, user_routers.online_users(make_user()))
        mock_count.assert_called_once_with()


class ReadPasswordUpdate_Should(unittest.IsolatedAsyncioTestCase):

    @patch('routers.api.user_routers.change_password')
    async def test_rejectsUnauthenticatedPasswordChange(self, mock_change):
        app = FastAPI()
        app.include_router(user_routers.user_router)
        scope = {'type': 'http', 'method': 'PATCH', 'path': '/users/me/password',
                 'headers': [(b'content-type', b'application/json')], 'query_string': b''}
        receive = AsyncMock(return_value={'type': 'http.request', 'body': b'{}'})
        send = AsyncMock()

        await app(scope, receive, send)

        self.assertEqual(401, send.await_args_list[0].args[0]['status'])
        mock_change.assert_not_called()

    async def test_readsPasswordUpdate_fromJson(self):
        request = Mock()
        request.json = AsyncMock(return_value={'current_password': 'old-password', 'new_password': 'new-password',
                                               'confirm_password': 'new-password'})

        result = await user_routers.read_password_update(request)

        self.assertEqual('new-password', result.new_password)

    async def test_rejectsInvalidNewPassword_withoutReturningSubmittedPasswords(self):
        request = Mock()
        request.json = AsyncMock(return_value={'current_password': 'old-password', 'new_password': 'short',
                                               'confirm_password': 'short'})

        with self.assertRaises(HTTPException) as error:
            await user_routers.read_password_update(request)

        self.assertEqual(422, error.exception.status_code)
        self.assertEqual('Enter all passwords. The new password must be 8 to 128 characters', error.exception.detail)

    async def test_rejectsAttemptToSpecifyAnotherUser(self):
        request = Mock()
        request.json = AsyncMock(return_value={'current_password': 'old-password', 'new_password': 'new-password',
                                               'confirm_password': 'new-password', 'user_id': 7})

        with self.assertRaises(HTTPException) as error:
            await user_routers.read_password_update(request)

        self.assertEqual(422, error.exception.status_code)


@patch('routers.api.user_routers.change_password')
class ChangePassword_Should(unittest.TestCase):

    def setUp(self):
        self.user = make_user()
        self.data = PasswordUpdate(current_password='old-password', new_password='new-password',
                                   confirm_password='new-password')

    def test_returnsSuccess_whenPasswordChanges(self, mock_change):
        mock_change.return_value = (True, None)

        result = user_routers.update_password(self.user, self.data)

        self.assertEqual({'message': 'Password changed successfully. Please log in again'}, result)
        mock_change.assert_called_once_with(self.user, self.data)

    def test_returnsExpectedHttpError_whenPasswordCannotBeChanged(self, mock_change):
        cases = (
            ('unavailable_user', 401, 'User is unavailable'),
            ('incorrect_password', 403, 'Current password is incorrect'),
            ('password_mismatch', 422, 'New passwords do not match'),
            ('same_password', 422, 'New password must differ from the current password'),
            ('password_not_changed', 409, 'Could not change password'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_change.return_value = (False, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.update_password(self.user, self.data)

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)


class Profile_Should(unittest.TestCase):

    @patch('routers.api.user_routers.get_user_profile')
    def test_returnsCurrentProfile(self, mock_profile):
        result = user_routers.my_profile(make_user())

        self.assertEqual(mock_profile.return_value, result)
        mock_profile.assert_called_once_with(make_user())

    @patch('routers.api.user_routers.get_user_profile', return_value=None)
    def test_raises404_whenProfileDoesNotExist(self, mock_profile):
        with self.assertRaises(HTTPException) as error:
            user_routers.my_profile(make_user())

        self.assertEqual(404, error.exception.status_code)

    @patch('routers.api.user_routers.update_user_profile', return_value=True)
    def test_returnsSuccess_whenProfileIsUpdated(self, mock_update):
        data = UserUpdate(first_name='New')

        self.assertEqual({'message': 'Profile updated successfully'}, user_routers.update_profile(data, make_user()))
        mock_update.assert_called_once_with(make_user(), data)

    @patch('routers.api.user_routers.update_user_profile', return_value=False)
    def test_raises409_whenEmailIsTaken(self, mock_update):
        with self.assertRaises(HTTPException) as error:
            user_routers.update_profile(UserUpdate(email='used@example.com'), make_user())

        self.assertEqual(409, error.exception.status_code)

    @patch('routers.api.user_routers.update_user_profile', return_value=None)
    def test_raises404_whenUpdatedUserDoesNotExist(self, mock_update):
        with self.assertRaises(HTTPException) as error:
            user_routers.update_profile(UserUpdate(first_name='New'), make_user())

        self.assertEqual(404, error.exception.status_code)

    @patch('routers.api.user_routers.self_delete_user', return_value=True)
    def test_returnsNone_whenProfileIsDeactivated(self, mock_delete):
        self.assertIsNone(user_routers.delete_profile(make_user()))
        mock_delete.assert_called_once_with(make_user())

    @patch('routers.api.user_routers.self_delete_user', return_value=False)
    def test_raises409_whenProfileCannotBeDeactivated(self, mock_delete):
        with self.assertRaises(HTTPException) as error:
            user_routers.delete_profile(make_user())

        self.assertEqual(409, error.exception.status_code)


@patch('routers.api.user_routers.save_avatar')
class UploadAvatar_Should(unittest.TestCase):

    def test_returnsAvatarUrl_whenUploadSucceeds(self, mock_save):
        avatar_url = 'https://res.cloudinary.com/test/image/upload/avatar-4.jpg'
        mock_save.return_value = (avatar_url, None)

        with BytesIO(b'image') as file:
            result = user_routers.upload_avatar(UploadFile(file, filename='avatar.png'), make_user())

            self.assertEqual({'avatar_url': avatar_url}, result)
            mock_save.assert_called_once_with(4, file)

    def test_returnsExpectedHttpError_whenServiceRejectsUpload(self, mock_save):
        cases = (
            ('too_large', 413, 'Image is too large'),
            ('invalid_image', 422, 'Invalid image'),
            ('not_configured', 503, 'Cloudinary is not configured'),
            ('upload_failed', 502, 'Avatar upload failed'),
            ('inactive_user', 401, 'User is inactive'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error), BytesIO(b'image') as file:
                mock_save.return_value = (None, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.upload_avatar(UploadFile(file, filename='avatar.png'), make_user())

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)


@patch('routers.api.user_routers.delete_avatar')
class RemoveAvatar_Should(unittest.TestCase):

    def test_returnsSuccess_whenAvatarIsDeleted(self, mock_delete):
        mock_delete.return_value = (True, None)

        self.assertEqual({'message': 'Avatar deleted successfully'}, user_routers.remove_avatar(make_user()))
        mock_delete.assert_called_once_with(4)

    def test_returnsExpectedHttpError_whenServiceRejectsDeletion(self, mock_delete):
        cases = (
            ('not_found', 404, 'User not found'),
            ('not_configured', 503, 'Cloudinary is not configured'),
            ('delete_failed', 500, 'Avatar deletion failed'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_delete.return_value = (False, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.remove_avatar(make_user())

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)


@patch('routers.api.user_routers.delete_avatar')
@patch('routers.api.user_routers.save_avatar')
@patch('services.users_service.is_deleted_user', return_value=False)
@patch('services.users_service.get_user_by_id')
class AdminAvatar_Should(unittest.TestCase):

    def test_returnsAvatarUrl_whenAdminUploadsForBlockedModerator(self, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = User(user_id=7, username='moderator7', role_name='moderator', is_blocked=True)
        avatar_url = 'https://res.cloudinary.com/test/image/upload/avatar-7.jpg'
        mock_save.return_value = (avatar_url, None)

        with BytesIO(b'image') as file:
            result = user_routers.admin_upload_avatar(7, UploadFile(file), make_user(role='admin'))
            mock_save.assert_called_once_with(7, file, allow_blocked=True)

        self.assertEqual({'avatar_url': avatar_url}, result)

    def test_returnsSuccess_whenOwnerRemovesAnotherOwnerAvatar(self, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = User(user_id=7, username='owner7', role_name='owner', is_blocked=False)
        mock_delete.return_value = (True, None)

        result = user_routers.admin_remove_avatar(7, make_user(role='owner'))

        self.assertEqual({'message': 'Avatar deleted successfully'}, result)
        mock_delete.assert_called_once_with(7)

    def test_raises403_whenAdminManagesAdminOrOwnerAvatar(self, mock_get, mock_deleted, mock_save, mock_delete):
        admin = make_user(role='admin')

        for role in ('admin', 'owner'):
            with self.subTest(role=role), BytesIO(b'image') as file:
                mock_get.return_value = User(user_id=7, username='test_user', role_name=role, is_blocked=False)

                with self.assertRaises(HTTPException) as upload_error:
                    user_routers.admin_upload_avatar(7, UploadFile(file), admin)
                with self.assertRaises(HTTPException) as delete_error:
                    user_routers.admin_remove_avatar(7, admin)

                self.assertEqual(403, upload_error.exception.status_code)
                self.assertEqual(403, delete_error.exception.status_code)

        mock_save.assert_not_called()
        mock_delete.assert_not_called()

    def test_raises403_whenAdminRemovesOwnAvatar(self, mock_get, mock_deleted, mock_save, mock_delete):
        admin = make_user(role='admin')
        mock_get.return_value = admin

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_remove_avatar(4, admin)

        self.assertEqual(403, error.exception.status_code)
        mock_delete.assert_not_called()

    def test_raises409_whenOwnerUploadsForDeletedUser(self, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = User(user_id=7, username='deleted7', role_name='user', is_blocked=True)
        mock_deleted.return_value = True

        with BytesIO(b'image') as file, self.assertRaises(HTTPException) as error:
            user_routers.admin_upload_avatar(7, UploadFile(file), make_user(role='owner'))

        self.assertEqual(409, error.exception.status_code)
        mock_save.assert_not_called()

    def test_raises404_whenTargetUserDoesNotExist(self, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = None

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_remove_avatar(7, make_user(role='admin'))

        self.assertEqual(404, error.exception.status_code)
        mock_delete.assert_not_called()

    def test_raises422_whenAvatarImageIsInvalid(self, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = User(user_id=7, username='test_user', role_name='user', is_blocked=False)
        mock_save.return_value = (None, 'invalid_image')

        with BytesIO(b'image') as file, self.assertRaises(HTTPException) as error:
            user_routers.admin_upload_avatar(7, UploadFile(file), make_user(role='admin'))

        self.assertEqual(422, error.exception.status_code)

    @patch('routers.api.user_routers.check_admin_avatar_access', return_value='unknown_error')
    def test_deniesBothActions_whenAccessCheckReturnsUnexpectedError(self, mock_access, mock_get, mock_deleted, mock_save, mock_delete):
        admin = make_user(role='admin')

        with BytesIO(b'image') as file, self.assertRaises(HTTPException) as upload_error:
            user_routers.admin_upload_avatar(7, UploadFile(file), admin)

        with self.assertRaises(HTTPException) as delete_error:
            user_routers.admin_remove_avatar(7, admin)

        self.assertEqual(403, upload_error.exception.status_code)
        self.assertEqual(403, delete_error.exception.status_code)
        self.assertEqual('Avatar access denied', upload_error.exception.detail)
        self.assertEqual('Avatar access denied', delete_error.exception.detail)
        mock_save.assert_not_called()
        mock_delete.assert_not_called()

    @patch('routers.api.user_routers.check_admin_avatar_access')
    def test_returnsExpectedHttpError_whenAccessIsDenied(self, mock_access, mock_get, mock_deleted, mock_save, mock_delete):
        cases = (
            ('not_admin', 403, 'Admin access required'),
            ('not_found', 404, 'User not found'),
            ('self_change', 403, 'Manage your own avatar from your profile'),
            ('deleted_user', 409, 'Cannot manage the avatar of a deleted user'),
        )
        admin = make_user(role='admin')

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error), BytesIO(b'image') as file:
                mock_access.return_value = service_error

                with self.assertRaises(HTTPException) as upload_error:
                    user_routers.admin_upload_avatar(7, UploadFile(file), admin)
                with self.assertRaises(HTTPException) as delete_error:
                    user_routers.admin_remove_avatar(7, admin)

                self.assertEqual(status, upload_error.exception.status_code)
                self.assertEqual(detail, upload_error.exception.detail)
                self.assertEqual(status, delete_error.exception.status_code)
                self.assertEqual(detail, delete_error.exception.detail)

        mock_save.assert_not_called()
        mock_delete.assert_not_called()

    def test_returnsExpectedHttpError_whenAdminUploadFails(self, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user()
        mock_get.return_value.user_id = 7
        cases = (
            ('too_large', 413, 'Image is too large'),
            ('not_configured', 503, 'Cloudinary is not configured'),
            ('inactive_user', 409, 'User is no longer available'),
            ('upload_failed', 502, 'Avatar upload failed'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error), BytesIO(b'image') as file:
                mock_save.return_value = (None, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.admin_upload_avatar(7, UploadFile(file), make_user(role='admin'))

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)

    def test_returnsExpectedHttpError_whenAdminRemovalFails(self, mock_get, mock_deleted, mock_save, mock_delete):
        mock_get.return_value = make_user()
        mock_get.return_value.user_id = 7
        cases = (
            ('not_found', 404, 'User not found'),
            ('not_configured', 503, 'Cloudinary is not configured'),
            ('delete_failed', 500, 'Avatar deletion failed'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_delete.return_value = (False, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.admin_remove_avatar(7, make_user(role='admin'))

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)


@patch('routers.api.user_routers.admin_search_users')
class AdminSearch_Should(unittest.TestCase):

    def test_passesSearchAndPagination_toService(self, mock_search):
        mock_search.return_value = []
        admin = make_user(role='admin')

        self.assertEqual([], user_routers.admin_search('Test', 10, 20, admin))
        mock_search.assert_called_once_with(admin, 'Test', 10, 20)

    def test_raises403_whenServiceRejectsUser(self, mock_search):
        mock_search.return_value = None

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_search('Test', 20, 0, make_user())

        self.assertEqual(403, error.exception.status_code)


@patch('routers.api.user_routers.admin_set_blocked')
class AdminBlockUser_Should(unittest.TestCase):

    def test_returnsSuccess_whenUserIsUnblocked(self, mock_block):
        mock_block.return_value = (True, None)
        admin = make_user(role='admin')

        result = user_routers.admin_block_user(7, BlockUpdate(is_blocked=False), admin)

        self.assertEqual({'message': 'User unblocked successfully'}, result)
        mock_block.assert_called_once_with(admin, 7, False)

    def test_returnsExpectedHttpError_whenStatusCannotBeChanged(self, mock_block):
        cases = (
            ('deleted_user', 403, 'Cannot change the status of a deleted user'),
            ('invalid_change', 403, 'Cannot block or unblock an Admin or Owner'),
            ('update_failed', 400, 'Could not update user status'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_block.return_value = (False, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.admin_block_user(7, BlockUpdate(is_blocked=True), make_user(role='admin'))

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)

    def test_returnsSuccess_whenUserIsBlocked(self, mock_block):
        mock_block.return_value = (True, None)
        admin = make_user(role='admin')

        result = user_routers.admin_block_user(7, BlockUpdate(is_blocked=True), admin)

        self.assertEqual({'message': 'User blocked successfully'}, result)
        mock_block.assert_called_once_with(admin, 7, True)

    def test_raises403_whenUserIsNotAdmin(self, mock_block):
        mock_block.return_value = (False, 'not_admin')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_block_user(7, BlockUpdate(is_blocked=True), make_user())

        self.assertEqual(403, error.exception.status_code)

    def test_raises403_whenAdminChangesOwnStatus(self, mock_block):
        mock_block.return_value = (False, 'self_change')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_block_user(4, BlockUpdate(is_blocked=True), make_user(role='admin'))

        self.assertEqual(403, error.exception.status_code)

    def test_raises404_whenUserDoesNotExist(self, mock_block):
        mock_block.return_value = (False, 'not_found')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_block_user(99, BlockUpdate(is_blocked=True), make_user(role='admin'))

        self.assertEqual(404, error.exception.status_code)


@patch('routers.api.user_routers.admin_set_role')
class AdminChangeRole_Should(unittest.TestCase):

    def test_returnsExpectedHttpError_whenRoleCannotBeChanged(self, mock_role):
        cases = (
            ('deleted_user', 403, 'Cannot change the role of a deleted user'),
            ('blocked_user', 403, 'Cannot change the role of a blocked user'),
            ('update_failed', 400, 'Could not update user role'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_role.return_value = (False, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.admin_change_role(7, RoleUpdate(role_name='user'), make_user(role='admin'))

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)

    def test_returnsSuccess_whenRoleIsUpdated(self, mock_role):
        mock_role.return_value = (True, None)
        admin = make_user(role='admin')

        result = user_routers.admin_change_role(7, RoleUpdate(role_name='moderator'), admin)

        self.assertEqual({'message': 'User role updated successfully'}, result)
        mock_role.assert_called_once_with(admin, 7, 'moderator')

    def test_raises403_whenUserIsNotAdmin(self, mock_role):
        mock_role.return_value = (False, 'not_admin')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_change_role(7, RoleUpdate(role_name='admin'), make_user())

        self.assertEqual(403, error.exception.status_code)

    def test_raises403_whenAdminChangesOwnRole(self, mock_role):
        mock_role.return_value = (False, 'self_change')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_change_role(4, RoleUpdate(role_name='user'), make_user(role='admin'))

        self.assertEqual(403, error.exception.status_code)

    def test_raises404_whenUserDoesNotExist(self, mock_role):
        mock_role.return_value = (False, 'not_found')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_change_role(99, RoleUpdate(role_name='user'), make_user(role='admin'))

        self.assertEqual(404, error.exception.status_code)

    def test_raises422_whenServiceRejectsRole(self, mock_role):
        mock_role.return_value = (False, 'invalid_role')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_change_role(7, RoleUpdate(role_name='user'), make_user(role='admin'))

        self.assertEqual(422, error.exception.status_code)

    def test_raises403_whenTargetIsAdmin(self, mock_role):
        mock_role.return_value = (False, 'invalid_change')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_change_role(7, RoleUpdate(role_name='user'), make_user(role='admin'))

        self.assertEqual(403, error.exception.status_code)

    def test_returnsSuccess_whenOwnerAssignsOwnerRole(self, mock_role):
        mock_role.return_value = (True, None)
        owner = make_user(role='owner')

        result = user_routers.admin_change_role(7, RoleUpdate(role_name='owner'), owner)

        self.assertEqual({'message': 'User role updated successfully'}, result)
        mock_role.assert_called_once_with(owner, 7, 'owner')


@patch('routers.api.user_routers.admin_delete_user')
class AdminDeleteUser_Should(unittest.TestCase):

    def test_returnsSuccess_whenUserIsDeleted(self, mock_delete):
        mock_delete.return_value = (True, None)
        admin = make_user(role='admin')

        self.assertEqual({'message': 'User deleted successfully'}, user_routers.admin_delete(7, admin))
        mock_delete.assert_called_once_with(admin, 7)

    def test_returnsExpectedHttpError_whenUserCannotBeDeleted(self, mock_delete):
        cases = (
            ('not_admin', 403, 'Admin access required'),
            ('self_change', 403, 'Cannot delete your own account'),
            ('not_found', 404, 'User not found'),
            ('deleted_user', 409, 'User account is already deleted'),
            ('invalid_change', 403, 'Cannot delete an Admin or Owner'),
            ('delete_failed', 400, 'Could not delete user account'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_delete.return_value = (False, service_error)

                with self.assertRaises(HTTPException) as error:
                    user_routers.admin_delete(7, make_user(role='admin'))

                self.assertEqual(status, error.exception.status_code)
                self.assertEqual(detail, error.exception.detail)


class AdminRolePermissions_Should(unittest.TestCase):

    @patch('services.users_service.update_query')
    @patch('services.users_service.get_user_by_id')
    def test_raises403_whenAdminRequestsOwnerRole(self, mock_get, mock_update):
        admin = make_user(role='admin')

        with self.assertRaises(HTTPException) as error:
            user_routers.admin_change_role(7, RoleUpdate(role_name='owner'), admin)

        self.assertEqual(403, error.exception.status_code)
        self.assertEqual('You do not have permission to perform this role change', error.exception.detail)
        mock_get.assert_not_called()
        mock_update.assert_not_called()
