import unittest
from unittest.mock import Mock, patch
from datetime import datetime

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from services import stats_service
    from routers.web import web_home_routers
from common.translations import get_translations
from data.models.user import User


NOW = datetime(2026, 11, 24, 12, 0, 0)


@patch('services.stats_service.get_replies_count')
@patch('services.stats_service.get_online_users_count')
@patch('services.stats_service.get_topics_count')
@patch('services.stats_service.get_active_users_count')
@patch('services.stats_service.get_all_users_count')
class GetHomeStats_Should(unittest.TestCase):

    def test_returnsCounts_fromAllServices(self, mock_users, mock_active, mock_topics, mock_online, mock_replies):
        mock_users.return_value = 12
        mock_active.return_value = 8
        mock_topics.return_value = 5
        mock_replies.return_value = 20
        mock_online.return_value = 2

        result = stats_service.get_home_stats()

        self.assertEqual({'users': 12, 'active_users': 8, 'topics': 5, 'replies': 20, 'online_users': 2}, result)
        mock_users.assert_called_once_with()
        mock_active.assert_called_once_with()
        mock_topics.assert_called_once_with()
        mock_replies.assert_called_once_with()
        mock_online.assert_called_once_with()

    def test_returnsZeros_whenForumIsEmpty(self, mock_users, mock_active, mock_topics, mock_online, mock_replies):
        mock_users.return_value = 0
        mock_active.return_value = 0
        mock_topics.return_value = 0
        mock_replies.return_value = 0
        mock_online.return_value = 0

        self.assertEqual({'users': 0, 'active_users': 0, 'topics': 0, 'replies': 0, 'online_users': 0},
                         stats_service.get_home_stats())


class HomeRouters_Should(unittest.TestCase):

    @patch('routers.web.web_home_routers.get_top_users')
    @patch('routers.web.web_home_routers.templates')
    @patch('routers.web.web_home_routers.get_web_current_user')
    @patch('routers.web.web_home_routers.get_topics_by_replies')
    @patch('routers.web.web_home_routers.get_recent_topics')
    @patch('routers.web.web_home_routers.get_home_stats')
    def test_passesStatsAndTopicsAndUser_toHomeTemplate(self, mock_stats, mock_recent, mock_popular,
                                                      mock_user, mock_templates, mock_top_users):
        request = Mock()
        mock_stats.return_value = {'users': 5, 'topics': 2, 'active_users': 4, 'replies': 8, 'online_users': 1}
        mock_recent.return_value = [{'topic_id': 1, 'title': 'Best SPF', 'author': 'anna', 'created_at': NOW}]
        mock_popular.return_value = [{'topic_id': 2, 'title': 'Daily routine', 'author': 'maria',
                                     'created_at': NOW, 'replies_count': 5}]
        mock_user.return_value = None
        mock_top_users.return_value = [{'user_id': 5, 'username': 'anna'}]

        result = web_home_routers.index(request)

        self.assertEqual(mock_templates.TemplateResponse.return_value, result)
        mock_templates.TemplateResponse.assert_called_once_with(
            request=request, name='index.html',
            context={'stats': mock_stats.return_value, 'current_user': None,
                     'recent_topics': mock_recent.return_value, 'popular_topics': mock_popular.return_value,
                     'top_users': mock_top_users.return_value})
        mock_stats.assert_called_once_with()
        mock_recent.assert_called_once_with()
        mock_popular.assert_called_once_with()
        mock_top_users.assert_called_once_with()
        mock_user.assert_called_once_with(request)

    def test_homeTemplateShowsInitialOnlineCount(self):
        template = web_home_routers.templates.get_template('index.html')
        html = template.render(language='en', t=get_translations('en'), stats={'online_users': 3}, url_for=lambda name, path: '/static' + path)

        self.assertIn('id="online-users">3</p>', html)

    def test_homeTemplateShowsRoleBelowGreeting_forPrivilegedUsers(self):
        template = web_home_routers.templates.get_template('index.html')
        cases = (
            ('owner', 'You are an Owner.'),
            ('admin', 'You are an Administrator.'),
            ('moderator', 'You are a Moderator.'),
            ('user', None),
        )

        for role, message in cases:
            with self.subTest(role=role):
                user = User(user_id=4, username='test_user', role_name=role, is_blocked=False)
                html = template.render(language='en', t=get_translations('en'), stats={}, current_user=user, url_for=lambda name, path: '/static' + path)

                greeting = 'Hello <a href="/profile">test_user</a>'
                self.assertIn(greeting, html)
                if message:
                    self.assertEqual(1, html.count('class="page-description home-role"'))
                    self.assertLess(html.index(greeting), html.index(message))
                else:
                    self.assertNotIn('home-role', html)


class OnlineUsers_Should(unittest.TestCase):

    @patch('routers.web.web_home_routers.get_online_users_count', return_value=2)
    @patch('common.auth.update_last_seen')
    def test_returnsOnlineCount_withoutUpdatingActivityForGuest(self, mock_seen, mock_count):
        request = Mock()
        request.cookies = {}

        self.assertEqual({'online_users': 2}, web_home_routers.online_users(request))
        mock_seen.assert_not_called()
        mock_count.assert_called_once_with()

    @patch('routers.web.web_home_routers.get_online_users_count')
    @patch('common.auth.update_last_seen')
    @patch('common.auth.is_session_valid', return_value=True)
    @patch('common.auth.get_user_by_id')
    @patch('common.auth.get_session_from_token', return_value=(4, 'session-id'))
    def test_updatesCurrentUserActivity_beforeCountingOnlineUsers(self, mock_token, mock_get, mock_valid,
                                                                  mock_seen, mock_count):
        request = Mock()
        request.cookies = {'access_token': 'test-token'}
        mock_get.return_value = User(user_id=4, username='test_user', role_name='user', is_blocked=False)

        def count_after_update():
            mock_seen.assert_called_once_with(4, 'session-id')
            return 1

        mock_count.side_effect = count_after_update

        self.assertEqual({'online_users': 1}, web_home_routers.online_users(request))
        mock_count.assert_called_once_with()


class StatsTopics_Should(unittest.TestCase):

    @patch('services.stats_service.read_query')
    def test_getRecentTopics_returnsListOfDicts(self, mock_read):
        mock_read.return_value = [(1, 'Best SPF', 'anna', NOW)]

        result = stats_service.get_recent_topics()

        self.assertEqual(
            [{'topic_id': 1, 'title': 'Best SPF', 'author': 'anna', 'created_at': NOW}],
            result)

    @patch('services.stats_service.read_query')
    def test_getRecentTopics_returnsEmptyList_whenNoTopics(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], stats_service.get_recent_topics())

    @patch('services.stats_service.read_query')
    def test_getTopicsByReplies_returnsListWithRepliesCount(self, mock_read):
        mock_read.return_value = [(1, 'Best SPF', 'anna', NOW, 5)]

        result = stats_service.get_topics_by_replies()

        self.assertEqual(
            [{'topic_id': 1, 'title': 'Best SPF', 'author': 'anna',
              'created_at': NOW, 'replies_count': 5}],
            result)

    @patch('services.stats_service.read_query')
    def test_getTopicsByReplies_returnsEmptyList_whenNoTopics(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], stats_service.get_topics_by_replies())

class StatsTopUsers_Should(unittest.TestCase):

    @patch('services.stats_service.read_query')
    def test_getTopUsers_returnsUsersWithLikesDislikesAndRatio(self, mock_read):
        mock_read.return_value = [(5, 'ana', 3, 1, 0.75, '/static/images/default-avatar.png')]

        result = stats_service.get_top_users()

        expected = [{'user_id': 5, 'username': 'ana', 'likes': 3, 'dislikes': 1, 'likes_ratio': 0.75,
                     'avatar_url': '/static/images/default-avatar.png'}]
        self.assertEqual(expected, result)

    @patch('services.stats_service.read_query')
    def test_getTopUsers_returnsEmptyList_whenNoVotes(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], stats_service.get_top_users())