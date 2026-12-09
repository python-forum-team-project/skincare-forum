import unittest
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.routing import Mount


with patch.dict('os.environ', {'JWT_SECRET': 'test-secret', 'SESSION_SECRET': 'test-session-secret'}):
    import main


class Main_Should(unittest.TestCase):

    def test_registersApiAndWebRoutes(self):
        paths = main.app.openapi()['paths']

        self.assertIn('/topics', paths)
        self.assertIn('/topics/{topic_id}/members', paths)
        self.assertIn('/users/login', paths)
        self.assertIn('/stats/home', paths)
        self.assertIn('/', paths)
        self.assertIn('/online', paths)
        self.assertIn('/profile', paths)

    def test_mountsStaticFiles(self):
        static_route = next(route for route in main.app.routes if isinstance(route, Mount) and route.name == 'static')

        self.assertEqual('/static', static_route.path)
        self.assertIsInstance(static_route.app, StaticFiles)
        self.assertEqual('static', static_route.app.directory)

    def test_configuresSessionMiddleware(self):
        middleware = next(item for item in main.app.user_middleware if item.cls is SessionMiddleware)

        self.assertEqual('test-session-secret', middleware.kwargs['secret_key'])
        self.assertEqual('lax', middleware.kwargs['same_site'])

    def test_setsSessionCookieSecurity_fromEnvironment(self):
        main_path = Path(__file__).resolve().parents[1] / 'main.py'

        for value, expected in (('TrUe', True), ('False', False)):
            with self.subTest(value=value), patch.dict('os.environ', {
                'SESSION_SECRET': 'test-session-secret', 'COOKIE_SECURE': value
            }):
                app = run_path(str(main_path))['app']
                middleware = next(item for item in app.user_middleware if item.cls is SessionMiddleware)

                self.assertEqual(expected, middleware.kwargs['https_only'])

    @patch.dict('os.environ', {'SESSION_SECRET': 'test-session-secret'})
    @patch('uvicorn.run')
    def test_startsServer_whenRunAsScript(self, mock_run):
        main_path = Path(__file__).resolve().parents[1] / 'main.py'

        run_path(str(main_path), run_name='__main__')

        mock_run.assert_called_once_with('main:app', reload=True)
