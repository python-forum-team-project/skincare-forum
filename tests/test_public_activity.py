import sqlite3
import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.api import replies_routers, stats_routers, user_routers
    from routers.web import web_home_routers, web_user_routers

from common.translations import get_translations
from data.models.user import User, UserProfile


class PublicActivity_Should(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(':memory:', check_same_thread=False)
        self.addCleanup(self.db.close)
        self.db.executescript('''
            CREATE TABLE users (user_id INTEGER PRIMARY KEY, username TEXT, avatar_url TEXT, email TEXT, first_name TEXT);
            CREATE TABLE topics (topic_id INTEGER PRIMARY KEY, author_id INTEGER, title TEXT, created_at TEXT, is_locked BOOLEAN, is_private BOOLEAN);
            CREATE TABLE topic_members (topic_id INTEGER, user_id INTEGER);
            CREATE TABLE replies (reply_id INTEGER PRIMARY KEY, topic_id INTEGER, author_id INTEGER, content TEXT, created_at TEXT);
            CREATE TABLE reply_votes (reply_id INTEGER, vote INTEGER);
            INSERT INTO users VALUES
                (4, 'ana & b/o', NULL, 'ana-private@example.com', 'Private First Name'),
                (5, 'bea', '/static/images/bea.png', 'bea-private@example.com', 'Beatrice'),
                (6, 'cal', NULL, 'cal-private@example.com', 'Callum'),
                (7, 'empty', NULL, 'empty-private@example.com', 'Empty');
            INSERT INTO topics VALUES
                (10, 4, 'Public <b>topic</b>', '2026-11-24 12:00:00', TRUE, FALSE),
                (20, 4, 'Secret topic', '2026-11-25 12:00:00', FALSE, TRUE),
                (30, 5, 'Another public topic', '2026-11-23 12:00:00', FALSE, FALSE),
                (40, 5, 'Private topic without access', '2026-11-26 12:00:00', FALSE, TRUE);
            INSERT INTO replies VALUES
                (11, 10, 4, 'Shared <script>reply</script>', '2026-11-24 13:00:00'),
                (12, 20, 4, 'Secret reply', '2026-11-25 13:00:00'),
                (13, 20, 6, 'Private-only reply', '2026-11-25 14:00:00'),
                (14, 30, 5, 'Another author reply', '2026-11-23 13:00:00'),
                (15, 30, 4, 'Reply in another public topic', '2026-11-23 14:00:00'),
                (16, 40, 4, 'Private reply without access', '2026-11-26 13:00:00');
            INSERT INTO reply_votes VALUES (11, 1), (12, -1), (13, 1), (14, 1), (14, 1);
        ''')

        app = FastAPI()
        app.add_middleware(SessionMiddleware, secret_key='test-session-secret')
        app.mount('/static', StaticFiles(directory='static'), name='static')
        app.include_router(user_routers.user_router)
        app.include_router(replies_routers.replies_router)
        app.include_router(stats_routers.stats_router)
        app.include_router(web_home_routers.web_home_router)
        app.include_router(web_user_routers.web_user_router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

        for service in ('users_service', 'topics_service', 'replies_service', 'stats_service'):
            db_patch = patch(f'services.{service}.read_query', side_effect=self.read_query)
            db_patch.start()
            self.addCleanup(db_patch.stop)

    def read_query(self, sql, params=()):
        return self.db.execute(sql, params).fetchall()

    def test_topicsEndpointReturnsOnlyPublicTopicsForTarget(self):
        for headers in ({}, {'Authorization': 'Bearer test-owner-token'}):
            with self.subTest(headers=headers):
                response = self.client.get('/users/4/topics?user_id=5&public_only=false', headers=headers)

                self.assertEqual(200, response.status_code)
                self.assertEqual([10], [topic['id'] for topic in response.json()])
                self.assertFalse(response.json()[0]['is_private'])
                self.assertTrue(response.json()[0]['is_locked'])
                self.assertEqual(1, response.json()[0]['reply_count'])
                self.assertNotIn('Secret topic', response.text)
                self.assertNotIn('ana-private@example.com', response.text)

    def test_repliesEndpointPreservesResponseAndRejectsPrivateTopicContent(self):
        response = self.client.get('/users/4/replies?public_only=false')

        self.assertEqual(200, response.status_code)
        self.assertEqual([11, 15], [reply['reply_id'] for reply in response.json()])
        self.assertEqual({'reply_id', 'topic_id', 'author_id', 'content', 'created_at'}, set(response.json()[0]))
        self.assertNotIn('Secret reply', response.text)
        self.assertNotIn('Another author reply', response.text)

    def test_publicActivityRendersOnlyPublicContentInEveryLanguage(self):
        owner = User(user_id=4, username='ana & b/o', role_name='owner', is_blocked=False)
        for language, viewer in (('en', None), ('bg', owner), ('de', owner)):
            with self.subTest(language=language), patch.object(web_user_routers, 'get_web_current_user', return_value=viewer):
                self.client.cookies.set('language', language)
                response = self.client.get('/forum/users/activity?username=ana+%26+b%2Fo&public_only=false')
                translations = get_translations(language)

                self.assertEqual(200, response.status_code)
                self.assertIn(f'<html lang="{language}">', response.text)
                self.assertIn(f'<h2>{translations["profile"]["public_topics"]}</h2>', response.text)
                self.assertIn(f'<h2>{translations["profile"]["public_replies"]}</h2>', response.text)
                self.assertIn('<h1>ana &amp; b/o</h1>', response.text)
                self.assertIn('src="/static/images/default-avatar.png"', response.text)
                self.assertIn('href="/forum/topics/10"', response.text)
                self.assertIn('href="/forum/topics/10#reply-11"', response.text)
                self.assertIn('Reply in another public topic', response.text)
                self.assertIn('Public &lt;b&gt;topic&lt;/b&gt;', response.text)
                self.assertIn('Shared &lt;script&gt;reply&lt;/script&gt;', response.text)
                self.assertNotIn('<script>reply</script>', response.text)
                self.assertNotIn('Secret topic', response.text)
                self.assertNotIn('Secret reply', response.text)
                self.assertNotIn('Private First Name', response.text)
                self.assertNotIn('ana-private@example.com', response.text)

    def test_publicActivityShowsEmptyStates_whenThereIsNoPublicContent(self):
        response = self.client.get('/forum/users/activity?username=cal')

        self.assertEqual(200, response.status_code)
        self.assertIn('No topics found.', response.text)
        self.assertIn('No replies yet.', response.text)
        self.assertNotIn('Private-only reply', response.text)

    def test_publicActivityReturns404_whenUsernameDoesNotExist(self):
        response = self.client.get('/forum/users/activity', params={'username': "' OR 1=1 --"})

        self.assertEqual(404, response.status_code)
        self.assertIn('User not found', response.text)
        self.assertNotIn('ana-private@example.com', response.text)

    @patch('routers.web.web_home_routers.get_home_stats', return_value={'online_users': 0})
    def test_homeAndStatsUseTheSamePublicRankingForGuestsAndMembers(self, mock_stats):
        response = self.client.get('/stats/top-users')

        self.assertEqual(200, response.status_code)
        self.assertEqual([
            {'user_id': 5, 'username': 'bea', 'avatar_url': '/static/images/bea.png',
             'likes': 2, 'dislikes': 0, 'likes_ratio': 1.0},
            {'user_id': 4, 'username': 'ana & b/o', 'avatar_url': None,
             'likes': 1, 'dislikes': 0, 'likes_ratio': 1.0}
        ], response.json())

        member = User(user_id=4, username='ana & b/o', role_name='user', is_blocked=False)
        for viewer in (None, member):
            with self.subTest(viewer=viewer), patch.object(web_home_routers, 'get_web_current_user', return_value=viewer):
                response = self.client.get('/')

                self.assertEqual(200, response.status_code)
                ranking = response.text.split('class="recent-topics top-users"', 1)[1].split('</section>', 1)[0]
                self.assertIn('<h2>Top 10 Users</h2>', ranking)
                self.assertIn('href="/forum/users/activity?username=ana+%26+b%2Fo"', ranking)
                self.assertIn('src="/static/images/bea.png"', ranking)
                self.assertIn('src="/static/images/default-avatar.png"', ranking)
                self.assertIn('Like rate: 100%', ranking)
                self.assertLess(ranking.index('>bea</span>'), ranking.index('>ana &amp; b/o</span>'))
                self.assertNotIn('ana-private@example.com', ranking)
                self.assertNotIn('Secret topic', response.text)

    def test_topUsersEndpointLimitsRankingToTenUsers(self):
        for user_id in range(101, 111):
            self.db.execute('INSERT INTO users (user_id, username) VALUES (?, ?)', (user_id, f'user{user_id}'))
            self.db.execute('INSERT INTO replies VALUES (?, 10, ?, ?, ?)',
                            (user_id, user_id, 'Public reply', '2026-11-24 13:00:00'))
            self.db.execute('INSERT INTO reply_votes VALUES (?, 1)', (user_id,))

        response = self.client.get('/stats/top-users')

        self.assertEqual(200, response.status_code)
        self.assertEqual(10, len(response.json()))
        self.assertEqual('bea', response.json()[0]['username'])

    def test_profileCollapsiblesShowOwnAccessibleTopicsAndReplies(self):
        profile = UserProfile(user_id=4, username='ana & b/o', role_name='user', is_blocked=False,
                              first_name='Test', last_name='User', email='test@example.com')
        with (patch.object(web_user_routers, 'get_web_current_user', return_value=profile),
              patch.object(web_user_routers, 'get_user_profile', return_value=profile)):
            response = self.client.get('/profile')

        self.assertEqual(200, response.status_code)
        activity = response.text.split('<h2>My Activity</h2>', 1)[1].split('</section>', 1)[0]
        self.assertIn('<summary>My Topics (2)</summary>', activity)
        self.assertIn('<summary>My Replies (3)</summary>', activity)
        self.assertIn('href="/forum/topics/20#reply-12"', activity)
        self.assertIn('Secret reply', activity)
        self.assertNotIn('Private topic without access', activity)
        self.assertNotIn('Private reply without access', activity)
        self.assertNotIn('Another author reply', activity)
