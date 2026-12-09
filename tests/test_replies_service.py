import unittest
from datetime import datetime
from unittest.mock import patch

from data.models.reply import Reply
from data.models.topics import Topic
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
        mock_read.return_value = [(1, 2, 4, 'A valid reply', None)]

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


if __name__ == '__main__':
    unittest.main()