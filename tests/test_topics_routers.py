import unittest
from unittest.mock import patch

from fastapi import HTTPException

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.api import topics_routers

from common import errors
from data.models.topics import AddMemberRequest, TopicCreate, TopicLock, TopicMember, TopicPrivacy, TopicUpdate
from data.models.user import User


def make_user():
    return User(user_id=4, username='test_user', role_name='user', is_blocked=False)


@patch('routers.api.topics_routers.topics_service')
class TopicsRouters_Should(unittest.TestCase):

    def test_getTopic_returnsTopicForViewer(self, mock_service):
        user = make_user()

        result = topics_routers.get_topic_by_id(7, user)

        self.assertEqual(mock_service.get_topic_by_id.return_value, result)
        mock_service.get_topic_by_id.assert_called_once_with(7, user)

    def test_getTopic_raisesExpectedError_whenTopicCannotBeViewed(self, mock_service):
        cases = (
            (errors.TOPIC_NOT_FOUND, 404, 'Topic with ID: (7) was not found!'),
            (errors.LOGIN_REQUIRED, 401, 'Log in to view this topic'),
            (errors.CANNOT_VIEW_TOPIC, 403, 'This topic is private'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_service.get_topic_by_id.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.get_topic_by_id(7, None)

                self.assertEqual(status, ctx.exception.status_code)
                self.assertEqual(detail, ctx.exception.detail)

    def test_createTopic_returnsCreatedTopic(self, mock_service):
        topic = TopicCreate(title='A valid topic title', content='A valid topic content that is at least 32 chars')
        author = make_user()

        result = topics_routers.create_topic(topic, author)

        self.assertEqual(mock_service.create_topic.return_value, result)
        mock_service.create_topic.assert_called_once_with(topic, author)

    def test_createTopic_raises403_whenAuthorIsBlocked(self, mock_service):
        mock_service.create_topic.return_value = errors.USER_IS_BLOCKED
        topic = TopicCreate(title='A valid topic title', content='A valid topic content that is at least 32 chars')

        with self.assertRaises(HTTPException) as ctx:
            topics_routers.create_topic(topic, make_user())

        self.assertEqual(403, ctx.exception.status_code)

    def test_updateTopic_passesTopicIdAndChanges(self, mock_service):
        changes = TopicUpdate(title='An updated topic title', content='Updated content that is also at least 32 chars')
        user = make_user()

        result = topics_routers.update_topic(7, changes, user)

        self.assertEqual(mock_service.update_topic.return_value, result)
        mock_service.update_topic.assert_called_once_with(7, changes, user)

    def test_updateTopic_raisesExpectedError_whenTopicCannotBeEdited(self, mock_service):
        changes = TopicUpdate(title='An updated topic title', content='Updated content that is also at least 32 chars')
        cases = ((errors.TOPIC_NOT_FOUND, 404), (errors.CANNOT_EDIT_TOPIC, 403))

        for service_error, status in cases:
            with self.subTest(service_error=service_error):
                mock_service.update_topic.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.update_topic(7, changes, make_user())

                self.assertEqual(status, ctx.exception.status_code)

    def test_deleteTopic_returnsNoBody_whenTopicIsDeleted(self, mock_service):
        mock_service.delete_topic.return_value = None
        user = make_user()

        self.assertIsNone(topics_routers.delete_topic(7, user))
        mock_service.delete_topic.assert_called_once_with(7, user)

    def test_deleteTopic_raisesExpectedError_whenTopicCannotBeDeleted(self, mock_service):
        cases = ((errors.TOPIC_NOT_FOUND, 404), (errors.CANNOT_DELETE_TOPIC, 403))

        for service_error, status in cases:
            with self.subTest(service_error=service_error):
                mock_service.delete_topic.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.delete_topic(7, make_user())

                self.assertEqual(status, ctx.exception.status_code)

    def test_setTopicLock_passesLockStatus(self, mock_service):
        user = make_user()

        result = topics_routers.set_topic_lock(7, TopicLock(is_locked=False), user)

        self.assertEqual(mock_service.set_topic_lock.return_value, result)
        mock_service.set_topic_lock.assert_called_once_with(7, False, user)

    def test_setTopicLock_raisesExpectedError_whenLockCannotBeChanged(self, mock_service):
        cases = ((errors.TOPIC_NOT_FOUND, 404), (errors.CANNOT_LOCK_TOPIC, 403))

        for service_error, status in cases:
            with self.subTest(service_error=service_error):
                mock_service.set_topic_lock.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.set_topic_lock(7, TopicLock(is_locked=True), make_user())

                self.assertEqual(status, ctx.exception.status_code)

    def test_setTopicPrivacy_passesPrivacyStatus(self, mock_service):
        user = make_user()

        result = topics_routers.set_topic_privacy(7, TopicPrivacy(is_private=True), user)

        self.assertEqual(mock_service.set_topic_privacy.return_value, result)
        mock_service.set_topic_privacy.assert_called_once_with(7, True, user)

    def test_setTopicPrivacy_raisesExpectedError_whenPrivacyCannotBeChanged(self, mock_service):
        cases = ((errors.TOPIC_NOT_FOUND, 404), (errors.CANNOT_CHANGE_PRIVACY, 403))

        for service_error, status in cases:
            with self.subTest(service_error=service_error):
                mock_service.set_topic_privacy.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.set_topic_privacy(7, TopicPrivacy(is_private=True), make_user())

                self.assertEqual(status, ctx.exception.status_code)

    def test_getAllTopics_passesFiltersAndPagination(self, mock_service):
        user = make_user()
        mock_service.get_all_topics.return_value = []

        result = topics_routers.get_all_topics(search='SPF', sort='replies', page=2, limit=5, user=user)

        self.assertEqual([], result)
        mock_service.get_all_topics.assert_called_once_with(search='SPF', sort='replies', page=2, limit=5, user=user)

    def test_getTopicMembers_returnsMembers(self, mock_service):
        user = make_user()
        members = [TopicMember(user_id=5, username='anna')]
        mock_service.get_topic_members.return_value = members

        self.assertEqual(members, topics_routers.get_topic_members(7, user))
        mock_service.get_topic_members.assert_called_once_with(7, user)

    def test_getTopicMembers_raisesExpectedError_whenMembersCannotBeViewed(self, mock_service):
        cases = (
            (errors.TOPIC_NOT_FOUND, 404),
            (errors.TOPIC_IS_PUBLIC, 400),
            (errors.LOGIN_REQUIRED, 401),
            (errors.CANNOT_VIEW_TOPIC, 403),
        )

        for service_error, status in cases:
            with self.subTest(service_error=service_error):
                mock_service.get_topic_members.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.get_topic_members(7, None)

                self.assertEqual(status, ctx.exception.status_code)

    def test_addTopicMember_returnsUpdatedMembers(self, mock_service):
        user = make_user()
        members = [TopicMember(user_id=5, username='anna')]
        mock_service.add_topic_member.return_value = members

        self.assertEqual(members, topics_routers.add_topic_member(7, AddMemberRequest(user_id=5), user))
        mock_service.add_topic_member.assert_called_once_with(7, user, 5)

    def test_addTopicMember_raisesExpectedError_whenMemberCannotBeAdded(self, mock_service):
        cases = (
            (errors.TOPIC_NOT_FOUND, 404, 'Topic with ID: (7) was not found!'),
            (errors.TOPIC_IS_PUBLIC, 400, 'Members can only be added to private topics'),
            (errors.CANNOT_MANAGE_MEMBERS, 403, 'Only the author or an admin can add members'),
            (errors.USER_NOT_FOUND, 404, 'User with ID: (5) was not found!'),
            (errors.AUTHOR_IS_ALREADY_A_MEMBER, 400, 'The author already has access to their topic'),
            (errors.ALREADY_A_MEMBER, 409, 'This user is already a member of the topic'),
        )

        for service_error, status, detail in cases:
            with self.subTest(service_error=service_error):
                mock_service.add_topic_member.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.add_topic_member(7, AddMemberRequest(user_id=5), make_user())

                self.assertEqual(status, ctx.exception.status_code)
                self.assertEqual(detail, ctx.exception.detail)

    def test_removeTopicMember_returnsNoBody_whenMemberIsRemoved(self, mock_service):
        mock_service.remove_topic_member.return_value = None
        user = make_user()

        self.assertIsNone(topics_routers.remove_topic_member(7, 5, user))
        mock_service.remove_topic_member.assert_called_once_with(7, user, 5)

    def test_removeTopicMember_raisesExpectedError_whenMemberCannotBeRemoved(self, mock_service):
        cases = (
            (errors.TOPIC_NOT_FOUND, 404),
            (errors.CANNOT_MANAGE_MEMBERS, 403),
            (errors.NOT_A_MEMBER, 404),
        )

        for service_error, status in cases:
            with self.subTest(service_error=service_error):
                mock_service.remove_topic_member.return_value = service_error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.remove_topic_member(7, 5, make_user())

                self.assertEqual(status, ctx.exception.status_code)


