import unittest
from unittest.mock import Mock, patch

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.web import web_topic_routers
from data.models.user import User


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
                                                       'sort': 'newest', 'page': 1, 'has_next_page': False})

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
