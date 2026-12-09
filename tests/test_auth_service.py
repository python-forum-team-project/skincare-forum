import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
import jwt

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from services import auth_service


TEST_SECRET = 'test-secret-for-auth-tests-at-least-32-characters'


class Password_Should(unittest.TestCase):

    def test_hashPassword_withoutSavingPlainText(self):
        password_hash = auth_service.hash_password('password123')

        self.assertNotEqual('password123', password_hash)
        self.assertTrue(auth_service.verify_password('password123', password_hash))

    def test_rejectWrongPassword(self):
        password_hash = auth_service.hash_password('password123')

        self.assertFalse(auth_service.verify_password('wrong-password', password_hash))

    def test_useDifferentHashes_forSamePassword(self):
        first_hash = auth_service.hash_password('password123')
        second_hash = auth_service.hash_password('password123')

        self.assertNotEqual(first_hash, second_hash)


class Token_Should(unittest.TestCase):

    def setUp(self):
        secret_patch = patch.object(auth_service, 'SECRET_KEY', TEST_SECRET)
        secret_patch.start()
        self.addCleanup(secret_patch.stop)
        self.expires = datetime.now(timezone.utc) + timedelta(minutes=10)

    @patch('services.auth_service.create_session', return_value=('session-id', None))
    def test_returnsUserAndSessionId_fromCreatedToken(self, mock_create):
        token, error = auth_service.create_token(4, 'hashed-password')

        self.assertIsNone(error)
        assert isinstance(token, str)
        self.assertEqual((4, 'session-id'), auth_service.get_session_from_token(token))
        self.assertEqual(4, mock_create.call_args.args[0])
        self.assertEqual('hashed-password', mock_create.call_args.args[2])

    @patch('services.auth_service.create_session', return_value=('session-id', None))
    def test_setsSubjectSessionIdAndExpiration(self, mock_create):
        before = datetime.now(timezone.utc)
        token, error = auth_service.create_token(4, 'hashed-password')
        after = datetime.now(timezone.utc)

        assert isinstance(token, str)
        payload = jwt.decode(token, TEST_SECRET, algorithms=['HS256'])

        self.assertIsNone(error)
        self.assertEqual({'sub', 'jti', 'exp'}, set(payload))
        self.assertEqual('4', payload['sub'])
        self.assertEqual('session-id', payload['jti'])
        self.assertEqual(payload['exp'], int(mock_create.call_args.args[1].timestamp()))
        self.assertGreaterEqual(payload['exp'], int(before.timestamp()) + auth_service.EXPIRE_MINUTES * 60)
        self.assertLessEqual(payload['exp'], int(after.timestamp()) + auth_service.EXPIRE_MINUTES * 60)

    def test_returnsNone_whenTokenIsMalformed(self):
        self.assertIsNone(auth_service.get_session_from_token('invalid-token'))

    def test_returnsNone_whenTokenIsExpired(self):
        expired = datetime.now(timezone.utc) - timedelta(minutes=1)
        token = jwt.encode({'jti': 'session-id', 'sub': '4', 'exp': expired}, TEST_SECRET, algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenSignatureIsWrong(self):
        token = jwt.encode({'jti': 'session-id', 'sub': '4', 'exp': self.expires}, 'another-secret-at-least-32-characters', algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenSubjectIsMissing(self):
        token = jwt.encode({'jti': 'session-id', 'exp': self.expires}, TEST_SECRET, algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenExpirationIsMissing(self):
        token = jwt.encode({'jti': 'session-id', 'sub': '4'}, TEST_SECRET, algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenSubjectIsNotInteger(self):
        token = jwt.encode({'jti': 'session-id', 'sub': 'abc', 'exp': self.expires}, TEST_SECRET, algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenUserIdIsZero(self):
        token = jwt.encode({'jti': 'session-id', 'sub': '0', 'exp': self.expires}, TEST_SECRET, algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenUserIdIsNegative(self):
        token = jwt.encode({'jti': 'session-id', 'sub': '-4', 'exp': self.expires}, TEST_SECRET, algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenAlgorithmIsNotAllowed(self):
        token = jwt.encode({'jti': 'session-id', 'sub': '4', 'exp': self.expires}, TEST_SECRET, algorithm='HS384')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenSessionIdIsMissing(self):
        token = jwt.encode({'sub': '4', 'exp': self.expires}, TEST_SECRET, algorithm='HS256')

        self.assertIsNone(auth_service.get_session_from_token(token))

    def test_returnsNone_whenSessionIdIsInvalid(self):
        for session_id in ('', 4):
            with self.subTest(session_id=session_id):
                token = jwt.encode({'sub': '4', 'jti': session_id, 'exp': self.expires}, TEST_SECRET, algorithm='HS256')

                self.assertIsNone(auth_service.get_session_from_token(token))

    @patch('services.auth_service.create_session', return_value=(None, 'session_failed'))
    def test_returnsSessionError_withoutSigningToken(self, mock_create):
        with patch('services.auth_service.jwt.encode') as mock_encode:
            self.assertEqual((None, 'session_failed'), auth_service.create_token(4, 'hashed-password'))

        mock_create.assert_called_once()
        mock_encode.assert_not_called()
