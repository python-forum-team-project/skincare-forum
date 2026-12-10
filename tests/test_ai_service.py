import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from groq import APIConnectionError, APIError, APITimeoutError, RateLimitError
from httpx import Request, Response

from common import errors
from common.translations import get_translations
from data.models.topics import TopicReply, TopicResponse
from data.models.user import Role, User
from services import ai_service


@patch('services.ai_service.GROQ_API_KEY', 'test-api-key')
@patch('services.ai_service.Groq')
class GenerateTopicSummary_Should(unittest.TestCase):

    @patch('services.ai_service.GROQ_MODEL', 'test-model')
    def test_returnsSummary_andPassesDiscussionAndSettings_toGroq(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create
        complete.return_value = Mock(choices=[Mock(finish_reason='stop',
                                                   message=Mock(content='  Members compared cleansers.  '))])

        result = ai_service.generate_topic_summary('  Which cleanser do you use?  ')
        translations = get_translations('en')['ai']
        prompt = translations['summary_prompt'].format(language_name=translations['language_name'])

        self.assertEqual(('Members compared cleansers.', None), result)
        mock_groq.assert_called_once_with(api_key='test-api-key', timeout=15.0, max_retries=0)
        complete.assert_called_once_with(model='test-model',
                                         messages=[{'role': 'system', 'content': prompt},
                                                   {'role': 'user', 'content': 'Which cleanser do you use?'}],
                                         reasoning_effort='low', max_completion_tokens=1024, temperature=0.2)

    def test_returnsUnavailable_whenApiKeyIsMissing(self, mock_groq):
        with patch.object(ai_service, 'GROQ_API_KEY', None):
            self.assertEqual((None, errors.AI_UNAVAILABLE),
                             ai_service.generate_topic_summary('A fictional discussion.'))

        mock_groq.assert_not_called()

    def test_usesLocalizedSystemPrompt_withoutChangingMixedLanguageDiscussion(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create
        complete.return_value = Mock(choices=[Mock(finish_reason='stop', message=Mock(content='Mock summary.'))])
        discussion = 'I use sunscreen.\nПолзвам крем.\nIch bevorzuge ein Gel.'
        cases = (('en', 'in English'), ('bg', 'на български език'), ('de', 'auf Deutsch'),
                 ('unsupported', 'in English'))

        for language, instruction in cases:
            with self.subTest(language=language):
                self.assertEqual(('Mock summary.', None), ai_service.generate_topic_summary(discussion, language))
                complete.assert_called_once()
                messages = complete.call_args.kwargs['messages']
                locale = get_translations(language)['ai']
                self.assertEqual({'role': 'system', 'content': locale['summary_prompt'].format(
                    language_name=locale['language_name'])}, messages[0])
                self.assertIn(instruction, messages[0]['content'])
                self.assertEqual({'role': 'user', 'content': discussion}, messages[1])
                mock_groq.assert_called_once()
                mock_groq.reset_mock()

    def test_returnsEmptyDiscussion_whenContentIsBlank(self, mock_groq):
        for discussion in ('', '  \n\t'):
            with self.subTest(discussion=discussion):
                self.assertEqual((None, errors.AI_EMPTY_DISCUSSION),
                                 ai_service.generate_topic_summary(discussion))

        mock_groq.assert_not_called()

    def test_rejectsDiscussion_aboveMaximumLength(self, mock_groq):
        self.assertEqual((None, errors.AI_DISCUSSION_TOO_LONG),
                         ai_service.generate_topic_summary('x' * 12001))
        mock_groq.assert_not_called()

    def test_acceptsDiscussion_atMaximumLength(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create
        complete.return_value = Mock(choices=[Mock(finish_reason='stop', message=Mock(content='Test summary.'))])
        discussion = 'x' * 12000

        self.assertEqual(('Test summary.', None), ai_service.generate_topic_summary(discussion))
        complete.assert_called_once()
        self.assertEqual(discussion, complete.call_args.kwargs['messages'][1]['content'])

    def test_returnsSummaryFailed_whenResponseHasNoChoices(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create
        complete.return_value = Mock(choices=[])

        self.assertEqual((None, errors.AI_SUMMARY_FAILED),
                         ai_service.generate_topic_summary('A fictional discussion.'))

    def test_returnsSummaryFailed_whenGeneratedTextIsBlank(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create

        for summary in (None, '', '  \n\t'):
            with self.subTest(summary=summary):
                complete.return_value = Mock(choices=[Mock(finish_reason='stop', message=Mock(content=summary))])

                self.assertEqual((None, errors.AI_SUMMARY_FAILED),
                                 ai_service.generate_topic_summary('A fictional discussion.'))

    def test_returnsSummaryFailed_whenCompletionDoesNotFinishNormally(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create
        complete.return_value = Mock(choices=[Mock(finish_reason='length', message=Mock(content='Partial summary'))])

        self.assertEqual((None, errors.AI_SUMMARY_FAILED),
                         ai_service.generate_topic_summary('A fictional discussion.'))

    def test_returnsRateLimitError_whenGroqRejectsRequest(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create
        request = Request('POST', 'https://example.test')
        complete.side_effect = RateLimitError('Limit reached', response=Response(429, request=request), body=None)

        self.assertEqual((None, errors.AI_RATE_LIMIT_REACHED),
                         ai_service.generate_topic_summary('A fictional discussion.'))

    def test_returnsUnavailable_whenGroqRaisesApiError(self, mock_groq):
        complete = mock_groq.return_value.__enter__.return_value.chat.completions.create
        request = Request('POST', 'https://example.test')
        cases = (APIConnectionError(request=request), APITimeoutError(request),
                 APIError('Provider error', request, body=None))

        for error in cases:
            with self.subTest(error=type(error).__name__):
                complete.side_effect = error

                with self.assertLogs(level='WARNING') as logs:
                    self.assertEqual((None, errors.AI_UNAVAILABLE),
                                     ai_service.generate_topic_summary('A fictional discussion.'))

                self.assertEqual(['Could not generate AI topic summary'],
                                 [record.getMessage() for record in logs.records])


@patch('services.ai_service.get_topic_by_id')
class PrepareTopicDiscussion_Should(unittest.TestCase):

    def setUp(self):
        self.user = User(user_id=4101, username='test_viewer', role_name=Role.USER, is_blocked=False)
        created_at = datetime(2026, 1, 12)
        first = TopicReply(reply_id=8, topic_id=7, author_id=4201, author='test_writer',
                           content='I use a gentle cleanser.', created_at=created_at)
        second = TopicReply(reply_id=3, topic_id=7, author_id=4202, author='test_reader',
                            content='I use a fragrance-free cleanser.', created_at=created_at)
        self.topic = TopicResponse(id=7, author='test_author', title='Choosing a cleanser',
                                   content='Which cleanser do you prefer?', created_at=created_at,
                                   is_private=False, is_locked=False, replies=[first, second])

    def test_includesOnlyDiscussionContent_inReplyOrder_forAllRoles(self, mock_topic):
        mock_topic.return_value = self.topic
        expected = ('Topic: Choosing a cleanser\n\nContent: Which cleanser do you prefer?'
                    '\n\nReply 1: I use a gentle cleanser.\n\nReply 2: I use a fragrance-free cleanser.')

        for role in (Role.USER, Role.MODERATOR, Role.ADMIN, Role.OWNER):
            with self.subTest(role=role):
                user = self.user.model_copy(update={'role_name': role})

                self.assertEqual((expected, None), ai_service.prepare_topic_discussion(7, user))
                mock_topic.assert_called_once_with(7, user)
                mock_topic.reset_mock()

    def test_includesAllReplies_whenDiscussionHasMoreThanTwo(self, mock_topic):
        third = self.topic.replies[0].model_copy(update={'reply_id': 9, 'content': 'I rinse with water.'})
        self.topic.replies.append(third)
        mock_topic.return_value = self.topic

        discussion, error = ai_service.prepare_topic_discussion(7, self.user)

        self.assertIsNone(error)
        self.assertTrue(discussion.endswith('\n\nReply 3: I rinse with water.'))

    def test_deniesAccess_forGuestOrBlockedUser(self, mock_topic):
        for user in (None, self.user.model_copy(update={'is_blocked': True})):
            with self.subTest(user=user):
                self.assertEqual((None, errors.AI_ACCESS_DENIED), ai_service.prepare_topic_discussion(7, user))

        mock_topic.assert_not_called()

    def test_returnsNotFound_whenTopicDoesNotExist(self, mock_topic):
        mock_topic.return_value = errors.TOPIC_NOT_FOUND

        self.assertEqual((None, errors.TOPIC_NOT_FOUND), ai_service.prepare_topic_discussion(7, self.user))

    def test_rejectsPrivateTopic_evenWhenUserCanViewIt(self, mock_topic):
        mock_topic.return_value = self.topic.model_copy(update={'is_private': True})

        self.assertEqual((None, errors.AI_PRIVATE_TOPIC), ai_service.prepare_topic_discussion(7, self.user))

    def test_rejectsTopic_withFewerThanTwoReplies(self, mock_topic):
        for reply_count in (0, 1):
            with self.subTest(reply_count=reply_count):
                mock_topic.return_value = self.topic.model_copy(update={'replies': self.topic.replies[:reply_count]})

                self.assertEqual((None, errors.AI_NOT_ENOUGH_REPLIES),
                                 ai_service.prepare_topic_discussion(7, self.user))

    def test_rejectsDiscussion_whenCombinedContentIsTooLong(self, mock_topic):
        self.topic.content = 'x' * 8192
        self.topic.replies[0].content = 'y' * 4096
        mock_topic.return_value = self.topic

        self.assertEqual((None, errors.AI_DISCUSSION_TOO_LONG), ai_service.prepare_topic_discussion(7, self.user))


@patch('services.ai_service.get_topic_by_id')
@patch('services.ai_service.generate_topic_summary')
@patch('services.ai_service.prepare_topic_discussion')
class SummarizeTopic_Should(unittest.TestCase):

    def setUp(self):
        self.user = User(user_id=4, username='test_viewer', role_name=Role.USER, is_blocked=False)
        self.discussion = 'Topic: Choosing a cleanser'
        self.topic = TopicResponse(id=7, author='test_viewer', title='Choosing a cleanser',
                                   content='Fictional discussion.', created_at=datetime(2026, 1, 12),
                                   is_private=False, is_locked=False)

    def test_returnsGenerationResult_afterPreparingDiscussion(self, mock_prepare, mock_generate, mock_topic):
        mock_prepare.return_value = self.discussion, None
        mock_topic.return_value = self.topic
        cases = (('Members compared cleansers.', None), (None, errors.AI_UNAVAILABLE),
                 (None, errors.AI_RATE_LIMIT_REACHED), (None, errors.AI_SUMMARY_FAILED))

        for result in cases:
            with self.subTest(result=result):
                mock_generate.return_value = result

                self.assertEqual(result, ai_service.summarize_topic(7, self.user))
                mock_prepare.assert_called_once_with(7, self.user)
                mock_generate.assert_called_once_with(self.discussion, language='en')
                if result[1] is None:
                    mock_topic.assert_called_once_with(7, self.user)
                else:
                    mock_topic.assert_not_called()
                mock_prepare.reset_mock()
                mock_generate.reset_mock()
                mock_topic.reset_mock()

    def test_discardsSummary_whenTopicIsDeletedOrMadePrivate(self, mock_prepare, mock_generate, mock_topic):
        mock_prepare.return_value = self.discussion, None
        mock_generate.return_value = 'Members compared cleansers.', None
        cases = (
            (errors.TOPIC_NOT_FOUND, errors.TOPIC_NOT_FOUND),
            (self.topic.model_copy(update={'is_private': True}), errors.AI_PRIVATE_TOPIC),
        )

        for topic, error in cases:
            with self.subTest(error=error):
                mock_topic.return_value = topic

                self.assertEqual((None, error), ai_service.summarize_topic(7, self.user))
                mock_prepare.assert_called_once_with(7, self.user)
                mock_generate.assert_called_once_with(self.discussion, language='en')
                mock_topic.assert_called_once_with(7, self.user)
                mock_prepare.reset_mock()
                mock_generate.reset_mock()
                mock_topic.reset_mock()

    def test_returnsPreparationError_withoutGeneratingSummary(self, mock_prepare, mock_generate, mock_topic):
        mock_prepare.return_value = None, errors.AI_ACCESS_DENIED

        self.assertEqual((None, errors.AI_ACCESS_DENIED), ai_service.summarize_topic(7, None))
        mock_generate.assert_not_called()
        mock_topic.assert_not_called()

    def test_passesRequestedLanguage_toGeneration(self, mock_prepare, mock_generate, mock_topic):
        mock_prepare.return_value = self.discussion, None
        mock_generate.return_value = 'Mock summary.', None
        mock_topic.return_value = self.topic

        self.assertEqual(('Mock summary.', None), ai_service.summarize_topic(7, self.user, language='bg'))

        mock_generate.assert_called_once_with(self.discussion, language='bg')
        mock_topic.assert_called_once_with(7, self.user)

    def test_returnsEmptyDiscussion_whenPreparationReturnsNoText(self, mock_prepare, mock_generate, mock_topic):
        mock_prepare.return_value = None, None

        self.assertEqual((None, errors.AI_EMPTY_DISCUSSION), ai_service.summarize_topic(7, self.user))
        mock_generate.assert_not_called()
        mock_topic.assert_not_called()
