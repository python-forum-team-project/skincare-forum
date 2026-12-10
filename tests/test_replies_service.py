import sqlite3
import unittest
from datetime import datetime
from unittest.mock import patch

from data.models.reply import Reply
from data.models.topics import Topic
from data.models.user import User
from services import replies_service

NOW = datetime(2026, 11, 23, 12, 0)
ROW = (1, 10, 5, 'Nice topic', NOW)  # reply_id, topic_id, author_id, content, created_at


class RepliesServiceShould(unittest.TestCase):

    @patch('services.replies_service.read_query', return_value=[(3,)])
    def test_countsReplies(self, mock_read):
        self.assertEqual(3, replies_service.get_replies_count())
        mock_read.assert_called_once_with('SELECT COUNT(*) FROM replies')

    @patch('services.replies_service.read_query')
    def test_getAdminRepliesByAuthor_returnsNewestRepliesWithTopicTitles(self, mock_read):
        mock_read.return_value = [(*ROW, 'Related topic')]

        self.assertEqual([(Reply.from_query_result(*ROW), 'Related topic')], replies_service.get_admin_replies_by_author(5))
        sql, params = mock_read.call_args.args
        self.assertEqual((5,), params)
        self.assertIn('WHERE r.author_id = ?', sql)
        self.assertIn('ORDER BY r.created_at DESC, r.reply_id DESC', sql)

    @patch('services.replies_service.read_query')
    def test_getByTopic_returnsReplies(self, mock_read):
        mock_read.return_value = [ROW]

        result = replies_service.get_by_topic(10)

        self.assertEqual([Reply.from_query_result(*ROW)], result)

    @patch('services.replies_service.read_query')
    def test_getByTopic_returnsEmptyList_whenNoReplies(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], replies_service.get_by_topic(10))

    @patch('services.replies_service.read_query')
    def test_getById_returnsReply_whenFound(self, mock_read):
        mock_read.return_value = [ROW]

        result = replies_service.get_by_id(1)

        self.assertEqual(Reply.from_query_result(*ROW), result)

    @patch('services.replies_service.read_query')
    def test_getById_returnsNone_whenMissing(self, mock_read):
        mock_read.return_value = []

        self.assertIsNone(replies_service.get_by_id(99))

    @patch('services.replies_service.read_query')
    def test_exists_returnsTrue_whenFound(self, mock_read):
        mock_read.return_value = [(1,)]

        self.assertTrue(replies_service.exists(1))

    @patch('services.replies_service.read_query')
    def test_exists_returnsFalse_whenMissing(self, mock_read):
        mock_read.return_value = []

        self.assertFalse(replies_service.exists(99))

    @patch('services.replies_service.read_query')
    def test_belongsToTopic_returnsTrue_whenFound(self, mock_read):
        mock_read.return_value = [(1,)]

        self.assertTrue(replies_service.belongs_to_topic(1, 10))

    @patch('services.replies_service.read_query')
    def test_belongsToTopic_returnsFalse_whenMissing(self, mock_read):
        mock_read.return_value = []

        self.assertFalse(replies_service.belongs_to_topic(1, 99))

    @patch('services.replies_service.read_query')
    def test_getByAuthor_returnsReplies(self, mock_read):
        mock_read.return_value = [ROW]

        result = replies_service.get_by_author(5)

        self.assertEqual([Reply.from_query_result(*ROW)], result)

    @patch('services.replies_service.read_query')
    @patch('services.replies_service.insert_query')
    def test_create_savesReply_andReturnsIt(self, mock_insert, mock_read):
        mock_insert.return_value = 1
        mock_read.return_value = [ROW]
        reply = Reply(topic_id=10, author_id=5, content='Nice topic')

        result = replies_service.create(reply)

        self.assertEqual((10, 5, 'Nice topic'), mock_insert.call_args[0][1])
        self.assertEqual(Reply.from_query_result(*ROW), result)

    @patch('services.replies_service.read_query')
    @patch('services.replies_service.update_query')
    def test_update_changesContent_andReturnsReply(self, mock_update, mock_read):
        mock_read.return_value = [ROW]

        result = replies_service.update(1, 'New text')

        self.assertEqual(('New text', 1), mock_update.call_args[0][1])
        self.assertEqual(Reply.from_query_result(*ROW), result)

    @patch('services.replies_service.update_query')
    def test_delete_callsDatabaseWithReplyId(self, mock_update):
        replies_service.delete(1)

        self.assertEqual((1,), mock_update.call_args[0][1])
        
    @patch('services.replies_service.read_query')
    def test_getTopic_returnsTopic_whenTopicExists(self, mock_read):
        mock_read.return_value = [(1, 4, 'A title', 'Some content', False, True)]

        result = replies_service.get_topic(1)

        self.assertIsInstance(result, Topic)
        self.assertEqual(1, result.topic_id)
        self.assertEqual(4, result.author_id)
        self.assertTrue(result.is_locked)

    @patch('services.replies_service.read_query')
    def test_getTopic_returnsNone_whenTopicIsMissing(self, mock_read):
        mock_read.return_value = []

        self.assertIsNone(replies_service.get_topic(99))

    @patch('services.replies_service.read_query')
    def test_getTopicMemberIds_returnsListOfIds(self, mock_read):
        mock_read.return_value = [(2,), (5,)]

        self.assertEqual([2, 5], replies_service.get_topic_member_ids(14))

    @patch('services.replies_service.read_query')
    def test_getTopicMemberIds_returnsEmptyList_whenNoMembers(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], replies_service.get_topic_member_ids(1))
        
        
    @patch('services.replies_service.read_query')
    def test_getPublicByAuthor_returnsRepliesOfAuthor(self, mock_read):
        mock_read.return_value = [(1, 2, 4, 'A valid reply', None, 'Public topic')]

        result = replies_service.get_public_by_author(4)

        self.assertEqual(1, len(result))
        self.assertEqual(4, result[0].author_id)
        self.assertEqual(2, result[0].topic_id)

    @patch('services.replies_service.read_query')
    def test_getPublicByAuthor_returnsEmptyList_whenNoReplies(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], replies_service.get_public_by_author(4))
        
    @patch('services.replies_service.update_query')
    def test_setBestReply_savesBestReply(self, mock_update):
        replies_service.set_best_reply(1, 5)
        mock_update.assert_called_once()
        params = mock_update.call_args[0][1]
        self.assertEqual((1,5,5), params)
        
    @patch('services.replies_service.read_query')
    def test_getBestReply_returnsReply(self, mock_read):
        mock_read.return_value = [(5,1,4, 'A valid reply', None)]
        result = replies_service.get_best_reply(1)
        self.assertEqual(5, result.reply_id)
        
    @patch('services.replies_service.read_query')
    def test_getBestReply_returnsNone_whenNoBestReply(self, mock_read):
        mock_read.return_value = []
        self.assertIsNone(replies_service.get_best_reply(1))
        
    @patch('services.replies_service.update_query')
    def test_removeBestReply_deletesBestReply(self, mock_update):
        replies_service.remove_best_reply(1)
        mock_update.assert_called_once()
        params = mock_update.call_args[0][1]
        self.assertEqual((1,),params)


class OwnRepliesServiceShould(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('''
            CREATE TABLE topics (topic_id INTEGER PRIMARY KEY, author_id INTEGER, title TEXT, is_private BOOLEAN, is_locked BOOLEAN);
            CREATE TABLE topic_members (topic_id INTEGER, user_id INTEGER);
            CREATE TABLE replies (reply_id INTEGER PRIMARY KEY, topic_id INTEGER, author_id INTEGER, content TEXT, created_at TEXT);
            INSERT INTO topics VALUES
                (10, 9, 'Public discussion', FALSE, FALSE),
                (20, 5, 'Own private discussion', TRUE, FALSE),
                (30, 9, 'Private discussion for members', TRUE, FALSE),
                (40, 9, 'Inaccessible private discussion', TRUE, FALSE),
                (50, 9, 'Locked private discussion for members', TRUE, TRUE),
                (60, 9, 'Locked public discussion', FALSE, TRUE);
            INSERT INTO topic_members VALUES (30, 5), (40, 9), (50, 5);
            INSERT INTO replies VALUES
                (11, 10, 5, 'Public reply', '2026-11-23 10:00:00'),
                (12, 20, 5, 'Reply in my own topic', '2026-11-23 12:00:00'),
                (13, 30, 5, 'Private member reply', '2026-11-23 13:00:00'),
                (14, 40, 5, 'Inaccessible reply', '2026-11-23 14:00:00'),
                (15, 50, 5, 'Reply in a locked private topic', '2026-11-23 13:00:00'),
                (16, 10, 9, 'Reply by another user', '2026-11-23 15:00:00'),
                (17, 99, 5, 'Reply without a topic', '2026-11-23 16:00:00'),
                (18, 60, 5, 'Reply in a locked public topic', '2026-11-23 09:00:00'),
                (19, 40, 7, 'Only reply in an inaccessible topic', '2026-11-23 10:00:00');
        ''')
        self.user = User(user_id=5, username='test_user', role_name='user', is_blocked=False)

    def test_getOwnReplies_returnsOnlyAccessibleOwnRepliesNewestFirst(self):
        with patch('services.replies_service.read_query', side_effect=self.db.execute):
            result = replies_service.get_own_replies(self.user)

        self.assertEqual([15, 13, 12, 11, 18], [reply.reply_id for reply, _ in result])
        self.assertEqual([5] * 5, [reply.author_id for reply, _ in result])
        self.assertEqual((Reply(topic_id=10, reply_id=11, author_id=5, content='Public reply',
                                created_at=datetime(2026, 11, 23, 10, 0)), 'Public discussion'), result[3])

    def test_getOwnReplies_preservesExistingPrivateTopicAccessForEachRole(self):
        for role, expected in (('user', [15, 13, 12, 11, 18]),
                               ('moderator', [15, 13, 12, 11, 18]),
                               ('admin', [14, 15, 13, 12, 11, 18]),
                               ('owner', [14, 15, 13, 12, 11, 18])):
            with self.subTest(role=role), patch('services.replies_service.read_query', side_effect=self.db.execute):
                self.user.role_name = role
                result = replies_service.get_own_replies(self.user)
                self.assertEqual(expected, [reply.reply_id for reply, _ in result])

    def test_getOwnReplies_excludesRepliesAfterMembershipIsRevoked(self):
        with patch('services.replies_service.read_query', side_effect=self.db.execute):
            self.assertIn(13, [reply.reply_id for reply, _ in replies_service.get_own_replies(self.user)])

            self.db.execute('DELETE FROM topic_members WHERE topic_id = ? AND user_id = ?', (30, 5))

            result = replies_service.get_own_replies(self.user)
            self.assertEqual([15, 12, 11, 18], [reply.reply_id for reply, _ in result])
            self.assertNotIn('Private discussion for members', [title for _, title in result])

    def test_getOwnReplies_excludesDeletedReplies(self):
        self.db.execute('DELETE FROM replies WHERE reply_id = ?', (11,))

        with patch('services.replies_service.read_query', side_effect=self.db.execute):
            result = replies_service.get_own_replies(self.user)

        self.assertEqual([15, 13, 12, 18], [reply.reply_id for reply, _ in result])

    def test_getOwnReplies_returnsEmptyList_whenUserHasNoReplies(self):
        self.user.user_id = 8
        with patch('services.replies_service.read_query', side_effect=self.db.execute):
            self.assertEqual([], replies_service.get_own_replies(self.user))

    def test_getOwnReplies_returnsEmptyList_whenEveryReplyIsInaccessible(self):
        self.user.user_id = 7
        with patch('services.replies_service.read_query', side_effect=self.db.execute):
            self.assertEqual([], replies_service.get_own_replies(self.user))


if __name__ == '__main__':
    unittest.main()
