import unittest
from unittest.mock import Mock, patch

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.web import web_topic_routers
from data.models.user import User
from common import errors
from data.models.topics import TopicResponse
from datetime import datetime
from fastapi import HTTPException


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
                                              context={'current_user': None, 'topic': topic, 'message': None,
                                                       'can_edit_topic': True, 'can_reply': False})

    def test_passesLoggedInUser_toServices(self, mock_user, mock_get, mock_perms, mock_template):
        user = make_user()
        mock_user.return_value = user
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
