import re
import unittest
from html import escape
from unittest.mock import Mock, call, patch

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.web import web_topic_routers
from data.models.user import Role, User
from common import errors
from common.translations import get_translations
from data.models.topics import TopicReply, TopicResponse
from data.models.reply import Reply
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware


def make_user(user_id=4, role='user', is_blocked=False):
    return User(user_id=user_id, username='test_user', role_name=role, is_blocked=is_blocked)


def make_request():
    request = Mock()
    request.session = {'csrf_token': 'test-csrf'}
    request.cookies = {}
    return request


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.get_all_topics', return_value=[])
@patch('routers.web.web_topic_routers.get_web_current_user', return_value=None)
class WebTopicsPage_Should(unittest.TestCase):

    def test_rendersTopicsTemplate_withDefaults(self, mock_user, mock_topics, mock_template):
        request = make_request()

        result = web_topic_routers.topics_page(request)

        self.assertEqual(mock_template.return_value, result)
        mock_topics.assert_called_once_with(search=None, sort='newest', page=1, limit=10, user=None)
        mock_template.assert_called_once_with(request=request, name='topics.html',
                                              context={'current_user': None, 'topics': [], 'search': '',
                                                       'sort': 'newest', 'page': 1, 'has_next_page': False,
                                                       'message': None})

    def test_passesLoggedInUser_toService(self, mock_user, mock_topics, mock_template):
        user = make_user()
        mock_user.return_value = user

        web_topic_routers.topics_page(make_request())

        self.assertEqual(user, mock_topics.call_args.kwargs['user'])

    def test_stripsSearchText(self, mock_user, mock_topics, mock_template):
        web_topic_routers.topics_page(make_request(), search='  retinol  ')

        self.assertEqual('retinol', mock_topics.call_args.kwargs['search'])
        self.assertEqual('retinol', mock_template.call_args.kwargs['context']['search'])

    def test_treatsBlankSearch_asNoSearch(self, mock_user, mock_topics, mock_template):
        web_topic_routers.topics_page(make_request(), search='   ')

        self.assertIsNone(mock_topics.call_args.kwargs['search'])

    def test_keepsValidSort(self, mock_user, mock_topics, mock_template):
        web_topic_routers.topics_page(make_request(), sort='replies')

        self.assertEqual('replies', mock_topics.call_args.kwargs['sort'])

    def test_fallsBackToNewest_whenSortIsInvalid(self, mock_user, mock_topics, mock_template):
        web_topic_routers.topics_page(make_request(), sort='hacker')

        self.assertEqual('newest', mock_topics.call_args.kwargs['sort'])

    def test_usesPageOne_whenPageIsBelowOne(self, mock_user, mock_topics, mock_template):
        web_topic_routers.topics_page(make_request(), page=0)

        self.assertEqual(1, mock_topics.call_args.kwargs['page'])

    def test_setsHasNextPage_whenPageIsFull(self, mock_user, mock_topics, mock_template):
        mock_topics.return_value = [Mock()] * web_topic_routers.TOPICS_PER_PAGE

        web_topic_routers.topics_page(make_request())

        self.assertTrue(mock_template.call_args.kwargs['context']['has_next_page'])

    def test_noNextPage_whenPageIsNotFull(self, mock_user, mock_topics, mock_template):
        mock_topics.return_value = [Mock()] * (web_topic_routers.TOPICS_PER_PAGE - 1)

        web_topic_routers.topics_page(make_request())

        self.assertFalse(mock_template.call_args.kwargs['context']['has_next_page'])


@patch('routers.web.web_topic_routers.votes_service.get_user_votes_in_topic', new=Mock(return_value={}))
@patch('routers.web.web_topic_routers.get_reply_permissions', new=Mock(return_value={}))
@patch('routers.web.web_topic_routers.replies_service.get_best_reply', new=Mock(return_value=None))
@patch('routers.web.web_topic_routers.get_topic_members', new=Mock(return_value=[]))
@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.get_topic_permissions')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user', return_value=None)
class WebTopicPage_Should(unittest.TestCase):

    def test_rendersTopicTemplate_withTopicAndPermissions(self, mock_user, mock_get, mock_perms, mock_template):
        request = make_request()
        topic = TopicResponse(id=5, author='zarko123', title='A valid topic title', content='c' * 32,
                              created_at=datetime(2026, 11, 16, 17, 58), is_locked=False, is_private=False)
        mock_get.return_value = topic
        mock_perms.return_value = {'can_edit_topic': True, 'can_reply': False}

        result = web_topic_routers.topic_page(request, 5)

        self.assertEqual(mock_template.return_value, result)
        mock_get.assert_called_once_with(5, None)
        mock_perms.assert_called_once_with(5, None)
        mock_template.assert_called_once_with(request=request, name='topic.html',
                                              context={'current_user': None, 'topic': topic, 'members': [],
                                                       'best_reply_id': None, 'reply_permissions': {},
                                                       'my_votes': {}, 'ai_summary': None, 'message': None, 'error': None,
                                                       'can_edit_topic': True, 'can_reply': False})

    def test_passesLoggedInUser_toServices(self, mock_user, mock_get, mock_perms, mock_template):
        user = make_user()
        mock_user.return_value = user
        mock_get.return_value = make_topic_response(topic_id=5)
        mock_perms.return_value = {}

        web_topic_routers.topic_page(make_request(), 5)

        mock_get.assert_called_once_with(5, user)
        mock_perms.assert_called_once_with(5, user)

    def test_rendersErrorPage_forEachServiceError(self, mock_user, mock_get, mock_perms, mock_template):
        for error, (status_code, message) in web_topic_routers.ERROR_PAGES.items():
            with self.subTest(error=error):
                mock_template.reset_mock()
                mock_get.return_value = error

                web_topic_routers.topic_page(make_request(), 5)

                kwargs = mock_template.call_args.kwargs
                self.assertEqual('error.html', kwargs['name'])
                self.assertEqual(status_code, kwargs['status_code'])
                self.assertEqual(message, kwargs['context']['message'])

        mock_perms.assert_not_called()

    def test_errorPages_haveExpectedStatusCodes(self, mock_user, mock_get, mock_perms, mock_template):
        self.assertEqual(404, web_topic_routers.ERROR_PAGES[errors.TOPIC_NOT_FOUND][0])
        self.assertEqual(401, web_topic_routers.ERROR_PAGES[errors.LOGIN_REQUIRED][0])
        self.assertEqual(403, web_topic_routers.ERROR_PAGES[errors.CANNOT_VIEW_TOPIC][0])

    def test_showsFlashMessage_onlyOnce(self, mock_user, mock_get, mock_perms, mock_template):
        request = make_request()
        request.session['message'] = 'Your topic was created.'
        mock_perms.return_value = {}

        web_topic_routers.topic_page(request, 5)

        self.assertEqual('Your topic was created.', mock_template.call_args.kwargs['context']['message'])
        self.assertNotIn('message', request.session)


def make_topic_response(topic_id=42):
    return TopicResponse(id=topic_id, author='test_user', title='A valid topic title', content='c' * 32,
                         created_at=datetime(2026, 12, 7, 17, 0), is_locked=False, is_private=False)


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebCreateTopicPage_Should(unittest.TestCase):

    def test_redirectsGuest_toLogin(self, mock_user, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.create_topic_page(make_request())

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_template.assert_not_called()

    def test_rendersEmptyForm_forLoggedInUser(self, mock_user, mock_template):
        user = make_user()
        mock_user.return_value = user
        request = make_request()

        result = web_topic_routers.create_topic_page(request)

        self.assertEqual(mock_template.return_value, result)
        mock_template.assert_called_once_with(request=request, name='create_topic.html',
                                              context={'current_user': user, 'title': '', 'content': '',
                                                       'is_private': False, 'error': None})


VALID_TITLE = 'A valid topic title'
VALID_CONTENT = 'A valid topic content that is at least 32 chars'


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.create_topic')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebCreateTopicSubmit_Should(unittest.TestCase):

    def test_rejectsInvalidCsrfToken(self, mock_user, mock_create, mock_template):
        with self.assertRaises(HTTPException) as context:
            web_topic_routers.create_topic_submit(make_request(), VALID_TITLE, VALID_CONTENT, False, 'wrong-token')

        self.assertEqual(403, context.exception.status_code)
        mock_create.assert_not_called()

    def test_redirectsGuest_toLogin(self, mock_user, mock_create, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.create_topic_submit(make_request(), VALID_TITLE, VALID_CONTENT, False, 'test-csrf')

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_create.assert_not_called()

    def test_reshowsForm_withFriendlyError_whenTitleIsTooShort(self, mock_user, mock_create, mock_template):
        user = make_user()
        mock_user.return_value = user
        request = make_request()

        web_topic_routers.create_topic_submit(request, 'Too short', VALID_CONTENT, True, 'test-csrf')

        mock_create.assert_not_called()
        mock_template.assert_called_once_with(request=request, name='create_topic.html',
                                              context={'current_user': user, 'title': 'Too short',
                                                       'content': VALID_CONTENT, 'is_private': True,
                                                       'error': web_topic_routers.FIELD_RULES['title']},
                                              status_code=422)

    def test_listsEveryInvalidField(self, mock_user, mock_create, mock_template):
        mock_user.return_value = make_user()

        web_topic_routers.create_topic_submit(make_request(), '', '', False, 'test-csrf')

        error = mock_template.call_args.kwargs['context']['error']
        self.assertIn(web_topic_routers.FIELD_RULES['title'], error)
        self.assertIn(web_topic_routers.FIELD_RULES['content'], error)

    def test_rejectsTitleOfOnlySpaces(self, mock_user, mock_create, mock_template):
        mock_user.return_value = make_user()

        web_topic_routers.create_topic_submit(make_request(), ' ' * 20, VALID_CONTENT, False, 'test-csrf')

        mock_create.assert_not_called()
        self.assertEqual(422, mock_template.call_args.kwargs['status_code'])

    def test_reshowsForm_whenServiceRefuses(self, mock_user, mock_create, mock_template):
        mock_user.return_value = make_user()
        mock_create.return_value = errors.USER_IS_BLOCKED

        web_topic_routers.create_topic_submit(make_request(), VALID_TITLE, VALID_CONTENT, False, 'test-csrf')

        kwargs = mock_template.call_args.kwargs
        self.assertEqual(errors.USER_IS_BLOCKED, kwargs['context']['error'])
        self.assertEqual(403, kwargs['status_code'])

    def test_createsTopic_andRedirectsToIt(self, mock_user, mock_create, mock_template):
        user = make_user()
        mock_user.return_value = user
        mock_create.return_value = make_topic_response(topic_id=42)
        request = make_request()

        response = web_topic_routers.create_topic_submit(request, VALID_TITLE, VALID_CONTENT, True, 'test-csrf')

        created = mock_create.call_args.args[0]
        self.assertEqual((VALID_TITLE, VALID_CONTENT, True), (created.title, created.content, created.is_private))
        self.assertEqual(user, mock_create.call_args.args[1])
        self.assertEqual(303, response.status_code)
        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual('Your topic was created.', request.session['message'])
        mock_template.assert_not_called()


class DescribeValidationError_Should(unittest.TestCase):

    def test_usesGenericMessage_forUnknownField(self):
        error = Mock()
        error.errors.return_value = [{'loc': ('something_else',)}]

        self.assertEqual('Please check the form and try again.', web_topic_routers.describe_validation_error(error))

    def test_showsEachFieldMessage_onlyOnce(self):
        error = Mock()
        error.errors.return_value = [{'loc': ('title',)}, {'loc': ('title',)}]

        self.assertEqual(web_topic_routers.FIELD_RULES['title'], web_topic_routers.describe_validation_error(error))


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.get_topic_permissions')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebEditTopicPage_Should(unittest.TestCase):

    def test_redirectsGuest_toLogin(self, mock_user, mock_get, mock_perms, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.edit_topic_page(make_request(), 42)

        self.assertEqual(303, response.status_code)
        self.assertEqual('/login', response.headers['location'])
        mock_get.assert_not_called()

    def test_showsErrorPage_whenTopicCannotBeViewed(self, mock_user, mock_get, mock_perms, mock_template):
        mock_user.return_value = make_user()
        mock_get.return_value = errors.TOPIC_NOT_FOUND

        web_topic_routers.edit_topic_page(make_request(), 42)

        kwargs = mock_template.call_args.kwargs
        self.assertEqual('error.html', kwargs['name'])
        self.assertEqual(404, kwargs['status_code'])
        mock_perms.assert_not_called()

    def test_showsForbiddenPage_whenUserCannotEdit(self, mock_user, mock_get, mock_perms, mock_template):
        mock_user.return_value = make_user(user_id=7)
        mock_get.return_value = make_topic_response()
        mock_perms.return_value = {'can_edit_topic': False}

        web_topic_routers.edit_topic_page(make_request(), 42)

        kwargs = mock_template.call_args.kwargs
        self.assertEqual('error.html', kwargs['name'])
        self.assertEqual(403, kwargs['status_code'])

    def test_rendersFormPrefilled_withCurrentTitleAndContent(self, mock_user, mock_get, mock_perms, mock_template):
        user = make_user()
        mock_user.return_value = user
        topic = make_topic_response(topic_id=42)
        mock_get.return_value = topic
        mock_perms.return_value = {'can_edit_topic': True}
        request = make_request()

        web_topic_routers.edit_topic_page(request, 42)

        mock_get.assert_called_once_with(42, user)
        mock_template.assert_called_once_with(request=request, name='edit_topic.html',
                                              context={'current_user': user, 'topic_id': 42,
                                                       'title': topic.title, 'content': topic.content,
                                                       'error': None})


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.update_topic')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebEditTopicSubmit_Should(unittest.TestCase):

    def test_rejectsInvalidCsrfToken(self, mock_user, mock_update, mock_template):
        with self.assertRaises(HTTPException):
            web_topic_routers.edit_topic_submit(make_request(), 42, VALID_TITLE, VALID_CONTENT, 'wrong-token')

        mock_update.assert_not_called()

    def test_redirectsGuest_toLogin(self, mock_user, mock_update, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.edit_topic_submit(make_request(), 42, VALID_TITLE, VALID_CONTENT, 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_update.assert_not_called()

    def test_reshowsForm_withTypedValues_whenInvalid(self, mock_user, mock_update, mock_template):
        user = make_user()
        mock_user.return_value = user
        request = make_request()

        web_topic_routers.edit_topic_submit(request, 42, VALID_TITLE, 'too short', 'test-csrf')

        mock_update.assert_not_called()
        mock_template.assert_called_once_with(request=request, name='edit_topic.html',
                                              context={'current_user': user, 'topic_id': 42,
                                                       'title': VALID_TITLE, 'content': 'too short',
                                                       'error': web_topic_routers.FIELD_RULES['content']},
                                              status_code=422)

    def test_showsErrorPage_whenServiceRefuses(self, mock_user, mock_update, mock_template):
        mock_user.return_value = make_user(user_id=7)

        for error, (status_code, _) in [(errors.CANNOT_EDIT_TOPIC, web_topic_routers.ERROR_PAGES[errors.CANNOT_EDIT_TOPIC]),
                                        (errors.TOPIC_NOT_FOUND, web_topic_routers.ERROR_PAGES[errors.TOPIC_NOT_FOUND])]:
            with self.subTest(error=error):
                mock_update.return_value = error

                web_topic_routers.edit_topic_submit(make_request(), 42, VALID_TITLE, VALID_CONTENT, 'test-csrf')

                kwargs = mock_template.call_args.kwargs
                self.assertEqual('error.html', kwargs['name'])
                self.assertEqual(status_code, kwargs['status_code'])

    def test_savesChanges_andRedirectsToTopic(self, mock_user, mock_update, mock_template):
        user = make_user()
        mock_user.return_value = user
        mock_update.return_value = make_topic_response(topic_id=42)
        request = make_request()

        response = web_topic_routers.edit_topic_submit(request, 42, VALID_TITLE, VALID_CONTENT, 'test-csrf')

        topic_id, changes, passed_user = mock_update.call_args.args
        self.assertEqual((42, VALID_TITLE, VALID_CONTENT, user), (topic_id, changes.title, changes.content, passed_user))
        self.assertEqual(303, response.status_code)
        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual('Your changes were saved.', request.session['message'])



class WebTopicActions_Should(unittest.TestCase):
    """Delete, lock and privacy all follow the same steps, so they share these tests."""

    ACTIONS = [
        # (router function, service it calls, extra form value, success message, where it redirects)
        ('delete_topic_submit', 'delete_topic', None, 'The topic was deleted.', '/forum/topics'),
        ('lock_topic_submit', 'set_topic_lock', True, 'The topic is now locked.', '/forum/topics/42'),
        ('lock_topic_submit', 'set_topic_lock', False, 'The topic is now unlocked.', '/forum/topics/42'),
        ('privacy_topic_submit', 'set_topic_privacy', True, 'The topic is now private.', '/forum/topics/42'),
        ('privacy_topic_submit', 'set_topic_privacy', False, 'The topic is now public.', '/forum/topics/42'),
    ]

    def call(self, route_name, request, value, csrf_token='test-csrf'):
        route = getattr(web_topic_routers, route_name)
        if value is None:
            return route(request, 42, csrf_token)
        return route(request, 42, value, csrf_token)

    def test_rejectInvalidCsrfToken(self):
        for route_name, service_name, value, _, _ in self.ACTIONS:
            with self.subTest(route=route_name, value=value), \
                 patch(f'routers.web.web_topic_routers.{service_name}') as mock_service:
                with self.assertRaises(HTTPException):
                    self.call(route_name, make_request(), value, csrf_token='wrong-token')
                mock_service.assert_not_called()

    def test_redirectGuest_toLogin(self):
        for route_name, service_name, value, _, _ in self.ACTIONS:
            with self.subTest(route=route_name, value=value), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=None), \
                 patch(f'routers.web.web_topic_routers.{service_name}') as mock_service:
                response = self.call(route_name, make_request(), value)

                self.assertEqual('/login', response.headers['location'])
                mock_service.assert_not_called()

    def test_showErrorPage_whenServiceRefuses(self):
        refusals = {'delete_topic': errors.CANNOT_DELETE_TOPIC,
                    'set_topic_lock': errors.CANNOT_LOCK_TOPIC,
                    'set_topic_privacy': errors.CANNOT_CHANGE_PRIVACY}

        for route_name, service_name, value, _, _ in self.ACTIONS:
            with self.subTest(route=route_name, value=value), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=make_user()), \
                 patch(f'routers.web.web_topic_routers.{service_name}', return_value=refusals[service_name]), \
                 patch('routers.web.web_topic_routers.templates.TemplateResponse') as mock_template:
                request = make_request()

                self.call(route_name, request, value)

                kwargs = mock_template.call_args.kwargs
                self.assertEqual('error.html', kwargs['name'])
                self.assertEqual(403, kwargs['status_code'])
                self.assertNotIn('message', request.session)

    def test_showNotFoundPage_whenTopicDoesNotExist(self):
        for route_name, service_name, value, _, _ in self.ACTIONS:
            with self.subTest(route=route_name, value=value), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=make_user()), \
                 patch(f'routers.web.web_topic_routers.{service_name}', return_value=errors.TOPIC_NOT_FOUND), \
                 patch('routers.web.web_topic_routers.templates.TemplateResponse') as mock_template:
                self.call(route_name, make_request(), value)

                self.assertEqual(404, mock_template.call_args.kwargs['status_code'])

    def test_callService_flashMessage_andRedirect_onSuccess(self):
        for route_name, service_name, value, message, location in self.ACTIONS:
            user = make_user()
            with self.subTest(route=route_name, value=value), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=user), \
                 patch(f'routers.web.web_topic_routers.{service_name}',
                       return_value=None if value is None else make_topic_response()) as mock_service:
                request = make_request()

                response = self.call(route_name, request, value)

                expected_args = (42, user) if value is None else (42, value, user)
                mock_service.assert_called_once_with(*expected_args)
                self.assertEqual(303, response.status_code)
                self.assertEqual(location, response.headers['location'])
                self.assertEqual(message, request.session['message'])


class WebTopicSummary_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.mount('/static', StaticFiles(directory='static'), name='static')
        app.include_router(web_topic_routers.web_topic_router)
        self.client = TestClient(SessionMiddleware(app, secret_key='test-topic-summary-session-key'),
                                 follow_redirects=False)
        self.addCleanup(self.client.close)
        self.client.cookies.set('access_token', 'test-access-token')
        self.topic_url = '/forum/topics/42'
        self.summary_url = f'{self.topic_url}/summary'
        self.user = make_user()
        self.topic = make_topic_response()
        self.topic.replies = [
            TopicReply(reply_id=i, topic_id=42, author_id=self.user.user_id, author=self.user.username,
                       content=f'Fictional reply {i}', created_at=self.topic.created_at) for i in (1, 2)
        ]
        self.enterContext(patch('common.auth.get_session_from_token', return_value=(4, 'test-session')))
        self.mock_user = self.enterContext(patch('common.auth.get_user_by_id', return_value=self.user))
        self.enterContext(patch('common.auth.is_session_valid', return_value=True))
        self.enterContext(patch('common.auth.update_last_seen'))
        self.mock_display_topic = self.enterContext(patch('routers.web.web_topic_routers.get_topic_by_id',
                                                          return_value=self.topic))
        self.enterContext(patch('routers.web.web_topic_routers.get_topic_members', return_value=[]))
        self.enterContext(patch('routers.web.web_topic_routers.replies_service.get_best_reply', return_value=None))
        self.enterContext(patch('routers.web.web_topic_routers.votes_service.get_user_votes_in_topic', return_value={}))
        self.mock_permissions = self.enterContext(patch('routers.web.web_topic_routers.get_topic_permissions',
                                                        return_value={}))
        self.mock_prepared_topic = self.enterContext(patch('services.ai_service.get_topic_by_id',
                                                           return_value=self.topic))
        self.enterContext(patch('services.ai_service.GROQ_API_KEY', 'test-api-key'))
        self.mock_groq = self.enterContext(patch('services.ai_service.Groq'))
        self.complete = self.mock_groq.return_value.__enter__.return_value.chat.completions.create
        self.summary = 'Test summary with <em>text</em> & <script>alert(1)</script>.'
        self.complete.return_value = Mock(choices=[Mock(finish_reason='stop', message=Mock(content=self.summary))])

    def test_rendersSummaryFormAndEscapedResult_forAllAuthenticatedRoles(self):
        self.mock_permissions.return_value = {'can_edit_topic': True, 'can_delete_topic': True, 'can_lock_topic': True,
                                              'can_change_privacy': True, 'can_reply': True}
        for role in (Role.USER, Role.MODERATOR, Role.ADMIN, Role.OWNER):
            with self.subTest(role=role):
                self.mock_user.return_value = make_user(role=role)
                page = self.client.get(self.topic_url)
                self.assertEqual(200, page.status_code)
                csrf = page.context['csrf_token']
                form = re.search(rf'<form action="{self.summary_url}" method="post"[^>]*>(.*?)</form>',
                                 page.text, re.DOTALL)
                self.assertIsNotNone(form)
                self.assertIn(f'<input type="hidden" name="csrf_token" value="{csrf}">', form[1])
                self.assertIn('type="submit">Summarize Discussion</button>', form[1])

                response = self.client.post(self.summary_url, data={'csrf_token': csrf})

                self.assertEqual(200, response.status_code)
                self.assertEqual('topic.html', response.template.name)
                self.assertEqual(self.summary, response.context['ai_summary'])
                self.assertEqual(self.mock_user.return_value, response.context['current_user'])
                self.assertEqual(self.topic, response.context['topic'])
                self.assertIn('AI-generated summary of community opinions. Not medical advice.', response.text)
                self.assertIn('Test summary with &lt;em&gt;text&lt;/em&gt; &amp; '
                              '&lt;script&gt;alert(1)&lt;/script&gt;.', response.text)
                self.assertNotIn('<script>alert(1)</script>', response.text)
                self.assertNotIn('<em>text</em>', response.text)
                self.assertLess(response.text.index(self.topic.content), response.text.index('AI Discussion Summary'))
                self.assertLess(response.text.index('AI Discussion Summary'), response.text.index('Fictional reply 1'))
                self.assertIn('Fictional reply 2', response.text)
                for action in ('edit', 'delete', 'lock', 'privacy', 'replies/create', 'replies/1/edit', 'replies/1/delete'):
                    self.assertIn(f'="{self.topic_url}/{action}"', response.text)
                self.complete.assert_called_once()
                self.complete.reset_mock()

    def test_summaryUsesSelectedLanguage_andKeepsMixedLanguageReplies(self):
        self.topic.content = 'I use sunscreen.'
        self.topic.replies[0].content = 'Аз ползвам крем.'
        self.topic.replies[1].content = 'Ich bevorzuge ein Gel.'
        discussion = (f'Topic: {self.topic.title}\n\nContent: I use sunscreen.\n\n'
                      'Reply 1: Аз ползвам крем.\n\nReply 2: Ich bevorzuge ein Gel.')
        for selected, language in (('en', 'en'), ('bg', 'bg'), ('de', 'de'), ('fr', 'en')):
            with self.subTest(selected=selected):
                self.client.cookies.set('language', selected)
                csrf = self.client.get(self.topic_url).context['csrf_token']

                response = self.client.post(self.summary_url, data={'csrf_token': csrf})

                self.assertEqual(200, response.status_code)
                self.assertEqual(language, response.context['language'])
                self.assertEqual(self.summary, response.context['ai_summary'])
                self.assertIn(f'name="return_to" value="{self.topic_url}"', response.text)
                self.assertIn('Аз ползвам крем.', response.text)
                self.assertIn('Ich bevorzuge ein Gel.', response.text)
                self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', response.text)
                self.assertNotIn('<script>alert(1)</script>', response.text)
                locale = get_translations(language)['ai']
                self.assertIn(locale['title'], response.text)
                self.complete.assert_called_once()
                self.assertEqual([{'role': 'system', 'content': locale['summary_prompt'].format(
                    language_name=locale['language_name'])}, {'role': 'user', 'content': discussion}],
                    self.complete.call_args.kwargs['messages'])
                self.mock_groq.reset_mock()

    def test_hidesSummaryForm_forGuestBlockedUserPrivateTopicOrTooFewReplies(self):
        cases = (
            (None, self.topic),
            (make_user(is_blocked=True), self.topic),
            (self.user, self.topic.model_copy(update={'is_private': True})),
            (self.user, self.topic.model_copy(update={'replies': []})),
            (self.user, self.topic.model_copy(update={'replies': self.topic.replies[:1]})),
        )

        for user, topic in cases:
            with self.subTest(user=user, private=topic.is_private, replies=len(topic.replies)):
                self.mock_display_topic.return_value = topic
                with patch('routers.web.web_topic_routers.get_web_current_user', return_value=user):
                    response = self.client.get(self.topic_url)

                self.assertEqual(200, response.status_code)
                self.assertNotIn('Summarize Discussion', response.text)
                self.assertNotIn(self.summary_url, response.text)

        self.mock_groq.assert_not_called()

    def test_doesNotGenerateSummary_whenViewingTopic(self):
        with patch('routers.web.web_topic_routers.summarize_topic') as mock_summary:
            response = self.client.get(self.topic_url)

        self.assertEqual(200, response.status_code)
        self.assertIsNone(response.context['ai_summary'])
        self.assertIn('AI Discussion Summary', response.text)
        self.assertNotIn('class="topic-summary-text"', response.text)
        mock_summary.assert_not_called()
        self.mock_groq.assert_not_called()

    def test_redirectsGuestAndBlockedUser_withValidCsrfToken(self):
        csrf = self.client.get(self.topic_url).context['csrf_token']
        self.mock_user.return_value = make_user(is_blocked=True)
        with patch('routers.web.web_topic_routers.summarize_topic') as mock_summary:
            blocked = self.client.post(self.summary_url, data={'csrf_token': csrf})
            self.client.cookies.delete('access_token')
            guest = self.client.post(self.summary_url, data={'csrf_token': csrf})

        for response in (blocked, guest):
            self.assertEqual(303, response.status_code)
            self.assertEqual('/login', response.headers['location'])

        mock_summary.assert_not_called()
        self.mock_groq.assert_not_called()

    def test_rejectsMissingAndInvalidCsrfToken_withoutGeneratingSummary(self):
        self.client.get(self.topic_url)
        with patch('routers.web.web_topic_routers.summarize_topic') as mock_summary:
            missing = self.client.post(self.summary_url)
            invalid = self.client.post(self.summary_url, data={'csrf_token': 'invalid-token'})

        self.assertEqual(422, missing.status_code)
        self.assertEqual(403, invalid.status_code)
        self.assertEqual({'detail': 'Invalid CSRF token'}, invalid.json())
        mock_summary.assert_not_called()
        self.mock_groq.assert_not_called()

    def test_rejectsPrivateTopic_beforeCallingGroq(self):
        csrf = self.client.get(self.topic_url).context['csrf_token']
        self.mock_prepared_topic.return_value = self.topic.model_copy(update={'is_private': True})

        response = self.client.post(self.summary_url, data={'csrf_token': csrf})

        self.assertEqual(403, response.status_code)
        self.assertEqual('error.html', response.template.name)
        self.assertIn(errors.AI_PRIVATE_TOPIC, response.text)
        self.mock_groq.assert_not_called()

    def test_rendersErrorPage_whenTopicChangesBeforeFinalRender(self):
        csrf = self.client.get(self.topic_url).context['csrf_token']
        cases = (
            (errors.TOPIC_NOT_FOUND, 404, 'This topic does not exist or has been deleted.'),
            (self.topic.model_copy(update={'is_private': True}), 403, errors.AI_PRIVATE_TOPIC),
        )

        for topic, status, message in cases:
            with self.subTest(status=status):
                self.mock_display_topic.return_value = topic

                response = self.client.post(self.summary_url, data={'csrf_token': csrf})

                self.assertEqual(status, response.status_code)
                self.assertEqual('error.html', response.template.name)
                self.assertIn(message, response.text)
                self.assertNotIn('AI Discussion Summary', response.text)
                self.complete.assert_called_once()
                self.complete.reset_mock()

    def test_rendersErrorPage_whenTopicChangesDuringGeneration(self):
        csrf = self.client.get(self.topic_url).context['csrf_token']
        self.mock_display_topic.reset_mock()
        cases = (
            (errors.TOPIC_NOT_FOUND, 404, 'This topic does not exist or has been deleted.'),
            (self.topic.model_copy(update={'is_private': True}), 403, errors.AI_PRIVATE_TOPIC),
        )

        for topic, status, message in cases:
            with self.subTest(status=status):
                self.mock_prepared_topic.side_effect = [self.topic, topic]

                response = self.client.post(self.summary_url, data={'csrf_token': csrf})

                self.assertEqual(status, response.status_code)
                self.assertEqual('error.html', response.template.name)
                self.assertIn(message, response.text)
                self.assertNotIn('AI Discussion Summary', response.text)
                self.assertEqual([call(42, self.user), call(42, self.user)], self.mock_prepared_topic.call_args_list)
                self.mock_display_topic.assert_not_called()
                self.complete.assert_called_once()
                self.mock_prepared_topic.reset_mock()
                self.complete.reset_mock()

    def test_rendersExpectedErrorPage_forServiceErrors(self):
        csrf = self.client.get(self.topic_url).context['csrf_token']
        cases = (
            (errors.AI_ACCESS_DENIED, 403, errors.AI_ACCESS_DENIED),
            (errors.TOPIC_NOT_FOUND, 404, 'This topic does not exist or has been deleted.'),
            (errors.AI_NOT_ENOUGH_REPLIES, 400, errors.AI_NOT_ENOUGH_REPLIES),
            (errors.AI_EMPTY_DISCUSSION, 400, errors.AI_EMPTY_DISCUSSION),
            (errors.AI_DISCUSSION_TOO_LONG, 400, errors.AI_DISCUSSION_TOO_LONG),
            (errors.AI_RATE_LIMIT_REACHED, 429, errors.AI_RATE_LIMIT_REACHED),
            (errors.AI_UNAVAILABLE, 503, errors.AI_UNAVAILABLE),
            (errors.AI_SUMMARY_FAILED, 502, errors.AI_SUMMARY_FAILED),
            (None, 502, errors.AI_SUMMARY_FAILED),
        )

        with patch('routers.web.web_topic_routers.summarize_topic') as mock_summary:
            for error, status, message in cases:
                with self.subTest(error=error):
                    mock_summary.return_value = None, error

                    response = self.client.post(self.summary_url, data={'csrf_token': csrf})

                    self.assertEqual(status, response.status_code)
                    self.assertEqual('error.html', response.template.name)
                    self.assertIn(message, response.text)

        self.mock_groq.assert_not_called()



def make_private_topic_response(topic_id=42):
    return TopicResponse(id=topic_id, author='zarko123', title='A valid topic title', content='c' * 32,
                         created_at=datetime(2026, 12, 9, 15, 0), is_locked=False, is_private=True)


@patch('routers.web.web_topic_routers.votes_service.get_user_votes_in_topic', new=Mock(return_value={}))
@patch('routers.web.web_topic_routers.get_reply_permissions', new=Mock(return_value={}))
@patch('routers.web.web_topic_routers.replies_service.get_best_reply', new=Mock(return_value=None))
@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.get_topic_members')
@patch('routers.web.web_topic_routers.get_topic_permissions', return_value={})
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebTopicPageMembers_Should(unittest.TestCase):

    def test_loadsMembers_forPrivateTopic(self, mock_user, mock_get, mock_perms, mock_members, mock_template):
        user = make_user()
        mock_user.return_value = user
        mock_get.return_value = make_private_topic_response()
        mock_members.return_value = ['member list']

        web_topic_routers.topic_page(make_request(), 42)

        mock_members.assert_called_once_with(42, user)
        self.assertEqual(['member list'], mock_template.call_args.kwargs['context']['members'])

    def test_skipsMembers_forPublicTopic(self, mock_user, mock_get, mock_perms, mock_members, mock_template):
        mock_user.return_value = make_user()
        mock_get.return_value = make_topic_response()

        web_topic_routers.topic_page(make_request(), 42)

        mock_members.assert_not_called()
        self.assertEqual([], mock_template.call_args.kwargs['context']['members'])

    def test_showsFlashError_onlyOnce(self, mock_user, mock_get, mock_perms, mock_members, mock_template):
        mock_get.return_value = make_topic_response()
        request = make_request()
        request.session['error'] = 'There is no user with that username.'

        web_topic_routers.topic_page(request, 42)

        self.assertEqual('There is no user with that username.', mock_template.call_args.kwargs['context']['error'])
        self.assertNotIn('error', request.session)


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.add_topic_member')
@patch('routers.web.web_topic_routers.get_user_by_username')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebAddMember_Should(unittest.TestCase):

    def setUp(self):
        self.new_member = User(user_id=6, username='petar_g', role_name='user', is_blocked=False)

    def test_rejectsInvalidCsrfToken(self, mock_user, mock_lookup, mock_add, mock_template):
        with self.assertRaises(HTTPException):
            web_topic_routers.add_member_submit(make_request(), 42, 'petar_g', 'wrong-token')

        mock_add.assert_not_called()

    def test_redirectsGuest_toLogin(self, mock_user, mock_lookup, mock_add, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.add_member_submit(make_request(), 42, 'petar_g', 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_add.assert_not_called()

    def test_asksForUsername_whenFieldIsBlank(self, mock_user, mock_lookup, mock_add, mock_template):
        mock_user.return_value = make_user()
        request = make_request()

        response = web_topic_routers.add_member_submit(request, 42, '   ', 'test-csrf')

        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertIn('Enter the username', request.session['error'])
        mock_lookup.assert_not_called()

    def test_showsNote_whenUsernameDoesNotExist(self, mock_user, mock_lookup, mock_add, mock_template):
        mock_user.return_value = make_user()
        mock_lookup.return_value = None
        request = make_request()

        response = web_topic_routers.add_member_submit(request, 42, 'nobody', 'test-csrf')

        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual(web_topic_routers.MEMBER_FORM_ERRORS[errors.USER_NOT_FOUND], request.session['error'])
        mock_add.assert_not_called()

    def test_showsNote_forSmallMistakes(self, mock_user, mock_lookup, mock_add, mock_template):
        mock_user.return_value = make_user()
        mock_lookup.return_value = self.new_member

        for error in (errors.ALREADY_A_MEMBER, errors.AUTHOR_IS_ALREADY_A_MEMBER, errors.TOPIC_IS_PUBLIC):
            with self.subTest(error=error):
                mock_add.return_value = error
                request = make_request()

                response = web_topic_routers.add_member_submit(request, 42, 'petar_g', 'test-csrf')

                self.assertEqual(303, response.status_code)
                self.assertEqual(web_topic_routers.MEMBER_FORM_ERRORS[error], request.session['error'])
        mock_template.assert_not_called()

    def test_showsErrorPage_forSeriousErrors(self, mock_user, mock_lookup, mock_add, mock_template):
        mock_user.return_value = make_user(user_id=7)
        mock_lookup.return_value = self.new_member

        for error, status_code in ((errors.CANNOT_MANAGE_MEMBERS, 403), (errors.TOPIC_NOT_FOUND, 404)):
            with self.subTest(error=error):
                mock_add.return_value = error

                web_topic_routers.add_member_submit(make_request(), 42, 'petar_g', 'test-csrf')

                self.assertEqual('error.html', mock_template.call_args.kwargs['name'])
                self.assertEqual(status_code, mock_template.call_args.kwargs['status_code'])

    def test_addsMember_byUsername(self, mock_user, mock_lookup, mock_add, mock_template):
        user = make_user()
        mock_user.return_value = user
        mock_lookup.return_value = self.new_member
        mock_add.return_value = ['updated member list']
        request = make_request()

        response = web_topic_routers.add_member_submit(request, 42, '  petar_g  ', 'test-csrf')

        mock_lookup.assert_called_once_with('petar_g')
        mock_add.assert_called_once_with(42, user, 6)
        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual('petar_g can now see this topic.', request.session['message'])


class WebInvitationLanguage_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.mount('/static', StaticFiles(directory='static'), name='static')
        app.include_router(web_topic_routers.web_topic_router)
        self.client = TestClient(SessionMiddleware(app, secret_key='test-invitation-session'), follow_redirects=False)
        self.addCleanup(self.client.close)
        self.user = make_user()
        self.topic_url = '/forum/topics/42'
        self.invited = make_user(user_id=6).model_copy(update={'username': 'fixture_invitee'})
        topic = make_topic_response().model_copy(update={'is_private': True})
        self.enterContext(patch.object(web_topic_routers, 'get_web_current_user', return_value=self.user))
        self.enterContext(patch.object(web_topic_routers, 'get_topic_by_id', return_value=topic))
        self.enterContext(patch.object(web_topic_routers, 'get_topic_permissions', return_value={}))
        self.enterContext(patch.object(web_topic_routers, 'get_topic_members', return_value=[]))
        self.enterContext(patch.object(web_topic_routers.replies_service, 'get_best_reply', return_value=None))
        self.enterContext(patch.object(web_topic_routers.votes_service, 'get_user_votes_in_topic', return_value={}))
        self.lookup = self.enterContext(patch.object(web_topic_routers, 'get_user_by_username', return_value=self.invited))
        self.add = self.enterContext(patch.object(web_topic_routers, 'add_topic_member', return_value=[self.invited]))

    def test_invitationFlashUsesSelectedLanguage_andPreservesUsername(self):
        cases = (
            ('en', 'fixture_invitee can now see this topic.'),
            ('bg', 'fixture_invitee вече има достъп до тази тема.'),
            ('de', 'fixture_invitee kann dieses Thema jetzt sehen.'),
        )
        for language, expected in cases:
            with self.subTest(language=language):
                self.client.cookies.set('language', language)
                csrf = self.client.get(self.topic_url).context['csrf_token']
                response = self.client.post(f'{self.topic_url}/members/add',
                                            data={'username': self.invited.username, 'csrf_token': csrf})

                self.assertEqual(303, response.status_code)
                self.assertEqual(self.topic_url, response.headers['location'])
                self.lookup.assert_called_with(self.invited.username)
                self.add.assert_called_with(42, self.user, self.invited.user_id)
                page = self.client.get(response.headers['location'])
                self.assertEqual(200, page.status_code)
                self.assertEqual(language, page.context['language'])
                self.assertEqual(expected, page.context['message'])
                self.assertIn(f'<p class="success">{expected}</p>', page.text)
                self.assertNotIn(expected, self.client.get(self.topic_url).text)

    def test_invitationFlashEscapesUsername_whenRendered(self):
        username = '<fixture>'
        self.lookup.return_value = self.invited.model_copy(update={'username': username})
        csrf = self.client.get(self.topic_url).context['csrf_token']
        response = self.client.post(f'{self.topic_url}/members/add',
                                    data={'username': username, 'csrf_token': csrf})

        self.assertEqual(303, response.status_code)
        page = self.client.get(self.topic_url)
        self.assertIn(f'<p class="success">{escape(username)} can now see this topic.</p>', page.text)
        self.assertNotIn(username, page.text)


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.remove_topic_member')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebRemoveMember_Should(unittest.TestCase):

    def test_rejectsInvalidCsrfToken(self, mock_user, mock_remove, mock_template):
        with self.assertRaises(HTTPException):
            web_topic_routers.remove_member_submit(make_request(), 42, 6, 'wrong-token')

        mock_remove.assert_not_called()

    def test_redirectsGuest_toLogin(self, mock_user, mock_remove, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.remove_member_submit(make_request(), 42, 6, 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_remove.assert_not_called()

    def test_showsNote_whenUserIsNotAMember(self, mock_user, mock_remove, mock_template):
        mock_user.return_value = make_user()
        mock_remove.return_value = errors.NOT_A_MEMBER
        request = make_request()

        response = web_topic_routers.remove_member_submit(request, 42, 6, 'test-csrf')

        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual(web_topic_routers.MEMBER_FORM_ERRORS[errors.NOT_A_MEMBER], request.session['error'])

    def test_showsErrorPage_whenNotAllowed(self, mock_user, mock_remove, mock_template):
        mock_user.return_value = make_user(user_id=7)
        mock_remove.return_value = errors.CANNOT_MANAGE_MEMBERS

        web_topic_routers.remove_member_submit(make_request(), 42, 6, 'test-csrf')

        self.assertEqual(403, mock_template.call_args.kwargs['status_code'])

    def test_removesOtherMember_andStaysOnTopic(self, mock_user, mock_remove, mock_template):
        author = make_user(user_id=4)
        mock_user.return_value = author
        mock_remove.return_value = None
        request = make_request()

        response = web_topic_routers.remove_member_submit(request, 42, 6, 'test-csrf')

        mock_remove.assert_called_once_with(42, author, 6)
        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual('The member was removed.', request.session['message'])

    def test_leavingTopic_goesBackToList(self, mock_user, mock_remove, mock_template):
        member = make_user(user_id=6)
        mock_user.return_value = member
        mock_remove.return_value = None
        request = make_request()

        response = web_topic_routers.remove_member_submit(request, 42, 6, 'test-csrf')

        mock_remove.assert_called_once_with(42, member, 6)
        self.assertEqual('/forum/topics', response.headers['location'])
        self.assertEqual('You left the topic.', request.session['message'])


@patch('routers.web.web_topic_routers.votes_service.get_user_votes_in_topic', new=Mock(return_value={}))
@patch('routers.web.web_topic_routers.get_reply_permissions', new=Mock(return_value={}))
@patch('routers.web.web_topic_routers.get_topic_members', new=Mock(return_value=[]))
@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.replies_service.get_best_reply')
@patch('routers.web.web_topic_routers.get_topic_permissions', return_value={})
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user', return_value=None)
class WebTopicPageBestReply_Should(unittest.TestCase):

    def test_passesBestReplyId_whenTopicHasOne(self, mock_user, mock_get, mock_perms, mock_best, mock_template):
        mock_get.return_value = make_topic_response()
        mock_best.return_value = Mock(reply_id=17)

        web_topic_routers.topic_page(make_request(), 42)

        mock_best.assert_called_once_with(42)
        self.assertEqual(17, mock_template.call_args.kwargs['context']['best_reply_id'])

    def test_passesNone_whenTopicHasNoBestReply(self, mock_user, mock_get, mock_perms, mock_best, mock_template):
        mock_get.return_value = make_topic_response()
        mock_best.return_value = None

        web_topic_routers.topic_page(make_request(), 42)

        self.assertIsNone(mock_template.call_args.kwargs['context']['best_reply_id'])


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.get_topic_permissions')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebCreateReplyPage_Should(unittest.TestCase):

    def test_redirectsGuest_toLogin(self, mock_user, mock_get, mock_perms, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.create_reply_page(make_request(), 42)

        self.assertEqual('/login', response.headers['location'])
        mock_get.assert_not_called()

    def test_showsErrorPage_whenTopicCannotBeViewed(self, mock_user, mock_get, mock_perms, mock_template):
        mock_user.return_value = make_user()
        mock_get.return_value = errors.TOPIC_NOT_FOUND

        web_topic_routers.create_reply_page(make_request(), 42)

        self.assertEqual(404, mock_template.call_args.kwargs['status_code'])
        mock_perms.assert_not_called()

    def test_showsForbiddenPage_whenUserCannotReply(self, mock_user, mock_get, mock_perms, mock_template):
        mock_user.return_value = make_user()
        mock_get.return_value = make_topic_response()
        mock_perms.return_value = {'can_reply': False}

        web_topic_routers.create_reply_page(make_request(), 42)

        kwargs = mock_template.call_args.kwargs
        self.assertEqual('error.html', kwargs['name'])
        self.assertEqual(403, kwargs['status_code'])

    def test_rendersEmptyForm_withTheTopic(self, mock_user, mock_get, mock_perms, mock_template):
        user = make_user()
        mock_user.return_value = user
        topic = make_topic_response()
        mock_get.return_value = topic
        mock_perms.return_value = {'can_reply': True}
        request = make_request()

        web_topic_routers.create_reply_page(request, 42)

        mock_template.assert_called_once_with(request=request, name='create_reply.html',
                                              context={'current_user': user, 'topic': topic,
                                                       'content': '', 'error': None})


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.replies_service.create')
@patch('routers.web.web_topic_routers.get_topic_permissions')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebCreateReplySubmit_Should(unittest.TestCase):

    def test_rejectsInvalidCsrfToken(self, mock_user, mock_get, mock_perms, mock_create, mock_template):
        with self.assertRaises(HTTPException):
            web_topic_routers.create_reply_submit(make_request(), 42, 'Great tip!', 'wrong-token')

        mock_create.assert_not_called()

    def test_redirectsGuest_toLogin(self, mock_user, mock_get, mock_perms, mock_create, mock_template):
        mock_user.return_value = None

        response = web_topic_routers.create_reply_submit(make_request(), 42, 'Great tip!', 'test-csrf')

        self.assertEqual('/login', response.headers['location'])
        mock_create.assert_not_called()

    def test_showsErrorPage_whenTopicCannotBeViewed(self, mock_user, mock_get, mock_perms, mock_create, mock_template):
        mock_user.return_value = make_user()
        mock_get.return_value = errors.CANNOT_VIEW_TOPIC

        web_topic_routers.create_reply_submit(make_request(), 42, 'Great tip!', 'test-csrf')

        self.assertEqual(403, mock_template.call_args.kwargs['status_code'])
        mock_create.assert_not_called()

    def test_showsForbiddenPage_whenUserCannotReply(self, mock_user, mock_get, mock_perms, mock_create, mock_template):
        mock_user.return_value = make_user()
        mock_get.return_value = make_topic_response()
        mock_perms.return_value = {'can_reply': False}

        web_topic_routers.create_reply_submit(make_request(), 42, 'Great tip!', 'test-csrf')

        self.assertEqual('error.html', mock_template.call_args.kwargs['name'])
        mock_create.assert_not_called()

    def test_reshowsForm_withReplyRule_whenTooShort(self, mock_user, mock_get, mock_perms, mock_create, mock_template):
        user = make_user()
        mock_user.return_value = user
        topic = make_topic_response()
        mock_get.return_value = topic
        mock_perms.return_value = {'can_reply': True}
        request = make_request()

        web_topic_routers.create_reply_submit(request, 42, ' x ', 'test-csrf')

        mock_create.assert_not_called()
        mock_template.assert_called_once_with(request=request, name='create_reply.html',
                                              context={'current_user': user, 'topic': topic, 'content': ' x ',
                                                       'error': web_topic_routers.REPLY_FIELD_RULES['content']},
                                              status_code=422)

    def test_postsReply_andJumpsToIt(self, mock_user, mock_get, mock_perms, mock_create, mock_template):
        user = make_user(user_id=6)
        mock_user.return_value = user
        mock_get.return_value = make_topic_response()
        mock_perms.return_value = {'can_reply': True}
        mock_create.return_value = Mock(reply_id=99)
        request = make_request()

        response = web_topic_routers.create_reply_submit(request, 42, '  Try a gel moisturizer.  ', 'test-csrf')

        saved = mock_create.call_args.args[0]
        self.assertEqual((42, 6, 'Try a gel moisturizer.'), (saved.topic_id, saved.author_id, saved.content))
        self.assertEqual(303, response.status_code)
        self.assertEqual('/forum/topics/42#reply-99', response.headers['location'])
        self.assertEqual('Your reply was posted.', request.session['message'])


class WebBestReply_Should(unittest.TestCase):
    """Choosing and unmarking the best reply share the same first steps, so they share these tests."""

    ROUTES = [('choose_best_reply_submit', (17,)), ('remove_best_reply_submit', ())]

    def call(self, route_name, extra, request, csrf_token='test-csrf'):
        return getattr(web_topic_routers, route_name)(request, 42, *extra, csrf_token)

    def test_rejectInvalidCsrfToken(self):
        for route_name, extra in self.ROUTES:
            with self.subTest(route=route_name), self.assertRaises(HTTPException):
                self.call(route_name, extra, make_request(), csrf_token='wrong-token')

    def test_redirectGuest_toLogin(self):
        for route_name, extra in self.ROUTES:
            with self.subTest(route=route_name), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=None):
                response = self.call(route_name, extra, make_request())

                self.assertEqual('/login', response.headers['location'])

    def test_showErrorPage_whenTopicCannotBeViewed(self):
        for route_name, extra in self.ROUTES:
            with self.subTest(route=route_name), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=make_user()), \
                 patch('routers.web.web_topic_routers.get_topic_by_id', return_value=errors.TOPIC_NOT_FOUND), \
                 patch('routers.web.web_topic_routers.templates.TemplateResponse') as mock_template:
                self.call(route_name, extra, make_request())

                self.assertEqual(404, mock_template.call_args.kwargs['status_code'])

    def test_showForbiddenPage_whenUserIsNotTheAuthor(self):
        for route_name, extra in self.ROUTES:
            with self.subTest(route=route_name), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=make_user(user_id=7)), \
                 patch('routers.web.web_topic_routers.get_topic_by_id', return_value=make_topic_response()), \
                 patch('routers.web.web_topic_routers.get_topic_permissions', return_value={'can_choose_best_reply': False}), \
                 patch('routers.web.web_topic_routers.replies_service') as mock_replies, \
                 patch('routers.web.web_topic_routers.templates.TemplateResponse') as mock_template:
                self.call(route_name, extra, make_request())

                kwargs = mock_template.call_args.kwargs
                self.assertEqual('error.html', kwargs['name'])
                self.assertEqual(403, kwargs['status_code'])
                mock_replies.set_best_reply.assert_not_called()
                mock_replies.remove_best_reply.assert_not_called()


@patch('routers.web.web_topic_routers.replies_service')
@patch('routers.web.web_topic_routers.get_topic_permissions', return_value={'can_choose_best_reply': True})
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebChooseBestReply_Should(unittest.TestCase):

    def test_showsNote_whenReplyIsFromAnotherTopic(self, mock_user, mock_get, mock_perms, mock_replies):
        mock_user.return_value = make_user()
        mock_get.return_value = make_topic_response()
        mock_replies.belongs_to_topic.return_value = False
        request = make_request()

        response = web_topic_routers.choose_best_reply_submit(request, 42, 17, 'test-csrf')

        mock_replies.belongs_to_topic.assert_called_once_with(17, 42)
        mock_replies.set_best_reply.assert_not_called()
        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual('That reply is not part of this topic.', request.session['error'])

    def test_marksBestReply_andJumpsToIt(self, mock_user, mock_get, mock_perms, mock_replies):
        mock_user.return_value = make_user()
        mock_get.return_value = make_topic_response()
        mock_replies.belongs_to_topic.return_value = True
        request = make_request()

        response = web_topic_routers.choose_best_reply_submit(request, 42, 17, 'test-csrf')

        mock_replies.set_best_reply.assert_called_once_with(42, 17)
        self.assertEqual('/forum/topics/42#reply-17', response.headers['location'])
        self.assertEqual('You marked the best reply.', request.session['message'])


@patch('routers.web.web_topic_routers.replies_service')
@patch('routers.web.web_topic_routers.get_topic_permissions', return_value={'can_choose_best_reply': True})
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebRemoveBestReply_Should(unittest.TestCase):

    def test_showsNote_whenThereIsNoBestReply(self, mock_user, mock_get, mock_perms, mock_replies):
        mock_user.return_value = make_user()
        mock_get.return_value = make_topic_response()
        mock_replies.get_best_reply.return_value = None
        request = make_request()

        response = web_topic_routers.remove_best_reply_submit(request, 42, 'test-csrf')

        mock_replies.remove_best_reply.assert_not_called()
        self.assertEqual('This topic has no best reply.', request.session['error'])
        self.assertEqual('/forum/topics/42', response.headers['location'])

    def test_unmarksBestReply(self, mock_user, mock_get, mock_perms, mock_replies):
        mock_user.return_value = make_user()
        mock_get.return_value = make_topic_response()
        mock_replies.get_best_reply.return_value = Mock(reply_id=17)
        request = make_request()

        response = web_topic_routers.remove_best_reply_submit(request, 42, 'test-csrf')

        mock_replies.remove_best_reply.assert_called_once_with(42)
        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual('The best reply was unmarked.', request.session['message'])


def make_reply(reply_id=17, topic_id=42, author_id=4, content='Original reply text'):
    return Reply(reply_id=reply_id, topic_id=topic_id, author_id=author_id, content=content)


@patch('routers.web.web_topic_routers.replies_service.get_by_id')
class LoadReply_Should(unittest.TestCase):

    def test_returnsReply_whenItBelongsToTheTopic(self, mock_get):
        reply = make_reply(topic_id=42)
        mock_get.return_value = reply

        self.assertEqual(reply, web_topic_routers.load_reply(42, 17))

    def test_returnsNotFound_whenReplyDoesNotExist(self, mock_get):
        mock_get.return_value = None

        self.assertEqual(errors.REPLY_NOT_FOUND, web_topic_routers.load_reply(42, 17))

    def test_returnsNotFound_whenReplyBelongsToAnotherTopic(self, mock_get):
        mock_get.return_value = make_reply(topic_id=7)

        self.assertEqual(errors.REPLY_NOT_FOUND, web_topic_routers.load_reply(42, 17))


class WebReplyActions_Should(unittest.TestCase):
    """Edit (both steps), delete and vote all start the same way, so they share these tests."""

    ROUTES = [
        ('edit_reply_page', ()),
        ('edit_reply_submit', ('Changed reply text', 'test-csrf')),
        ('delete_reply_submit', ('test-csrf',)),
        ('vote_reply_submit', (1, 'test-csrf')),
    ]

    def call(self, route_name, extra, request=None):
        return getattr(web_topic_routers, route_name)(request or make_request(), 42, 17, *extra)

    def test_redirectGuest_toLogin(self):
        for route_name, extra in self.ROUTES:
            with self.subTest(route=route_name), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=None), \
                 patch('routers.web.web_topic_routers.get_topic_by_id') as mock_get:
                response = self.call(route_name, extra)

                self.assertEqual('/login', response.headers['location'])
                mock_get.assert_not_called()

    def test_showErrorPage_whenTopicCannotBeViewed(self):
        for route_name, extra in self.ROUTES:
            with self.subTest(route=route_name), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=make_user()), \
                 patch('routers.web.web_topic_routers.get_topic_by_id', return_value=errors.CANNOT_VIEW_TOPIC), \
                 patch('routers.web.web_topic_routers.load_reply') as mock_load, \
                 patch('routers.web.web_topic_routers.templates.TemplateResponse') as mock_template:
                self.call(route_name, extra)

                self.assertEqual(403, mock_template.call_args.kwargs['status_code'])
                mock_load.assert_not_called()

    def test_showNotFoundPage_whenReplyIsMissingOrInAnotherTopic(self):
        for route_name, extra in self.ROUTES:
            with self.subTest(route=route_name), \
                 patch('routers.web.web_topic_routers.get_web_current_user', return_value=make_user()), \
                 patch('routers.web.web_topic_routers.get_topic_by_id', return_value=make_topic_response()), \
                 patch('routers.web.web_topic_routers.load_reply', return_value=errors.REPLY_NOT_FOUND), \
                 patch('routers.web.web_topic_routers.templates.TemplateResponse') as mock_template:
                self.call(route_name, extra)

                kwargs = mock_template.call_args.kwargs
                self.assertEqual('error.html', kwargs['name'])
                self.assertEqual(404, kwargs['status_code'])

    def test_postRoutes_rejectInvalidCsrfToken(self):
        for route_name, extra in self.ROUTES[1:]:
            bad_extra = extra[:-1] + ('wrong-token',)
            with self.subTest(route=route_name), self.assertRaises(HTTPException):
                self.call(route_name, bad_extra)


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.load_reply')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebEditReplyPage_Should(unittest.TestCase):

    def test_showsForbiddenPage_whenNotTheReplyAuthor(self, mock_user, mock_get, mock_load, mock_template):
        mock_user.return_value = make_user(user_id=7)
        mock_get.return_value = make_topic_response()
        mock_load.return_value = make_reply(author_id=4)

        web_topic_routers.edit_reply_page(make_request(), 42, 17)

        kwargs = mock_template.call_args.kwargs
        self.assertEqual('error.html', kwargs['name'])
        self.assertEqual(403, kwargs['status_code'])

    def test_rendersFormPrefilled_withCurrentText(self, mock_user, mock_get, mock_load, mock_template):
        user = make_user(user_id=4)
        mock_user.return_value = user
        topic = make_topic_response()
        mock_get.return_value = topic
        mock_load.return_value = make_reply(author_id=4, content='Original reply text')
        request = make_request()

        web_topic_routers.edit_reply_page(request, 42, 17)

        mock_load.assert_called_once_with(42, 17)
        mock_template.assert_called_once_with(request=request, name='edit_reply.html',
                                              context={'current_user': user, 'topic': topic, 'reply_id': 17,
                                                       'content': 'Original reply text', 'error': None})


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.replies_service.update')
@patch('routers.web.web_topic_routers.load_reply')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebEditReplySubmit_Should(unittest.TestCase):

    def test_showsForbiddenPage_whenNotTheReplyAuthor(self, mock_user, mock_get, mock_load, mock_update, mock_template):
        mock_user.return_value = make_user(user_id=7)
        mock_get.return_value = make_topic_response()
        mock_load.return_value = make_reply(author_id=4)

        web_topic_routers.edit_reply_submit(make_request(), 42, 17, 'Changed reply text', 'test-csrf')

        self.assertEqual(403, mock_template.call_args.kwargs['status_code'])
        mock_update.assert_not_called()

    def test_reshowsForm_withTypedText_whenTooShort(self, mock_user, mock_get, mock_load, mock_update, mock_template):
        user = make_user(user_id=4)
        mock_user.return_value = user
        topic = make_topic_response()
        mock_get.return_value = topic
        mock_load.return_value = make_reply(author_id=4)
        request = make_request()

        web_topic_routers.edit_reply_submit(request, 42, 17, '  ', 'test-csrf')

        mock_update.assert_not_called()
        mock_template.assert_called_once_with(request=request, name='edit_reply.html',
                                              context={'current_user': user, 'topic': topic, 'reply_id': 17,
                                                       'content': '  ',
                                                       'error': web_topic_routers.REPLY_FIELD_RULES['content']},
                                              status_code=422)

    def test_savesStrippedText_andJumpsToReply(self, mock_user, mock_get, mock_load, mock_update, mock_template):
        mock_user.return_value = make_user(user_id=4)
        mock_get.return_value = make_topic_response()
        mock_load.return_value = make_reply(author_id=4)
        request = make_request()

        response = web_topic_routers.edit_reply_submit(request, 42, 17, '  Changed reply text  ', 'test-csrf')

        mock_update.assert_called_once_with(17, 'Changed reply text')
        self.assertEqual('/forum/topics/42#reply-17', response.headers['location'])
        self.assertEqual('Your reply was updated.', request.session['message'])


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.replies_service.delete')
@patch('routers.web.web_topic_routers.load_reply')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebDeleteReply_Should(unittest.TestCase):

    def test_showsForbiddenPage_forOtherUser(self, mock_user, mock_get, mock_load, mock_delete, mock_template):
        mock_user.return_value = make_user(user_id=7)
        mock_get.return_value = make_topic_response()
        mock_load.return_value = make_reply(author_id=4)

        web_topic_routers.delete_reply_submit(make_request(), 42, 17, 'test-csrf')

        self.assertEqual(403, mock_template.call_args.kwargs['status_code'])
        mock_delete.assert_not_called()

    def test_deletesOwnReply(self, mock_user, mock_get, mock_load, mock_delete, mock_template):
        mock_user.return_value = make_user(user_id=4)
        mock_get.return_value = make_topic_response()
        mock_load.return_value = make_reply(author_id=4)
        request = make_request()

        response = web_topic_routers.delete_reply_submit(request, 42, 17, 'test-csrf')

        mock_delete.assert_called_once_with(17)
        self.assertEqual('/forum/topics/42', response.headers['location'])
        self.assertEqual('The reply was deleted.', request.session['message'])

    def test_adminCanDelete_othersReply(self, mock_user, mock_get, mock_load, mock_delete, mock_template):
        mock_user.return_value = make_user(user_id=1, role='admin')
        mock_get.return_value = make_topic_response()
        mock_load.return_value = make_reply(author_id=4)

        web_topic_routers.delete_reply_submit(make_request(), 42, 17, 'test-csrf')

        mock_delete.assert_called_once_with(17)


@patch('routers.web.web_topic_routers.templates.TemplateResponse')
@patch('routers.web.web_topic_routers.votes_service')
@patch('routers.web.web_topic_routers.get_topic_permissions', return_value={'can_vote': True})
@patch('routers.web.web_topic_routers.load_reply')
@patch('routers.web.web_topic_routers.get_topic_by_id')
@patch('routers.web.web_topic_routers.get_web_current_user')
class WebVoteReply_Should(unittest.TestCase):

    def setUp(self):
        self.voter = make_user(user_id=6)

    def prepare(self, mock_user, mock_get, mock_load):
        mock_user.return_value = self.voter
        mock_get.return_value = make_topic_response()
        mock_load.return_value = make_reply(author_id=4)

    def test_rejectsValuesOtherThanLikeOrDislike(self, mock_user, mock_get, mock_load, mock_perms, mock_votes, mock_template):
        mock_user.return_value = self.voter

        for value in (0, 2, -5):
            with self.subTest(value=value):
                web_topic_routers.vote_reply_submit(make_request(), 42, 17, value, 'test-csrf')

                self.assertEqual(400, mock_template.call_args.kwargs['status_code'])
        mock_get.assert_not_called()
        mock_votes.vote.assert_not_called()

    def test_refusesVoteOnOwnReply(self, mock_user, mock_get, mock_load, mock_perms, mock_votes, mock_template):
        self.prepare(mock_user, mock_get, mock_load)
        mock_load.return_value = make_reply(author_id=6)

        web_topic_routers.vote_reply_submit(make_request(), 42, 17, 1, 'test-csrf')

        self.assertEqual(403, mock_template.call_args.kwargs['status_code'])
        mock_votes.vote.assert_not_called()

    def test_refusesVote_whenUserCannotVoteInTopic(self, mock_user, mock_get, mock_load, mock_perms, mock_votes, mock_template):
        self.prepare(mock_user, mock_get, mock_load)
        mock_perms.return_value = {'can_vote': False}

        web_topic_routers.vote_reply_submit(make_request(), 42, 17, 1, 'test-csrf')

        self.assertEqual(403, mock_template.call_args.kwargs['status_code'])
        mock_votes.vote.assert_not_called()

    def test_savesVote_whenUserHasNotVotedYet(self, mock_user, mock_get, mock_load, mock_perms, mock_votes, mock_template):
        self.prepare(mock_user, mock_get, mock_load)
        mock_votes.get_vote.return_value = None

        response = web_topic_routers.vote_reply_submit(make_request(), 42, 17, 1, 'test-csrf')

        mock_votes.vote.assert_called_once_with(6, 17, 1)
        mock_votes.remove_vote.assert_not_called()
        self.assertEqual('/forum/topics/42#reply-17', response.headers['location'])

    def test_switchesVote_fromLikeToDislike(self, mock_user, mock_get, mock_load, mock_perms, mock_votes, mock_template):
        self.prepare(mock_user, mock_get, mock_load)
        mock_votes.get_vote.return_value = Mock(vote=1)

        web_topic_routers.vote_reply_submit(make_request(), 42, 17, -1, 'test-csrf')

        mock_votes.vote.assert_called_once_with(6, 17, -1)
        mock_votes.remove_vote.assert_not_called()

    def test_takesVoteBack_whenSameButtonIsClickedAgain(self, mock_user, mock_get, mock_load, mock_perms, mock_votes, mock_template):
        self.prepare(mock_user, mock_get, mock_load)
        mock_votes.get_vote.return_value = Mock(vote=1)

        web_topic_routers.vote_reply_submit(make_request(), 42, 17, 1, 'test-csrf')

        mock_votes.remove_vote.assert_called_once_with(6, 17)
        mock_votes.vote.assert_not_called()


@patch('routers.web.web_topic_routers.get_topic_permissions', return_value={'can_vote': True})
@patch('routers.web.web_topic_routers.votes_service.get_user_votes_in_topic', return_value={17: 1})
@patch('routers.web.web_topic_routers.get_reply_permissions', return_value={17: {'can_edit': True, 'can_delete': True}})
@patch('routers.web.web_topic_routers.get_topic_members', return_value=[])
@patch('routers.web.web_topic_routers.replies_service.get_best_reply', return_value=None)
class TopicPageContext_Should(unittest.TestCase):

    def test_includesVotesAndReplyPermissions_forLoggedInUser(self, mock_best, mock_members, mock_reply_perms, mock_my_votes, mock_perms):
        user = make_user(user_id=6)
        topic = make_topic_response(topic_id=42)

        context = web_topic_routers.topic_page_context(make_request(), topic, user)

        mock_my_votes.assert_called_once_with(6, 42)
        mock_reply_perms.assert_called_once_with(topic.replies, user)
        self.assertEqual({17: 1}, context['my_votes'])
        self.assertEqual({17: {'can_edit': True, 'can_delete': True}}, context['reply_permissions'])
        self.assertTrue(context['can_vote'])
        self.assertIsNone(context['ai_summary'])

    def test_skipsVotesQuery_forGuest(self, mock_best, mock_members, mock_reply_perms, mock_my_votes, mock_perms):
        context = web_topic_routers.topic_page_context(make_request(), make_topic_response(), None)

        mock_my_votes.assert_not_called()
        self.assertEqual({}, context['my_votes'])

    def test_passesAiSummary_whenGiven(self, mock_best, mock_members, mock_reply_perms, mock_my_votes, mock_perms):
        context = web_topic_routers.topic_page_context(make_request(), make_topic_response(), None, ai_summary='Short summary')

        self.assertEqual('Short summary', context['ai_summary'])
