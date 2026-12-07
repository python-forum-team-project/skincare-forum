import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from mariadb import IntegrityError

from services import sessions_service


@patch('services.sessions_service.update_query')
@patch('services.sessions_service.insert_query')
@patch('services.sessions_service.token_hex', return_value='session-id')
class CreateSession_Should(unittest.TestCase):

    def test_insertsSession_afterRemovingExpiredSession(self, mock_token, mock_insert, mock_update):
        expires_at = datetime(2026, 12, 5, 15, 0, tzinfo=timezone(timedelta(hours=2)))
        before = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

        self.assertEqual(('session-id', None), sessions_service.create_session(4, expires_at))

        mock_token.assert_called_once_with(32)
        cleanup, activity = mock_update.call_args_list
        sql, params = cleanup.args
        self.assertIn('expires_at <= UTC_TIMESTAMP()', sql)
        self.assertEqual((4,), params)
        self.assertEqual((4, 'session-id'), activity.args[1])
        mock_insert.assert_called_once()
        user_id, session_id, created_at, last_seen, expires = mock_insert.call_args.args[1]
        self.assertEqual((4, 'session-id'), (user_id, session_id))
        self.assertEqual(created_at, last_seen)
        self.assertGreaterEqual(created_at, before)
        self.assertEqual(datetime(2026, 12, 5, 13, 0), expires)

    def test_insertsEachSession_withItsOwnExpiration(self, mock_token, mock_insert, mock_update):
        mock_token.side_effect = ['first-session', 'second-session']
        first_expiry = datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc)
        second_expiry = first_expiry + timedelta(minutes=10)

        self.assertEqual(('first-session', None), sessions_service.create_session(4, first_expiry))
        self.assertEqual(('second-session', None), sessions_service.create_session(4, second_expiry))

        first_insert, second_insert = mock_insert.call_args_list
        self.assertEqual((4, 'first-session'), first_insert.args[1][:2])
        self.assertEqual((4, 'second-session'), second_insert.args[1][:2])
        self.assertEqual(first_expiry.replace(tzinfo=None), first_insert.args[1][-1])
        self.assertEqual(second_expiry.replace(tzinfo=None), second_insert.args[1][-1])

    def test_returnsSessionFailed_whenSessionIdAlreadyExists(self, mock_token, mock_insert, mock_update):
        error = IntegrityError('Duplicate entry')
        error.errno = 1062
        mock_insert.side_effect = error

        result = sessions_service.create_session(4, datetime.now(timezone.utc))

        self.assertEqual((None, 'session_failed'), result)
        mock_insert.assert_called_once()

    def test_propagatesOtherIntegrityErrors(self, mock_token, mock_insert, mock_update):
        error = IntegrityError('Foreign key error')
        error.errno = 1452
        mock_insert.side_effect = error

        with self.assertRaises(IntegrityError):
            sessions_service.create_session(4, datetime.now(timezone.utc))


@patch('services.sessions_service.read_query')
class ReadSession_Should(unittest.TestCase):

    def test_returnsTrue_whenSessionMatchesAndHasNotExpired(self, mock_read):
        mock_read.return_value = [('session-id',)]

        self.assertTrue(sessions_service.is_session_valid(4, 'session-id'))
        sql, params = mock_read.call_args.args
        self.assertEqual((4, 'session-id'), params)
        self.assertIn('expires_at > UTC_TIMESTAMP()', sql)

    def test_returnsFalse_whenSessionDoesNotMatchOrHasExpired(self, mock_read):
        mock_read.return_value = []

        self.assertFalse(sessions_service.is_session_valid(4, 'invalid-session'))

    def test_countsDistinctUsers_withRecentUnexpiredSessions(self, mock_read):
        mock_read.return_value = [(3,)]

        self.assertEqual(3, sessions_service.get_online_users_count())
        sql, params = mock_read.call_args.args
        self.assertEqual((5,), params)
        self.assertIn('COUNT(DISTINCT s.user_id)', sql)
        self.assertIn('s.last_seen > UTC_TIMESTAMP() - INTERVAL ? MINUTE', sql)
        self.assertIn('s.expires_at > UTC_TIMESTAMP()', sql)
        self.assertIn('u.is_blocked = FALSE', sql)

    def test_returnsZero_whenNobodyIsOnline(self, mock_read):
        mock_read.return_value = [(0,)]

        self.assertEqual(0, sessions_service.get_online_users_count())

    def test_returnsOnlineIds_onlyForRequestedUsers(self, mock_read):
        mock_read.return_value = [(4,), (9,)]

        self.assertEqual({4, 9}, sessions_service.get_online_user_ids([4, 7, 9]))
        sql, params = mock_read.call_args.args
        self.assertEqual((5, 4, 7, 9), params)
        self.assertIn('SELECT DISTINCT s.user_id', sql)
        self.assertIn('s.user_id IN (?, ?, ?)', sql)
        self.assertIn('s.last_seen > UTC_TIMESTAMP() - INTERVAL ? MINUTE', sql)
        self.assertIn('s.expires_at > UTC_TIMESTAMP()', sql)
        self.assertIn('u.is_blocked = FALSE', sql)

    def test_skipsQuery_whenNoUserIdsAreRequested(self, mock_read):
        self.assertEqual(set(), sessions_service.get_online_user_ids([]))
        mock_read.assert_not_called()


@patch('services.sessions_service.update_query')
class UpdateSession_Should(unittest.TestCase):

    def test_updatesLastSeen_onlyForMatchingUnexpiredSession(self, mock_update):
        sessions_service.update_last_seen(4, 'session-id')

        sql, params = mock_update.call_args.args
        self.assertEqual((4, 'session-id'), params)
        self.assertIn('s.last_seen = GREATEST(s.last_seen, UTC_TIMESTAMP())', sql)
        self.assertIn('u.last_active_at = GREATEST(COALESCE(u.last_active_at, UTC_TIMESTAMP()), UTC_TIMESTAMP())', sql)
        self.assertIn('WHERE u.user_id = ? AND s.session_id = ? AND s.expires_at > UTC_TIMESTAMP()', sql)
        self.assertIn('AND u.is_blocked = FALSE', sql)
        self.assertIn('OR u.last_active_at IS NULL OR u.last_active_at < UTC_TIMESTAMP()', sql)

    @patch('services.sessions_service.read_query', return_value=[(4, datetime(2026, 12, 7, 18, 35)), (7, None)])
    def test_readsLastActiveFromUsers_withoutRequiringSessions(self, mock_read, mock_update):
        self.assertEqual({}, sessions_service.get_last_active_times([]))
        self.assertEqual({4: datetime(2026, 12, 7, 18, 35), 7: None}, sessions_service.get_last_active_times([4, 7]))
        mock_read.assert_called_once_with('SELECT user_id, last_active_at FROM users WHERE user_id IN (?, ?)', (4, 7))
        mock_update.assert_not_called()

    def test_deletesOnlyTheMatchingSession(self, mock_update):
        mock_update.return_value = 1

        self.assertTrue(sessions_service.delete_session(4, 'session-id'))
        mock_update.assert_called_once_with('DELETE FROM user_sessions WHERE user_id = ? AND session_id = ?',
                                            (4, 'session-id'))

    def test_returnsFalse_whenSessionIsAlreadyTerminated(self, mock_update):
        mock_update.return_value = 0

        self.assertFalse(sessions_service.delete_session(4, 'session-id'))

    def test_deletesSessionsForTargetUser(self, mock_update):
        mock_update.return_value = 3

        self.assertTrue(sessions_service.delete_user_sessions(7))
        mock_update.assert_called_once_with('DELETE FROM user_sessions WHERE user_id = ?', (7,))

    def test_returnsFalse_whenUserHasNoSession(self, mock_update):
        mock_update.return_value = 0

        self.assertFalse(sessions_service.delete_user_sessions(7))

    def test_deletesOnlyExpiredSessions_whenRequested(self, mock_update):
        mock_update.return_value = 1

        self.assertTrue(sessions_service.delete_user_sessions(7, expired_only=True))
        mock_update.assert_called_once_with(
            'DELETE FROM user_sessions WHERE user_id = ? AND expires_at <= UTC_TIMESTAMP()', (7,))
