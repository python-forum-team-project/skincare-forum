import unittest
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from unittest.mock import patch

from mariadb import IntegrityError

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from services import users_service

from data.models.user import UserCreate
from services import email_service


TOKEN = 'a' * 43
TOKEN_HASH = sha256(TOKEN.encode()).hexdigest()
EMAIL = 'test@example.com'
REGISTRATION_ROW = (7, 'Test', 'User', 'test_user', EMAIL, 'password-hash')


@patch('services.users_service.send_registration_email', return_value=True)
@patch('services.users_service.token_urlsafe', return_value=TOKEN)
@patch('services.users_service.hash_password', return_value='password-hash')
@patch('services.users_service.insert_query')
@patch('services.users_service.update_query')
@patch('services.users_service.read_query')
class CreatePendingRegistration_Should(unittest.TestCase):

    def setUp(self):
        self.user = UserCreate(first_name='Test', last_name='User', username='test_user',
                               email=EMAIL, password='test-password')

    @patch('services.users_service.EMAIL_VERIFICATION_EXPIRE_MINUTES', 45)
    def test_savesHashedPasswordAndToken_withConfiguredExpiration(self, mock_read, mock_update, mock_insert, mock_hash, mock_token, mock_send):
        mock_read.side_effect = [[], []]
        before = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(minutes=45)

        self.assertEqual((True, None), users_service.create_pending_registration(self.user))

        mock_update.assert_called_once_with('DELETE FROM pending_registrations WHERE expires_at <= UTC_TIMESTAMP()')
        mock_hash.assert_called_once_with('test-password')
        mock_token.assert_called_once_with(32)
        sql, params = mock_insert.call_args.args
        self.assertIn('pending_registrations', sql)
        self.assertIn('token_hash', sql)
        self.assertEqual((*REGISTRATION_ROW[1:], TOKEN_HASH), params[:-1])
        self.assertGreaterEqual(params[-1], before)
        self.assertLessEqual(params[-1], datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=45))
        mock_send.assert_called_once_with('Test', EMAIL, TOKEN)

    def test_rejectsDuplicateUsernameOrEmail_beforeSendingMail(self, mock_read, mock_update, mock_insert, mock_hash, mock_token, mock_send):
        mock_read.return_value = [(4,)]

        self.assertEqual((False, 'existing_user'), users_service.create_pending_registration(self.user))
        sql, params = mock_read.call_args.args
        self.assertIn('username = ? OR email = ?', sql)
        self.assertEqual(('test_user', EMAIL), params)
        mock_insert.assert_not_called()
        mock_send.assert_not_called()

    def test_rejectsExistingPendingRegistration(self, mock_read, mock_update, mock_insert, mock_hash, mock_token, mock_send):
        mock_read.side_effect = [[], [(7,)]]

        self.assertEqual((False, 'pending_registration'), users_service.create_pending_registration(self.user))
        mock_insert.assert_not_called()
        mock_send.assert_not_called()

    def test_handlesDuplicateAndOtherInsertErrors(self, mock_read, mock_update, mock_insert, mock_hash, mock_token, mock_send):
        mock_read.return_value = []
        error = IntegrityError('Duplicate entry')
        error.errno = 1062
        mock_insert.side_effect = error

        self.assertEqual((False, 'pending_registration'), users_service.create_pending_registration(self.user))

        error.errno = 1452
        with self.assertRaises(IntegrityError):
            users_service.create_pending_registration(self.user)

        mock_send.assert_not_called()

    def test_removesPendingRegistration_whenEmailFails(self, mock_read, mock_update, mock_insert, mock_hash, mock_token, mock_send):
        mock_read.return_value = []
        mock_send.return_value = False

        self.assertEqual((False, 'email_failed'), users_service.create_pending_registration(self.user))
        sql, params = mock_update.call_args.args
        self.assertIn('WHERE token_hash = ?', sql)
        self.assertEqual((TOKEN_HASH,), params)


@patch('services.users_service._get_connection')
class VerifyRegistration_Should(unittest.TestCase):

    def test_createsVerifiedUser_andDeletesPendingRegistration(self, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = REGISTRATION_ROW
        cursor.lastrowid = 4
        cursor.rowcount = 1

        self.assertEqual((4, None), users_service.verify_registration(TOKEN))

        lookup, insert, delete = cursor.execute.call_args_list
        self.assertEqual((TOKEN_HASH,), lookup.args[1])
        self.assertIn('expires_at > UTC_TIMESTAMP() FOR UPDATE', lookup.args[0])
        self.assertIn('is_email_verified', insert.args[0])
        self.assertIn('TRUE', insert.args[0])
        self.assertEqual((*REGISTRATION_ROW[1:], 'user'), insert.args[1])
        self.assertIn('WHERE registration_id = ? AND expires_at > UTC_TIMESTAMP()', delete.args[0])
        self.assertEqual((7,), delete.args[1])
        conn.commit.assert_called_once_with()
        conn.rollback.assert_not_called()

    def test_rejectsInvalidExpiredOrUsedToken_whenNoActiveRegistrationMatches(self, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = None

        self.assertEqual((None, 'invalid_token'), users_service.verify_registration(TOKEN))
        cursor.execute.assert_called_once()
        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()

    def test_rollsBack_whenRegistrationExpiresBeforeDeletion(self, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = REGISTRATION_ROW
        cursor.rowcount = 0

        self.assertEqual((None, 'invalid_token'), users_service.verify_registration(TOKEN))
        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()

    def test_rollsBack_whenUserAlreadyExists(self, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = REGISTRATION_ROW
        error = IntegrityError('Duplicate entry')
        error.errno = 1062
        cursor.execute.side_effect = [None, error]

        self.assertEqual((None, 'existing_user'), users_service.verify_registration(TOKEN))
        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()

    def test_rollsBackAndRaisesUnexpectedErrors(self, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        error = IntegrityError('Foreign key error')
        error.errno = 1452

        for failure in (error, RuntimeError('Database failed')):
            with self.subTest(failure=type(failure)):
                conn.reset_mock()
                cursor.execute.side_effect = failure

                with self.assertRaises(type(failure)):
                    users_service.verify_registration(TOKEN)

                conn.rollback.assert_called_once_with()
                conn.commit.assert_not_called()


@patch('services.users_service.send_registration_email', return_value=True)
@patch('services.users_service.token_urlsafe', return_value=TOKEN)
@patch('services.users_service.update_query', return_value=1)
@patch('services.users_service.read_query', return_value=[(7, 'Test', EMAIL, 'old-hash')])
class ResendVerification_Should(unittest.TestCase):

    def test_replacesOldToken_withoutExtendingExpiration(self, mock_read, mock_update, mock_token, mock_send):
        self.assertEqual((True, None), users_service.resend_verification_email(EMAIL))

        mock_token.assert_called_once_with(32)
        sql, params = mock_update.call_args.args
        self.assertEqual((TOKEN_HASH, 7, 'old-hash'), params)
        self.assertIn('SET token_hash = ?, last_sent_at = UTC_TIMESTAMP()', sql)
        self.assertIn('last_sent_at <= UTC_TIMESTAMP() - INTERVAL 60 SECOND', sql)
        self.assertIn('expires_at > UTC_TIMESTAMP()', sql)
        mock_send.assert_called_once_with('Test', EMAIL, TOKEN)

    def test_doesNotSend_whenRegistrationIsMissingOrExpired(self, mock_read, mock_update, mock_token, mock_send):
        mock_read.return_value = []

        self.assertEqual((False, 'registration_not_found'), users_service.resend_verification_email(EMAIL))
        mock_update.assert_called_once_with('DELETE FROM pending_registrations WHERE expires_at <= UTC_TIMESTAMP()')
        mock_token.assert_not_called()
        mock_send.assert_not_called()

    def test_doesNotSend_beforeResendInterval(self, mock_read, mock_update, mock_token, mock_send):
        mock_update.return_value = 0

        self.assertEqual((False, 'resend_not_available'), users_service.resend_verification_email(EMAIL))
        mock_send.assert_not_called()

    def test_restoresPreviousToken_whenEmailFails(self, mock_read, mock_update, mock_token, mock_send):
        mock_send.return_value = False

        self.assertEqual((False, 'email_failed'), users_service.resend_verification_email(EMAIL))
        self.assertEqual(3, mock_update.call_count)
        sql, params = mock_update.call_args.args
        self.assertIn('WHERE registration_id = ? AND token_hash = ?', sql)
        self.assertEqual(('old-hash', 7, TOKEN_HASH), params)

    def test_doesNotResend_whenPendingRegistrationWasReplaced(self, mock_read, mock_update, mock_token, mock_send):
        self.assertEqual((False, 'registration_not_found'),
                         users_service.resend_verification_email(EMAIL, expected_registration_id=8))
        mock_token.assert_not_called()
        mock_send.assert_not_called()


@patch('services.email_service.read_query')
class GetPendingRegistration_Should(unittest.TestCase):

    def test_readsRemainingSeconds_usingStoredSendTime(self, mock_read):
        mock_read.return_value = [(7, 42)]

        self.assertEqual((7, 42), email_service.get_pending_registration(EMAIL))
        sql, params = mock_read.call_args.args
        self.assertIn('last_sent_at + INTERVAL 60 SECOND', sql)
        self.assertIn('expires_at > UTC_TIMESTAMP()', sql)
        self.assertEqual((EMAIL,), params)

    def test_returnsNone_whenNoActiveRegistrationExists(self, mock_read):
        mock_read.return_value = []

        self.assertIsNone(email_service.get_pending_registration(EMAIL))


class RegistrationEmail_Should(unittest.TestCase):

    @patch('services.users_service.APP_BASE_URL', 'https://forum.example.com')
    @patch('services.users_service.EMAIL_VERIFICATION_EXPIRE_MINUTES', 45)
    @patch('services.users_service.send_email', return_value=True)
    def test_sendsVerificationLinkAndExpiration(self, mock_send):
        self.assertTrue(users_service.send_registration_email('Test', EMAIL, TOKEN))

        recipient, subject, body = mock_send.call_args.args
        self.assertEqual(EMAIL, recipient)
        self.assertEqual('SkinCare Forum - Verify your email', subject)
        self.assertIn(f'https://forum.example.com/verify-email?token={TOKEN}', body)
        self.assertIn('expires 45 minutes', body)
