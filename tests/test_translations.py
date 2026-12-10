import re
import unittest
from html import unescape
from http.cookies import SimpleCookie
from string import Formatter
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from common import translations
from data.models.user import User

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.web import web_topic_routers, web_user_routers


class Translations_Should(unittest.TestCase):

    def test_loadsAllCatalogs_withExpectedLanguageText(self):
        catalogs = translations.load_translations()

        self.assertEqual({'en', 'bg', 'de'}, set(catalogs))
        for language, title in (('en', 'Home'), ('bg', 'Начало'), ('de', 'Startseite')):
            with self.subTest(language=language):
                self.assertEqual(title, catalogs[language]['navigation']['home'])

    def test_catalogsHaveMatchingKeysTextValuesAndPlaceholders(self):
        catalogs = translations.load_translations()
        english = catalogs['en']

        for language, catalog in catalogs.items():
            self.assertEqual(english.keys(), catalog.keys())
            for section, entries in catalog.items():
                self.assertEqual(english[section].keys(), entries.keys())
                for key, text in entries.items():
                    with self.subTest(language=language, section=section, key=key):
                        self.assertIsInstance(text, str)
                        self.assertTrue(text.strip())
                        expected = [name for _, name, _, _ in Formatter().parse(english[section][key]) if name]
                        actual = [name for _, name, _, _ in Formatter().parse(text) if name]
                        self.assertCountEqual(expected, actual)

    def test_selectsSupportedLanguage_orDefaultsToEnglish(self):
        for cookies, expected in (({}, 'en'), ({'language': 'fr'}, 'en'), ({'language': 'en'}, 'en'),
                                  ({'language': 'bg'}, 'bg'), ({'language': 'de'}, 'de')):
            with self.subTest(cookies=cookies):
                self.assertEqual(expected, translations.get_language(Mock(cookies=cookies)))

    def test_fallsBackForMissingKeysAndSections_withoutChangingEnglishCatalog(self):
        catalogs = {'en': {'navigation': {'home': 'Home', 'login': 'Login'}, 'common': {'save': 'Save'}},
                    'de': {'navigation': {'home': 'Startseite'}}}
        with patch.object(translations, 'TRANSLATIONS', catalogs):
            german = translations.get_translations('de')
            self.assertEqual({'navigation': {'home': 'Startseite', 'login': 'Login'}, 'common': {'save': 'Save'}},
                             german)
            self.assertEqual(catalogs['en'], translations.get_translations('fr'))
            german['navigation']['login'] = 'Changed'
            self.assertEqual('Login', translations.get_translations('en')['navigation']['login'])

    def test_translatesKnownMessages_andPreservesUnknownMessages(self):
        message = 'Your topic was created.'
        for language, expected in (('en', message), ('bg', 'Темата ти е създадена.'),
                                   ('de', 'Dein Thema wurde erstellt.'), ('fr', message)):
            with self.subTest(language=language):
                request = Mock(cookies={'language': language})
                self.assertEqual(expected, translations.translate_message(request, message))
                self.assertEqual('Unlisted message', translations.translate_message(request, 'Unlisted message'))

    def test_suppliesLanguageAndTranslations_toTemplates(self):
        for language in ('en', 'bg', 'de'):
            with self.subTest(language=language):
                self.assertEqual({'language': language, 't': translations.get_translations(language)},
                                 translations.translation_context(Mock(cookies={'language': language})))

    def test_releaseMessagesResolve_inEveryLanguage(self):
        messages = (
            'There is no user with that username.',
            'That user is already a member of this topic.',
            'The author always has access to their own topic.',
            'Members can only be added to private topics. Make the topic private first.',
            'That user is not a member of this topic.',
            'The member was removed.',
            'Only the author or an admin can add or remove members, and not on a locked topic.',
            'You cannot reply to this topic. It may be locked, or your account may be blocked.',
            'Only the author of the topic can choose its best reply.',
            'This reply does not exist or has been deleted.',
            'You can only edit your own replies.',
            'Only the author of a reply or an admin can delete it.',
            'You cannot vote in this topic.',
            'You cannot vote for your own reply.',
            'A vote can only be a like or a dislike.',
            'Enter the username of the person you want to add.',
            'You left the topic.',
        )
        catalogs = translations.load_translations()
        for language, catalog in catalogs.items():
            request = Mock(cookies={'language': language})
            for message in messages:
                with self.subTest(language=language, message=message):
                    self.assertIn(message, catalog['messages'])
                    translated = translations.translate_message(request, message)
                    self.assertEqual(catalog['messages'][message], translated)
                    if language == 'en':
                        self.assertEqual(message, translated)
                    else:
                        self.assertNotEqual(message, translated)

    def test_invitationTemplateUsesExactlyOneUsernamePlaceholder(self):
        key = '{username} can now see this topic.'
        cases = (('en', 'fixture_user can now see this topic.'),
                 ('bg', 'fixture_user вече има достъп до тази тема.'),
                 ('de', 'fixture_user kann dieses Thema jetzt sehen.'))
        for language, expected in cases:
            with self.subTest(language=language):
                template = translations.get_translations(language)['messages'][key]
                names = [name for _, name, _, _ in Formatter().parse(template) if name]
                self.assertEqual(['username'], names)
                self.assertEqual(expected, template.format(username='fixture_user'))


class ChangeLanguage_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.mount('/static', StaticFiles(directory='static'), name='static')
        app.include_router(web_user_routers.web_user_router)
        app.include_router(web_topic_routers.web_topic_router)
        self.client = TestClient(SessionMiddleware(app, secret_key='test-language-session'),
                                 base_url='https://testserver', follow_redirects=False)
        self.addCleanup(self.client.close)
        self.csrf = self.client.get('/login').context['csrf_token']

    def test_guestCanSelectEveryLanguage_andSeeItOnNextPages(self):
        self.assertEqual('en', self.client.get('/login').context['language'])
        for language in ('en', 'bg', 'de'):
            with self.subTest(language=language):
                response = self.client.post('/language', data={'language': language, 'return_to': '/login',
                                                              'csrf_token': self.csrf})
                self.assertEqual(303, response.status_code)
                self.assertEqual('/login', response.headers['location'])
                self.assertEqual(language, self.client.cookies.get('language'))
                for path in ('/login', '/register'):
                    page = self.client.get(path)
                    self.assertEqual(language, page.context['language'])
                    self.assertIn(f'<html lang="{language}">', page.text)
                    self.assertIn(f'value="{language}" lang="{language}" aria-pressed="true"', page.text)

    def test_setsLanguageCookie_withConfiguredSecurity(self):
        for secure in (False, True):
            with self.subTest(secure=secure), patch.object(web_user_routers, 'COOKIE_SECURE', secure):
                response = self.client.post('/language', data={'language': 'bg', 'csrf_token': self.csrf})
                self.assertEqual(303, response.status_code)
                cookie = SimpleCookie(response.headers['set-cookie'])['language']
                self.assertEqual('bg', cookie.value)
                self.assertEqual('31536000', cookie['max-age'])
                self.assertEqual('/', cookie['path'])
                self.assertEqual('lax', cookie['samesite'])
                self.assertTrue(cookie['httponly'])
                self.assertEqual(secure, bool(cookie['secure']))

    def test_signInLanguageChangeAndSignOut_preserveLanguageCookie(self):
        user = User(user_id=4, username='test_user', role_name='user', is_blocked=False)
        self.client.post('/language', data={'language': 'bg', 'csrf_token': self.csrf})
        with (patch.object(web_user_routers, 'login', return_value=(user, 'mock-password-hash')),
              patch.object(web_user_routers, 'create_token', return_value=('mock-access-token', None)),
              patch.object(web_user_routers, 'get_session_from_token', return_value=(4, 'mock-session')),
              patch.object(web_user_routers, 'delete_session') as delete):
            login = self.client.post('/login', data={'username': 'test_user', 'password': 'dummy-password',
                                                    'csrf_token': self.csrf})
            self.assertEqual(303, login.status_code)
            self.assertEqual('bg', self.client.cookies.get('language'))
            self.assertEqual('mock-access-token', self.client.cookies.get('access_token'))
            changed = self.client.post('/language', data={'language': 'de', 'csrf_token': self.csrf})
            self.assertEqual(303, changed.status_code)
            self.assertEqual('mock-access-token', self.client.cookies.get('access_token'))
            logout = self.client.post('/logout', data={'csrf_token': self.csrf})
            self.assertEqual(303, logout.status_code)
            delete.assert_called_once_with(4, 'mock-session')

        self.assertIsNone(self.client.cookies.get('access_token'))
        self.assertEqual('de', self.client.get('/login').context['language'])

    def test_rejectsUnsupportedLanguageAndMissingOrInvalidCsrf(self):
        cases = (({'language': 'fr', 'csrf_token': self.csrf}, 400, 'Unsupported language'),
                 ({'language': 'bg', 'csrf_token': 'wrong'}, 403, 'Invalid CSRF token'),
                 ({'language': 'de'}, 422, None))
        for data, status, detail in cases:
            with self.subTest(data=data):
                response = self.client.post('/language', data=data)
                self.assertEqual(status, response.status_code)
                self.assertNotIn('set-cookie', response.headers)
                if detail:
                    self.assertEqual({'detail': detail}, response.json())
        self.assertIsNone(self.client.cookies.get('language'))

    def test_returnsToRoot_forUnsafeRedirectDestinations(self):
        for destination in ('https://example.com/', '//example.com', '/\\example.com', '/bad\ndestination'):
            with self.subTest(destination=destination):
                response = self.client.post('/language', data={'language': 'de', 'return_to': destination,
                                                              'csrf_token': self.csrf})
                self.assertEqual(303, response.status_code)
                self.assertEqual('/', response.headers['location'])

    def test_topicSelectorPreservesSearchSortAndPage(self):
        with patch.object(web_topic_routers, 'get_all_topics', return_value=[]):
            destination = '/forum/topics?search=A%26B&sort=oldest&page=3'
            page = self.client.get(destination)
            value = re.search(r'name="return_to" value="([^"]+)"', page.text)
            self.assertIsNotNone(value)
            self.assertEqual(destination, unescape(value[1]))

            response = self.client.post('/language', data={'language': 'de', 'return_to': unescape(value[1]),
                                                          'csrf_token': self.csrf})

        self.assertEqual(303, response.status_code)
        self.assertEqual(destination, response.headers['location'])

    def test_resetPageSelectorReturnsToRecovery_withoutExposingToken(self):
        token = 'a' * 43
        with patch.object(web_user_routers, 'is_password_reset_token_valid', return_value=True):
            page = self.client.get('/reset-password', params={'token': token})

        self.assertEqual(200, page.status_code)
        self.assertEqual('no-referrer', page.headers['referrer-policy'])
        self.assertIn(f'name="token" value="{token}"', page.text)
        form = re.search(r'<form[^>]+action="/language"[^>]*>(.*?)</form>', page.text, re.DOTALL)
        self.assertIsNotNone(form)
        self.assertNotIn(token, form[1])
        self.assertIn('name="return_to" value="/forgot-password"', form[1])

        response = self.client.post('/language', data={'language': 'de', 'return_to': '/forgot-password',
                                                      'csrf_token': self.csrf})

        self.assertEqual(303, response.status_code)
        self.assertEqual('/forgot-password', response.headers['location'])
        self.assertNotIn(token, response.headers['set-cookie'])
        self.assertEqual('de', self.client.get('/forgot-password').context['language'])
