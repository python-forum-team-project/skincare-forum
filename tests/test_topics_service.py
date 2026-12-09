import unittest
from unittest.mock import patch, Mock

from services import topics_service
from common import errors
from data.models.topics import Topic, TopicCreate, TopicUpdate, TopicListItem, TopicMember
from data.models.user import User



VALID_TITLE = 'A valid topic title'
VALID_CONTENT = 'A valid topic content that is at least 32 chars'


def make_user(user_id=4, role='user', is_blocked=False):
    return User(user_id=user_id, username='test_user', role_name=role, is_blocked=is_blocked)


def make_topic(topic_id=1, author_id=4, is_locked=False, is_private=False):
    return Topic(topic_id=topic_id, author_id=author_id, title=VALID_TITLE,
                 content=VALID_CONTENT, is_private=is_private, is_locked=is_locked)


def make_topic_create(title=VALID_TITLE, content=VALID_CONTENT, is_private=False):
    return TopicCreate(title=title, content=content, is_private=is_private)


def make_topic_update(title='An updated topic title', content='Updated content that is also at least 32 chars'):
    return TopicUpdate(title=title, content=content)



TOPIC_MODEL_ROW = (1, 4, VALID_TITLE, VALID_CONTENT, False, False)
TOPIC_ROW = (1, 'test_user', VALID_TITLE, VALID_CONTENT, '2026-11-21 12:00:00', False, False,
             'admin', '/static/avatars/test.png')
REPLY_ROW_1 = (10, 1, 5, 'First reply', '2026-11-21 12:05:00', 'nora', 'moderator', None, 3, 1)
REPLY_ROW_2 = (11, 1, 6, 'Second reply', '2026-11-21 12:10:00', 'petar_g', 'user', None, 0, 0)






@patch('services.topics_service.update_query')
@patch('services.topics_service._get_topic_model')
class DeleteTopic_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_get, mock_update):
        mock_get.return_value = None

        result = topics_service.delete_topic(99, make_user())

        self.assertEqual(errors.TOPIC_NOT_FOUND, result)
        mock_update.assert_not_called()

    def test_returnsCannotDelete_whenUserIsNotAuthorOrAdmin(self, mock_get, mock_update):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.delete_topic(1, make_user(user_id=7))

        self.assertEqual(errors.CANNOT_DELETE_TOPIC, result)
        mock_update.assert_not_called()

    def test_deletesTopic_whenUserIsAuthor(self, mock_get, mock_update):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.delete_topic(1, make_user(user_id=4))

        self.assertIsNone(result)
        mock_update.assert_called_once()

    def test_deletesTopic_whenUserIsAdmin(self, mock_get, mock_update):
        mock_get.return_value = make_topic(author_id=4)

        topics_service.delete_topic(1, make_user(user_id=1, role='admin'))

        mock_update.assert_called_once()




class TopicResponseModels_Should(unittest.TestCase):

    @patch('services.topics_service.read_query')
    def test_mapsTopicAndReplies_fromDatabaseRows(self, mock_read):
        mock_read.side_effect = [[TOPIC_MODEL_ROW], [], [TOPIC_ROW], [REPLY_ROW_1, REPLY_ROW_2]]

        topic = topics_service.get_topic_by_id(1, None)

        self.assertEqual(TOPIC_ROW[:4], (topic.id, topic.author, topic.title, topic.content))
        self.assertEqual(TOPIC_ROW[5:7], (topic.is_locked, topic.is_private))
        self.assertEqual([REPLY_ROW_1[0], REPLY_ROW_2[0]], [reply.reply_id for reply in topic.replies])
        self.assertEqual(REPLY_ROW_1[5], topic.replies[0].author)
        self.assertEqual(REPLY_ROW_1[3], topic.replies[0].content)


@patch('services.topics_service.TopicResponse')
@patch('services.topics_service.TopicReply')
@patch('services.topics_service.read_query')
class GetTopicById_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_read, mock_reply, mock_response):
        mock_read.return_value = []

        result = topics_service.get_topic_by_id(99, None)

        self.assertEqual(errors.TOPIC_NOT_FOUND, result)

    def test_doesNotQueryReplies_whenTopicDoesNotExist(self, mock_read, mock_reply, mock_response):
        mock_read.return_value = []

        topics_service.get_topic_by_id(99, None)

        mock_read.assert_called_once()
        mock_response.from_query_results.assert_not_called()

    def test_returnsNotFound_whenTopicDisappearsBeforeContentIsRead(self, mock_read, mock_reply, mock_response):
        mock_read.side_effect = [[TOPIC_MODEL_ROW], [], []]

        result = topics_service.get_topic_by_id(1, None)

        self.assertEqual(errors.TOPIC_NOT_FOUND, result)
        self.assertEqual(3, mock_read.call_count)
        mock_reply.from_query_result.assert_not_called()
        mock_response.from_query_results.assert_not_called()

    def test_returnsTopicResponse_whenTopicExists(self, mock_read, mock_reply, mock_response):
        mock_read.side_effect = [[TOPIC_MODEL_ROW], [], [TOPIC_ROW], []]

        result = topics_service.get_topic_by_id(1, None)

        self.assertEqual(mock_response.from_query_results.return_value, result)

    def test_passesTopicRowAndReplies_toTopicResponse(self, mock_read, mock_reply, mock_response):
        mock_read.side_effect = [[TOPIC_MODEL_ROW], [], [TOPIC_ROW], [REPLY_ROW_1, REPLY_ROW_2]]
        mock_reply.from_query_result.side_effect = ['reply_1', 'reply_2']

        topics_service.get_topic_by_id(1, None)

        mock_response.from_query_results.assert_called_once_with(*TOPIC_ROW, replies=['reply_1', 'reply_2'])

    def test_passesEmptyReplies_whenTopicHasNoReplies(self, mock_read, mock_reply, mock_response):
        mock_read.side_effect = [[TOPIC_MODEL_ROW], [], [TOPIC_ROW], []]

        topics_service.get_topic_by_id(1, None)

        mock_reply.from_query_result.assert_not_called()
        mock_response.from_query_results.assert_called_once_with(*TOPIC_ROW, replies=[])

    def test_buildsOneReply_perReplyRow(self, mock_read, mock_reply, mock_response):
        mock_read.side_effect = [[TOPIC_MODEL_ROW], [], [TOPIC_ROW], [REPLY_ROW_1, REPLY_ROW_2]]

        topics_service.get_topic_by_id(1, None)

        self.assertEqual(2, mock_reply.from_query_result.call_count)
        mock_reply.from_query_result.assert_any_call(*REPLY_ROW_1)
        mock_reply.from_query_result.assert_any_call(*REPLY_ROW_2)

    def test_requiresLogin_whenGuestViewsPrivateTopic(self, mock_read, mock_reply, mock_response):
        private_topic = (1, 4, VALID_TITLE, VALID_CONTENT, True, False)
        mock_read.side_effect = [[private_topic], []]

        result = topics_service.get_topic_by_id(1, None)

        self.assertEqual(errors.LOGIN_REQUIRED, result)
        mock_response.from_query_results.assert_not_called()

    def test_deniesPrivateTopic_whenUserIsNotMember(self, mock_read, mock_reply, mock_response):
        private_topic = (1, 4, VALID_TITLE, VALID_CONTENT, True, False)
        mock_read.side_effect = [[private_topic], [(5,)]]

        result = topics_service.get_topic_by_id(1, make_user(user_id=7))

        self.assertEqual(errors.CANNOT_VIEW_TOPIC, result)
        mock_response.from_query_results.assert_not_called()




@patch('services.topics_service.get_topic_by_id')
@patch('services.topics_service.insert_query')
class CreateTopic_Should(unittest.TestCase):

    def test_returnsUserIsBlocked_whenAuthorIsBlocked(self, mock_insert, mock_get):
        result = topics_service.create_topic(make_topic_create(), make_user(is_blocked=True))

        self.assertEqual(errors.USER_IS_BLOCKED, result)

    def test_doesNotInsert_whenAuthorIsBlocked(self, mock_insert, mock_get):
        topics_service.create_topic(make_topic_create(), make_user(is_blocked=True))

        mock_insert.assert_not_called()
        mock_get.assert_not_called()

    def test_insertsTopic_withAuthorIdAndTopicData(self, mock_insert, mock_get):
        topic = make_topic_create(is_private=True)

        topics_service.create_topic(topic, make_user(user_id=4))

        mock_insert.assert_called_once()
        params = mock_insert.call_args[0][1]
        self.assertEqual((4, topic.title, topic.content, True), params)

    def test_fetchesTopic_byNewId_asTheAuthor(self, mock_insert, mock_get):
        mock_insert.return_value = 42
        author = make_user()

        topics_service.create_topic(make_topic_create(), author)

        mock_get.assert_called_once_with(42, author)

    def test_returnsCreatedTopic(self, mock_insert, mock_get):
        mock_insert.return_value = 42
        mock_get.return_value = 'created topic'

        result = topics_service.create_topic(make_topic_create(), make_user())

        self.assertEqual('created topic', result)




@patch('services.topics_service.get_topic_by_id')
@patch('services.topics_service.update_query')
@patch('services.topics_service._get_topic_model')
class UpdateTopic_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_model, mock_update, mock_get):
        mock_model.return_value = None

        result = topics_service.update_topic(99, make_topic_update(), make_user())

        self.assertEqual(errors.TOPIC_NOT_FOUND, result)
        mock_update.assert_not_called()

    def test_returnsCannotEdit_whenUserIsNotAuthor(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic(author_id=4)

        result = topics_service.update_topic(1, make_topic_update(), make_user(user_id=7))

        self.assertEqual(errors.CANNOT_EDIT_TOPIC, result)
        mock_update.assert_not_called()

    def test_returnsCannotEdit_whenTopicIsLocked(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic(author_id=4, is_locked=True)

        result = topics_service.update_topic(1, make_topic_update(), make_user(user_id=4))

        self.assertEqual(errors.CANNOT_EDIT_TOPIC, result)
        mock_update.assert_not_called()

    def test_returnsCannotEdit_whenUserIsBlocked(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic(author_id=4)

        result = topics_service.update_topic(1, make_topic_update(), make_user(user_id=4, is_blocked=True))

        self.assertEqual(errors.CANNOT_EDIT_TOPIC, result)
        mock_update.assert_not_called()

    def test_returnsCannotEdit_whenAdminIsNotAuthor(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic(author_id=4)

        result = topics_service.update_topic(1, make_topic_update(), make_user(user_id=1, role='admin'))

        self.assertEqual(errors.CANNOT_EDIT_TOPIC, result)
        mock_update.assert_not_called()

    def test_updatesTopic_withNewTitleAndContent(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic(topic_id=1, author_id=4)
        updated = make_topic_update()

        topics_service.update_topic(1, updated, make_user(user_id=4))

        mock_update.assert_called_once()
        params = mock_update.call_args[0][1]
        self.assertEqual((updated.title, updated.content, 1), params)

    def test_returnsUpdatedTopic_whenUserIsAuthor(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic(topic_id=1, author_id=4)
        mock_get.return_value = 'updated topic'

        author = make_user(user_id=4)

        result = topics_service.update_topic(1, make_topic_update(), author)

        mock_get.assert_called_once_with(1, author)
        self.assertEqual('updated topic', result)




@patch('services.topics_service.update_query')
@patch('services.topics_service._get_topic_model')
class DeleteTopic_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_get, mock_update):
        mock_get.return_value = None

        result = topics_service.delete_topic(99, make_user())

        self.assertEqual(errors.TOPIC_NOT_FOUND, result)
        mock_update.assert_not_called()

    def test_returnsCannotDelete_whenUserIsNotAuthorOrAdmin(self, mock_get, mock_update):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.delete_topic(1, make_user(user_id=7))

        self.assertEqual(errors.CANNOT_DELETE_TOPIC, result)
        mock_update.assert_not_called()

    def test_deletesTopic_whenUserIsAuthor(self, mock_get, mock_update):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.delete_topic(1, make_user(user_id=4))

        self.assertIsNone(result)
        mock_update.assert_called_once()

    def test_deletesTopic_whenUserIsAdmin(self, mock_get, mock_update):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.delete_topic(1, make_user(user_id=1, role='admin'))

        self.assertIsNone(result)
        mock_update.assert_called_once()

    def test_deletesTopic_whenTopicIsLocked(self, mock_get, mock_update):
        mock_get.return_value = make_topic(author_id=4, is_locked=True)

        topics_service.delete_topic(1, make_user(user_id=4))

        mock_update.assert_called_once()

    def test_deletesCorrectTopic(self, mock_get, mock_update):
        mock_get.return_value = make_topic(topic_id=3, author_id=4)

        topics_service.delete_topic(3, make_user(user_id=4))

        params = mock_update.call_args[0][1]
        self.assertEqual((3,), params)




@patch('services.topics_service.read_query')
class GetTopicsCount_Should(unittest.TestCase):

    def test_returnsCount_fromQueryResult(self, mock_read):
        mock_read.return_value = [(5,)]

        self.assertEqual(5, topics_service.get_topics_count())

    def test_returnsZero_whenNoTopics(self, mock_read):
        mock_read.return_value = [(0,)]

        self.assertEqual(0, topics_service.get_topics_count())




@patch('services.topics_service.Topic')
@patch('services.topics_service.read_query')
class GetTopicModel_Should(unittest.TestCase):

    def test_returnsNone_whenTopicDoesNotExist(self, mock_read, mock_topic):
        mock_read.return_value = []

        self.assertIsNone(topics_service._get_topic_model(99))

    def test_returnsTopic_whenTopicExists(self, mock_read, mock_topic):
        row = (1, 4, VALID_TITLE, VALID_CONTENT, False, False)
        mock_read.return_value = [row]

        result = topics_service._get_topic_model(1)

        mock_topic.from_query_result.assert_called_once_with(*row)
        self.assertEqual(mock_topic.from_query_result.return_value, result)


@patch('services.topics_service.get_topic_by_id')
@patch('services.topics_service.update_query')
@patch('services.topics_service._get_topic_model')
class SetTopicLock_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_model, mock_update, mock_get):
        mock_model.return_value = None

        result = topics_service.set_topic_lock(99, True, make_user(role='admin'))

        self.assertEqual(errors.TOPIC_NOT_FOUND, result)
        mock_update.assert_not_called()

    def test_returnsCannotLock_whenUserIsNotAdmin(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic()

        result = topics_service.set_topic_lock(1, True, make_user())

        self.assertEqual(errors.CANNOT_LOCK_TOPIC, result)
        mock_update.assert_not_called()

    def test_updatesLockAndReturnsTopic_whenUserIsAdmin(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic()
        mock_get.return_value = 'locked topic'
        admin = make_user(role='admin')

        result = topics_service.set_topic_lock(1, True, admin)

        self.assertEqual('locked topic', result)
        self.assertEqual((True, 1), mock_update.call_args.args[1])
        mock_get.assert_called_once_with(1, admin)


@patch('services.topics_service.read_query')
class GetAllTopics_Should(unittest.TestCase):

    def test_returnsPublicTopics_whenViewerIsGuest(self, mock_read):
        row = (1, 'test_user', VALID_TITLE, '2026-11-21 12:00:00', False, False, 2)
        mock_read.return_value = [row]

        result = topics_service.get_all_topics()

        self.assertEqual([TopicListItem.from_query_results(*row)], result)
        sql, params = mock_read.call_args.args
        self.assertIn('WHERE t.is_private = FALSE', sql)
        self.assertIn('ORDER BY t.created_at DESC, t.topic_id DESC', sql)
        self.assertEqual((10, 0), params)

    def test_combinesSearchMembershipAndPagination_whenViewerIsUser(self, mock_read):
        mock_read.return_value = []

        result = topics_service.get_all_topics(search='SPF', sort='replies', page=3, limit=5, user=make_user())

        self.assertEqual([], result)
        sql, params = mock_read.call_args.args
        self.assertIn('(t.title LIKE ? OR t.content LIKE ?) AND', sql)
        self.assertIn('OR t.author_id = ?', sql)
        self.assertIn('WHERE tm.user_id = ?', sql)
        self.assertIn('ORDER BY reply_count DESC, t.topic_id DESC', sql)
        self.assertEqual(('%SPF%', '%SPF%', 4, 4, 5, 10), params)

    def test_omitsPrivacyFilter_whenViewerIsAdmin(self, mock_read):
        mock_read.return_value = []

        topics_service.get_all_topics(sort='oldest', user=make_user(role='admin'))

        sql, params = mock_read.call_args.args
        self.assertNotIn('WHERE', sql)
        self.assertIn('ORDER BY t.created_at ASC, t.topic_id ASC', sql)
        self.assertEqual((10, 0), params)


@patch('services.topics_service.read_query')
class GetUserTopics_Should(unittest.TestCase):

    def test_returnsAuthorsTopics_newestFirst(self, mock_read):
        rows = [(8, 'test_user', 'A private and locked topic', '2026-11-22 12:00:00', True, True, 2),
                (4, 'test_user', VALID_TITLE, '2026-11-21 12:00:00', False, False, 0)]
        mock_read.return_value = rows

        self.assertEqual([TopicListItem.from_query_results(*row) for row in rows], topics_service.get_user_topics(4))
        sql, params = mock_read.call_args.args
        self.assertEqual((4,), params)
        self.assertIn('WHERE t.author_id = ?', sql)
        self.assertIn('ORDER BY t.created_at DESC, t.topic_id DESC', sql)
        self.assertIn('WHERE r.topic_id = t.topic_id', sql)
        self.assertNotIn('t.is_private = FALSE', sql)


@patch('services.topics_service.get_topic_by_id')
@patch('services.topics_service.update_query')
@patch('services.topics_service._get_topic_model')
class SetTopicPrivacy_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_model, mock_update, mock_get):
        mock_model.return_value = None

        result = topics_service.set_topic_privacy(99, True, make_user())

        self.assertEqual(errors.TOPIC_NOT_FOUND, result)
        mock_update.assert_not_called()

    def test_returnsCannotChangePrivacy_whenUserIsNotAuthor(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic()

        result = topics_service.set_topic_privacy(1, True, make_user(user_id=7))

        self.assertEqual(errors.CANNOT_CHANGE_PRIVACY, result)
        mock_update.assert_not_called()

    def test_updatesPrivacyAndReturnsTopic_whenUserIsAuthor(self, mock_model, mock_update, mock_get):
        mock_model.return_value = make_topic()
        mock_get.return_value = 'private topic'
        author = make_user()

        result = topics_service.set_topic_privacy(1, True, author)

        self.assertEqual('private topic', result)
        self.assertEqual((True, 1), mock_update.call_args.args[1])
        mock_get.assert_called_once_with(1, author)


@patch('services.topics_service._fetch_topic_members')
@patch('services.topics_service._get_topic_member_ids', return_value=[5])
@patch('services.topics_service._get_topic_model')
class GetTopicMembers_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_model, mock_ids, mock_members):
        mock_model.return_value = None

        self.assertEqual(errors.TOPIC_NOT_FOUND, topics_service.get_topic_members(99, make_user()))
        mock_members.assert_not_called()

    def test_returnsTopicIsPublic_whenTopicIsPublic(self, mock_model, mock_ids, mock_members):
        mock_model.return_value = make_topic()

        self.assertEqual(errors.TOPIC_IS_PUBLIC, topics_service.get_topic_members(1, make_user()))
        mock_ids.assert_not_called()

    def test_requiresLogin_whenGuestRequestsMembers(self, mock_model, mock_ids, mock_members):
        mock_model.return_value = make_topic(is_private=True)

        self.assertEqual(errors.LOGIN_REQUIRED, topics_service.get_topic_members(1, None))
        mock_members.assert_not_called()

    def test_deniesMemberList_whenUserIsNotMember(self, mock_model, mock_ids, mock_members):
        mock_model.return_value = make_topic(is_private=True)

        self.assertEqual(errors.CANNOT_VIEW_TOPIC, topics_service.get_topic_members(1, make_user(user_id=7)))
        mock_members.assert_not_called()

    def test_returnsMembers_whenUserIsMember(self, mock_model, mock_ids, mock_members):
        mock_model.return_value = make_topic(is_private=True)
        mock_members.return_value = [TopicMember(user_id=5, username='member')]

        result = topics_service.get_topic_members(1, make_user(user_id=5))

        self.assertEqual(mock_members.return_value, result)
        mock_members.assert_called_once_with(1)


@patch('services.topics_service._fetch_topic_members')
@patch('services.topics_service.insert_query')
@patch('services.topics_service._get_topic_member_ids', return_value=[5])
@patch('services.topics_service.get_user_by_id', return_value=make_user(user_id=7))
@patch('services.topics_service._get_topic_model', return_value=make_topic(is_private=True))
class AddTopicMember_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_model, mock_user, mock_ids, mock_insert, mock_members):
        mock_model.return_value = None

        self.assertEqual(errors.TOPIC_NOT_FOUND, topics_service.add_topic_member(99, make_user(), 7))
        mock_insert.assert_not_called()

    def test_returnsTopicIsPublic_whenTopicIsPublic(self, mock_model, mock_user, mock_ids, mock_insert, mock_members):
        mock_model.return_value = make_topic()

        self.assertEqual(errors.TOPIC_IS_PUBLIC, topics_service.add_topic_member(1, make_user(), 7))
        mock_insert.assert_not_called()

    def test_deniesAddingMember_whenUserCannotManageMembers(self, mock_model, mock_user, mock_ids, mock_insert, mock_members):
        result = topics_service.add_topic_member(1, make_user(user_id=5), 7)

        self.assertEqual(errors.CANNOT_MANAGE_MEMBERS, result)
        mock_user.assert_not_called()
        mock_insert.assert_not_called()

    def test_returnsUserNotFound_whenNewMemberDoesNotExist(self, mock_model, mock_user, mock_ids, mock_insert, mock_members):
        mock_user.return_value = None

        self.assertEqual(errors.USER_NOT_FOUND, topics_service.add_topic_member(1, make_user(), 7))
        mock_user.assert_called_once_with(7)
        mock_insert.assert_not_called()

    def test_doesNotAddAuthor_asMember(self, mock_model, mock_user, mock_ids, mock_insert, mock_members):
        mock_user.return_value = make_user()

        self.assertEqual(errors.AUTHOR_IS_ALREADY_A_MEMBER, topics_service.add_topic_member(1, make_user(), 4))
        mock_insert.assert_not_called()

    def test_doesNotAddMemberTwice(self, mock_model, mock_user, mock_ids, mock_insert, mock_members):
        mock_user.return_value = make_user(user_id=5)

        self.assertEqual(errors.ALREADY_A_MEMBER, topics_service.add_topic_member(1, make_user(), 5))
        mock_insert.assert_not_called()

    def test_insertsNewMember_andReturnsUpdatedList(self, mock_model, mock_user, mock_ids, mock_insert, mock_members):
        mock_members.return_value = [TopicMember(user_id=7, username='member')]

        result = topics_service.add_topic_member(1, make_user(), 7)

        self.assertEqual(mock_members.return_value, result)
        mock_insert.assert_called_once()
        self.assertEqual((1, 7), mock_insert.call_args.args[1])
        mock_members.assert_called_once_with(1)


@patch('services.topics_service.update_query')
@patch('services.topics_service._get_topic_member_ids', return_value=[5])
@patch('services.topics_service._get_topic_model', return_value=make_topic(is_private=True))
class RemoveTopicMember_Should(unittest.TestCase):

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_model, mock_ids, mock_update):
        mock_model.return_value = None

        self.assertEqual(errors.TOPIC_NOT_FOUND, topics_service.remove_topic_member(99, make_user(), 5))
        mock_update.assert_not_called()

    def test_deniesRemovingAnotherMember_whenUserCannotManageMembers(self, mock_model, mock_ids, mock_update):
        result = topics_service.remove_topic_member(1, make_user(user_id=7), 5)

        self.assertEqual(errors.CANNOT_MANAGE_MEMBERS, result)
        mock_ids.assert_not_called()
        mock_update.assert_not_called()

    def test_returnsNotAMember_whenUserIsNotOnMemberList(self, mock_model, mock_ids, mock_update):
        self.assertEqual(errors.NOT_A_MEMBER, topics_service.remove_topic_member(1, make_user(), 7))
        mock_update.assert_not_called()

    def test_removesMember_whenMemberLeavesTopic(self, mock_model, mock_ids, mock_update):
        result = topics_service.remove_topic_member(1, make_user(user_id=5), 5)

        self.assertIsNone(result)
        mock_update.assert_called_once()
        self.assertEqual((1, 5), mock_update.call_args.args[1])


@patch('services.topics_service.read_query')
class FetchTopicMembers_Should(unittest.TestCase):

    def test_returnsTopicMembers_fromQueryRows(self, mock_read):
        mock_read.return_value = [(5, 'anna'), (7, 'maria')]

        result = topics_service._fetch_topic_members(1)

        self.assertEqual([TopicMember(user_id=5, username='anna'), TopicMember(user_id=7, username='maria')], result)
        self.assertEqual((1,), mock_read.call_args.args[1])

    def test_returnsEmptyList_whenTopicHasNoMembers(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], topics_service._fetch_topic_members(1))



@patch('services.topics_service._get_topic_member_ids', return_value=[])
@patch('services.topics_service._get_topic_model')
class GetTopicPermissions_Should(unittest.TestCase):

    def test_returnsAllFalse_whenTopicDoesNotExist(self, mock_get, mock_members):
        mock_get.return_value = None

        result = topics_service.get_topic_permissions(99, make_user())

        self.assertFalse(any(result.values()))

    def test_returnsAllFalse_forGuest(self, mock_get, mock_members):
        mock_get.return_value = make_topic()

        result = topics_service.get_topic_permissions(1, None)

        self.assertFalse(any(result.values()))
        mock_members.assert_not_called()

    def test_authorCanDoEverything_exceptLock(self, mock_get, mock_members):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.get_topic_permissions(1, make_user(user_id=4))

        self.assertEqual({'can_edit_topic': True, 'can_delete_topic': True, 'can_lock_topic': False,
                          'can_change_privacy': True, 'can_reply': True, 'can_manage_members': True,
                          'can_choose_best_reply': True, 'can_vote': True}, result)

    def test_adminCanDeleteLockChangePrivacyAndManageMembers_butNotEditOthersTopic(self, mock_get, mock_members):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.get_topic_permissions(1, make_user(user_id=1, role='admin'))

        self.assertEqual({'can_edit_topic': False, 'can_delete_topic': True, 'can_lock_topic': True,
                          'can_change_privacy': True, 'can_reply': True, 'can_manage_members': True,
                          'can_choose_best_reply': False, 'can_vote': True}, result)

    def test_otherUserCanOnlyReply_toPublicTopic(self, mock_get, mock_members):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.get_topic_permissions(1, make_user(user_id=7))

        self.assertEqual({'can_edit_topic': False, 'can_delete_topic': False, 'can_lock_topic': False,
                          'can_change_privacy': False, 'can_reply': True, 'can_manage_members': False,
                          'can_choose_best_reply': False, 'can_vote': True}, result)

    def test_nobodyCanReply_whenTopicIsLocked(self, mock_get, mock_members):
        mock_get.return_value = make_topic(author_id=4, is_locked=True)

        result = topics_service.get_topic_permissions(1, make_user(user_id=4))

        self.assertFalse(result['can_reply'])
        self.assertFalse(result['can_edit_topic'])

    def test_memberCanReply_toPrivateTopic(self, mock_get, mock_members):
        mock_get.return_value = make_topic(author_id=4, is_private=True)
        mock_members.return_value = [6]

        result = topics_service.get_topic_permissions(5, make_user(user_id=6))

        self.assertTrue(result['can_reply'])
        mock_members.assert_called_once_with(5)


    def test_authorCannotManageMembers_whenTopicIsLocked(self, mock_get, mock_members):
        mock_get.return_value = make_topic(author_id=4, is_private=True, is_locked=True)

        result = topics_service.get_topic_permissions(5, make_user(user_id=4))

        self.assertFalse(result['can_manage_members'])


    def test_blockedUserCannotVote(self, mock_get, mock_members):
        mock_get.return_value = make_topic(author_id=4)

        result = topics_service.get_topic_permissions(1, make_user(user_id=7, is_blocked=True))

        self.assertFalse(result['can_vote'])


class GetReplyPermissions_Should(unittest.TestCase):

    def make_reply(self, reply_id, author_id):
        return Mock(reply_id=reply_id, author_id=author_id)

    def test_authorCanEditAndDelete_ownReplyOnly(self):
        replies = [self.make_reply(10, author_id=4), self.make_reply(11, author_id=6)]

        result = topics_service.get_reply_permissions(replies, make_user(user_id=4))

        self.assertEqual({10: {'can_edit': True, 'can_delete': True},
                          11: {'can_edit': False, 'can_delete': False}}, result)

    def test_adminCanDelete_butNotEdit_othersReplies(self):
        result = topics_service.get_reply_permissions([self.make_reply(11, author_id=6)],
                                                      make_user(user_id=1, role='admin'))

        self.assertEqual({11: {'can_edit': False, 'can_delete': True}}, result)

    def test_guestCanDoNothing(self):
        result = topics_service.get_reply_permissions([self.make_reply(10, author_id=4)], None)

        self.assertEqual({10: {'can_edit': False, 'can_delete': False}}, result)

    def test_returnsEmptyDict_forNoReplies(self):
        self.assertEqual({}, topics_service.get_reply_permissions([], make_user()))


@patch('services.topics_service._get_topic_member_ids', return_value=[])
@patch('services.topics_service._get_topic_model')
@patch('services.topics_service.read_query')
class GetTopicByIdRealModels_Should(unittest.TestCase):
    """No model is mocked here, so these check that each SQL column lands in the right field."""

    def test_fillsAuthorRoleAndAvatar_onTopic(self, mock_read, mock_model, mock_members):
        mock_model.return_value = make_topic()
        mock_read.side_effect = [[TOPIC_ROW], []]

        result = topics_service.get_topic_by_id(1, make_user())

        self.assertEqual(('admin', '/static/avatars/test.png'), (result.author_role, result.author_avatar_url))

    def test_fillsAuthorRoleAvatarAndVoteCounts_onReplies(self, mock_read, mock_model, mock_members):
        mock_model.return_value = make_topic()
        mock_read.side_effect = [[TOPIC_ROW], [REPLY_ROW_1, REPLY_ROW_2]]

        result = topics_service.get_topic_by_id(1, make_user())

        first, second = result.replies
        self.assertEqual(('nora', 'moderator', None, 3, 1),
                         (first.author, first.author_role, first.author_avatar_url, first.likes, first.dislikes))
        self.assertEqual((0, 0), (second.likes, second.dislikes))

    def test_repliesQuery_countsLikesAndDislikesSeparately(self, mock_read, mock_model, mock_members):
        mock_model.return_value = make_topic()
        mock_read.side_effect = [[TOPIC_ROW], []]

        topics_service.get_topic_by_id(1, make_user())

        replies_sql = mock_read.call_args_list[1].args[0]
        self.assertIn('v.vote = 1', replies_sql)
        self.assertIn('v.vote = -1', replies_sql)
