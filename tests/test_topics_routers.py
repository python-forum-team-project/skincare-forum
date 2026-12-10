import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, call, patch

import jwt
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.api import topics_routers

from common import errors
from common.translations import get_translations
from data.models.topics import (AddMemberRequest, Topic, TopicCreate, TopicLock, TopicMember, TopicPrivacy,
                                TopicReply, TopicResponse, TopicUpdate)
from data.models.user import Role, User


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


class TopicDetailsHttp_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.include_router(topics_routers.topics_router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.topic = Topic(topic_id=42, author_id=9, title='A public topic', content='Fixture discussion',
                           is_private=False, is_locked=False)
        service = topics_routers.topics_service
        self.get_model = self.enterContext(patch.object(service, '_get_topic_model', return_value=self.topic))
        self.members = self.enterContext(patch.object(service, '_get_topic_member_ids', return_value=[]))
        row = (42, 'fixture_author', self.topic.title, self.topic.content, datetime(2026, 12, 10), False, False)
        self.read = self.enterContext(patch.object(service, 'read_query', side_effect=[[row], []]))
        self.get_topic = self.enterContext(patch.object(service, 'get_topic_by_id', wraps=service.get_topic_by_id))

    def test_guestReadsPublicTopic_usingOnlyPathId(self):
        response = self.client.get('/topics/42')

        self.assertEqual(200, response.status_code)
        self.assertEqual(42, response.json()['id'])
        self.assertEqual(self.topic.title, response.json()['title'])
        self.get_topic.assert_called_once_with(42, None)

    def test_queryIdCannotOverridePathId(self):
        response = self.client.get('/topics/42', params={'id': 99, 'topic_id': 99})

        self.assertEqual(200, response.status_code)
        self.assertEqual(42, response.json()['id'])
        self.get_topic.assert_called_once_with(42, None)
        self.get_model.assert_called_once_with(42)

    def test_nonexistentTopicReturns404_withoutReadingContent(self):
        self.get_model.return_value = None

        response = self.client.get('/topics/42')

        self.assertEqual(404, response.status_code)
        self.assertEqual({'detail': 'Topic with ID: (42) was not found!'}, response.json())
        self.read.assert_not_called()

    def test_privateTopicRejectsGuestAndNonmember_withoutReadingContent(self):
        self.topic.is_private = True

        guest = self.client.get('/topics/42')
        with patch('common.auth.resolve_user', return_value=make_user()):
            nonmember = self.client.get('/topics/42', headers={'Authorization': 'Bearer fixture-token'})

        self.assertEqual(401, guest.status_code)
        self.assertEqual({'detail': 'Log in to view this topic'}, guest.json())
        self.assertEqual(403, nonmember.status_code)
        self.assertEqual({'detail': 'This topic is private'}, nonmember.json())
        self.read.assert_not_called()

    def test_privateTopicIsReadableByCurrentMember(self):
        self.topic.is_private = True
        self.members.return_value = [4]
        row = (42, 'fixture_author', self.topic.title, self.topic.content, datetime(2026, 12, 10), False, True)
        self.read.side_effect = [[row], []]
        with patch('common.auth.resolve_user', return_value=make_user()):
            response = self.client.get('/topics/42', headers={'Authorization': 'Bearer fixture-token'})

        self.assertEqual(200, response.status_code)
        self.assertTrue(response.json()['is_private'])
        self.get_topic.assert_called_once_with(42, make_user())


class TopicSummaryAccess_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.include_router(topics_routers.topics_router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.url = '/topics/7/summary'
        secret = 'test-topic-summary-signing-key-only'
        self.enterContext(patch('services.auth_service.SECRET_KEY', secret))
        token = jwt.encode({'sub': '4', 'jti': 'test-session',
                            'exp': datetime.now(timezone.utc) + timedelta(minutes=5)}, secret, algorithm='HS256')
        self.headers = {'Authorization': f'Bearer {token}'}
        self.mock_user = self.enterContext(patch('common.auth.get_user_by_id', return_value=make_user()))
        self.mock_session = self.enterContext(patch('common.auth.is_session_valid', return_value=True))
        self.enterContext(patch('common.auth.update_last_seen'))
        self.enterContext(patch('services.ai_service.GROQ_API_KEY', 'test-api-key'))
        self.mock_groq = self.enterContext(patch('services.ai_service.Groq'))

        created_at = datetime(2026, 1, 12)
        replies = [TopicReply(reply_id=i, topic_id=7, author_id=4, author='test_user', created_at=created_at,
                              content=f'Fictional reply {i}') for i in (1, 2)]
        self.topic = TopicResponse(id=7, author='test_user', title='Choosing a cleanser', content='Test discussion.',
                                   created_at=created_at, is_locked=False, is_private=False, replies=replies)
        self.mock_topic = self.enterContext(patch('services.ai_service.get_topic_by_id', return_value=self.topic))
        self.complete = self.mock_groq.return_value.__enter__.return_value.chat.completions.create
        self.complete.return_value = Mock(choices=[Mock(finish_reason='stop',
                                                        message=Mock(content='Test summary.'))])

    def test_returnsJsonSummary_forAllAuthenticatedRoles(self):
        for role in (Role.USER, Role.MODERATOR, Role.ADMIN, Role.OWNER):
            with self.subTest(role=role):
                user = make_user().model_copy(update={'role_name': role})
                self.mock_user.return_value = user

                response = self.client.post(self.url, headers=self.headers)

                self.assertEqual(200, response.status_code)
                self.assertEqual({'summary': 'Test summary.'}, response.json())
                self.assertEqual([call(7, user), call(7, user)], self.mock_topic.call_args_list)
                self.complete.assert_called_once()
                self.mock_topic.reset_mock()
                self.complete.reset_mock()

    def test_rejectsSummary_whenTopicChangesDuringGeneration(self):
        user = make_user()
        cases = (
            (errors.TOPIC_NOT_FOUND, 404, 'Topic with ID: (7) was not found!'),
            (self.topic.model_copy(update={'is_private': True}), 403, errors.AI_PRIVATE_TOPIC),
        )

        for topic, status, detail in cases:
            with self.subTest(status=status):
                self.mock_topic.side_effect = [self.topic, topic]

                response = self.client.post(self.url, headers=self.headers)

                self.assertEqual(status, response.status_code)
                self.assertEqual({'detail': detail}, response.json())
                self.assertEqual([call(7, user), call(7, user)], self.mock_topic.call_args_list)
                self.complete.assert_called_once()
                self.mock_topic.reset_mock()
                self.complete.reset_mock()

    def test_restSummaryUsesEnglish_evenWithGermanCookie(self):
        self.client.cookies.set('language', 'de')

        response = self.client.post(self.url, headers=self.headers)

        self.assertEqual(200, response.status_code)
        self.assertEqual({'summary': 'Test summary.'}, response.json())
        self.complete.assert_called_once()
        locale = get_translations('en')['ai']
        prompt = locale['summary_prompt'].format(language_name=locale['language_name'])
        self.assertEqual({'role': 'system', 'content': prompt}, self.complete.call_args.kwargs['messages'][0])

    def test_rejectsMissingAndInvalidBearerTokens(self):
        for headers in ({}, {'Authorization': 'Bearer invalid-token'}):
            with self.subTest(headers=headers):
                response = self.client.post(self.url, headers=headers)

                self.assertEqual(401, response.status_code)
                self.assertEqual({'detail': 'Not authenticated'}, response.json())

        self.mock_user.assert_not_called()
        self.mock_topic.assert_not_called()
        self.mock_groq.assert_not_called()

    def test_rejectsBlockedUser_withValidBearerToken(self):
        self.mock_user.return_value = make_user().model_copy(update={'is_blocked': True})

        response = self.client.post(self.url, headers=self.headers)

        self.assertEqual(401, response.status_code)
        self.assertEqual({'detail': 'Not authenticated'}, response.json())
        self.mock_user.assert_called_once_with(4)
        self.mock_session.assert_not_called()
        self.mock_topic.assert_not_called()
        self.mock_groq.assert_not_called()

    def test_doesNotDisclosePrivateTopic_toUserWithoutAccess(self):
        topic = Topic(topic_id=7, author_id=8, title='A private topic', content='Fictional discussion.',
                      is_private=True, is_locked=False)
        self.mock_topic.side_effect = topics_routers.topics_service.get_topic_by_id

        with (patch('services.topics_service._get_topic_model', return_value=topic),
              patch('services.topics_service._get_topic_member_ids', return_value=[]),
              patch('services.topics_service.read_query') as mock_read):
            response = self.client.post(self.url, headers=self.headers)

        self.assertEqual(404, response.status_code)
        self.assertEqual({'detail': 'Topic with ID: (7) was not found!'}, response.json())
        mock_read.assert_not_called()
        self.mock_groq.assert_not_called()

    def test_rejectsUnavailableOrIneligibleDiscussion_beforeCallingGroq(self):
        long_reply = self.topic.replies[0].model_copy(update={'content': 'x' * 4096})
        cases = (
            (self.topic.model_copy(update={'is_private': True}), 403, errors.AI_PRIVATE_TOPIC),
            (errors.TOPIC_NOT_FOUND, 404, 'Topic with ID: (7) was not found!'),
            (self.topic.model_copy(update={'replies': self.topic.replies[:1]}), 400, errors.AI_NOT_ENOUGH_REPLIES),
            (self.topic.model_copy(update={'content': 'x' * 8192, 'replies': [long_reply, self.topic.replies[1]]}),
             400, errors.AI_DISCUSSION_TOO_LONG),
        )

        for topic, status, detail in cases:
            with self.subTest(detail=detail):
                self.mock_topic.return_value = topic

                response = self.client.post(self.url, headers=self.headers)

                self.assertEqual(status, response.status_code)
                self.assertEqual({'detail': detail}, response.json())

        self.mock_groq.assert_not_called()


@patch('routers.api.topics_routers.summarize_topic')
class TopicSummaryErrors_Should(unittest.TestCase):

    def test_mapsServiceErrors_toHttpErrors(self, mock_summary):
        user = make_user()
        cases = (
            (errors.AI_ACCESS_DENIED, 403, errors.AI_ACCESS_DENIED),
            (errors.AI_EMPTY_DISCUSSION, 400, errors.AI_EMPTY_DISCUSSION),
            (errors.AI_RATE_LIMIT_REACHED, 429, errors.AI_RATE_LIMIT_REACHED),
            (errors.AI_UNAVAILABLE, 503, errors.AI_UNAVAILABLE),
            (errors.AI_SUMMARY_FAILED, 502, errors.AI_SUMMARY_FAILED),
            (None, 502, errors.AI_SUMMARY_FAILED),
        )

        for error, status, detail in cases:
            with self.subTest(error=error):
                mock_summary.return_value = None, error

                with self.assertRaises(HTTPException) as ctx:
                    topics_routers.summarize_topic_endpoint(7, user)

                self.assertEqual(status, ctx.exception.status_code)
                self.assertEqual(detail, ctx.exception.detail)
                mock_summary.assert_called_once_with(7, user)
                mock_summary.reset_mock()


