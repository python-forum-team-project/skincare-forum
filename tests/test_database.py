import unittest
from unittest.mock import patch

from data import database


@patch('data.database.connect')
class GetConnection_Should(unittest.TestCase):

    @patch.dict('os.environ', {'DB_USER': 'test_user', 'DB_PASSWORD': 'test_password',
                               'DB_NAME': 'test_forum'}, clear=True)
    def test_usesDefaultHostAndPort_whenNotConfigured(self, mock_connect):
        result = database._get_connection()

        self.assertEqual(mock_connect.return_value, result)
        mock_connect.assert_called_once_with(user='test_user', password='test_password',
                                             host='localhost', port=3306, database='test_forum')

    @patch.dict('os.environ', {'DB_USER': 'test_user', 'DB_PASSWORD': 'test_password',
                               'DB_NAME': 'test_forum', 'DB_HOST': 'db.test', 'DB_PORT': '3307'}, clear=True)
    def test_usesConfiguredHostAndPort(self, mock_connect):
        database._get_connection()

        mock_connect.assert_called_once_with(user='test_user', password='test_password',
                                             host='db.test', port=3307, database='test_forum')


class DatabaseQueries_Should(unittest.TestCase):

    def setUp(self):
        connection_patch = patch('data.database._get_connection')
        self.mock_connection = connection_patch.start()
        self.addCleanup(connection_patch.stop)
        self.connection = self.mock_connection.return_value.__enter__.return_value
        self.cursor = self.connection.cursor.return_value

    def test_returnsRows_withoutCommittingRead(self):
        self.cursor.__iter__.return_value = iter([(4, 'test_user')])
        sql = 'SELECT user_id, username FROM users WHERE user_id = ?;'

        result = database.read_query(sql, (4,))

        self.assertEqual([(4, 'test_user')], result)
        self.cursor.execute.assert_called_once_with(sql, (4,))
        self.connection.commit.assert_not_called()
        self.mock_connection.return_value.__exit__.assert_called_once_with(None, None, None)

    def test_returnsLastRowId_andCommitsInsert(self):
        self.cursor.lastrowid = 7
        sql = 'INSERT INTO roles (role_name) VALUES (?);'

        result = database.insert_query(sql, ('user',))

        self.assertEqual(7, result)
        self.cursor.execute.assert_called_once_with(sql, ('user',))
        self.connection.commit.assert_called_once_with()

    def test_returnsAffectedRows_andCommitsUpdate(self):
        self.cursor.rowcount = 2
        sql = 'UPDATE users SET is_blocked = TRUE WHERE role_id = ?;'

        result = database.update_query(sql, (3,))

        self.assertEqual(2, result)
        self.cursor.execute.assert_called_once_with(sql, (3,))
        self.connection.commit.assert_called_once_with()
