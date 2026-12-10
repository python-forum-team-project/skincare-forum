import unittest
from unittest.mock import patch, Mock

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from routers.api import replies_routers, stats_routers

from data.models.reply import Reply, ReplyCreate, ReplyUpdate, VoteCreate, BestReplyCreate
from data.models.topics import Topic
from data.models.user import User


def make_user(user_id=4, is_blocked=False):
    return User(user_id=user_id, username='test_user', role_name='user', is_blocked=is_blocked)


def make_reply(author_id=4):
    return Reply(reply_id=1, topic_id=1, author_id=author_id, content='A valid reply')


def set_topic(mock_service, is_private=False, is_locked=False, member_ids=None):
    topic = Mock()
    topic.is_private = is_private
    topic.is_locked = is_locked
    topic.author_id = 9
    mock_service.get_topic.return_value = topic
    mock_service.get_topic_member_ids.return_value = member_ids or []


@patch('routers.api.replies_routers.replies_service')
class RepliesRouters_Should(unittest.TestCase):

    def test_getReplies_returnsRepliesOfTopic(self, mock_service):
        set_topic(mock_service)
        mock_service.get_by_topic.return_value = [make_reply()]

        result = replies_routers.get_replies(1, None)

        self.assertEqual([make_reply()], result)
        mock_service.get_by_topic.assert_called_once_with(1)

    def test_getReplies_raises404_whenTopicIsMissing(self, mock_service):
        mock_service.get_topic.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.get_replies(1, None)

        self.assertEqual(404, ctx.exception.status_code)

    def test_getReplies_raises403_whenTopicIsPrivateAndUserNotInvited(self, mock_service):
        set_topic(mock_service, is_private=True, member_ids=[2])

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.get_replies(1, make_user(user_id=6))

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.get_by_topic.assert_not_called()

    def test_getReplies_returnsReplies_whenTopicIsPrivateAndUserInvited(self, mock_service):
        set_topic(mock_service, is_private=True, member_ids=[6])
        mock_service.get_by_topic.return_value = [make_reply()]

        result = replies_routers.get_replies(1, make_user(user_id=6))

        self.assertEqual([make_reply()], result)

    def test_createReply_setsTopicAndAuthor(self, mock_service):
        set_topic(mock_service)
        mock_service.create.return_value = make_reply()

        result = replies_routers.create_reply(1, ReplyCreate(content='Nice one'), make_user(user_id=4))

        created = mock_service.create.call_args[0][0]
        self.assertEqual(1, created.topic_id)
        self.assertEqual(4, created.author_id)
        self.assertEqual('Nice one', created.content)
        self.assertEqual(mock_service.create.return_value, result)

    def test_createReply_raises404_whenTopicIsMissing(self, mock_service):
        mock_service.get_topic.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.create_reply(1, ReplyCreate(content='Nice one'), make_user())

        self.assertEqual(404, ctx.exception.status_code)
        mock_service.create.assert_not_called()

    def test_createReply_raises403_whenTopicIsLocked(self, mock_service):
        set_topic(mock_service, is_locked=True)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.create_reply(1, ReplyCreate(content='Nice one'), make_user())

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.create.assert_not_called()

    def test_createReply_raises403_whenUserIsBlocked(self, mock_service):
        set_topic(mock_service)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.create_reply(1, ReplyCreate(content='Nice one'), make_user(is_blocked=True))

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.create.assert_not_called()

    def test_createReply_raises403_whenTopicIsPrivateAndUserNotInvited(self, mock_service):
        set_topic(mock_service, is_private=True, member_ids=[2])

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.create_reply(1, ReplyCreate(content='Nice one'), make_user(user_id=6))

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.create.assert_not_called()

    def test_createReply_createsReply_whenTopicIsPrivateAndUserInvited(self, mock_service):
        set_topic(mock_service, is_private=True, member_ids=[6])
        mock_service.create.return_value = make_reply()

        result = replies_routers.create_reply(1, ReplyCreate(content='Nice one'), make_user(user_id=6))

        mock_service.create.assert_called_once()
        self.assertEqual(mock_service.create.return_value, result)

    def test_updateReply_updatesReply_whenUserIsAuthor(self, mock_service):
        set_topic(mock_service)
        mock_service.get_by_id.return_value = make_reply(author_id=4)
        mock_service.update.return_value = make_reply()

        result = replies_routers.update_reply(1, ReplyUpdate(content='Edited text'), make_user(user_id=4))

        mock_service.update.assert_called_once_with(1, 'Edited text')
        self.assertEqual(mock_service.update.return_value, result)

    def test_updateReply_raises403_whenUserIsNotAuthor(self, mock_service):
        mock_service.get_by_id.return_value = make_reply(author_id=4)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.update_reply(1, ReplyUpdate(content='Edited text'), make_user(user_id=5))

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.update.assert_not_called()

    def test_updateReply_raises404_whenReplyIsMissing(self, mock_service):
        mock_service.get_by_id.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.update_reply(1, ReplyUpdate(content='Edited text'), make_user())

        self.assertEqual(404, ctx.exception.status_code)

    @patch('routers.api.replies_routers.votes_service')
    def test_voteReply_savesVoteAndReturnsCounts(self, mock_votes, mock_service):
        mock_service.get_by_id.return_value = make_reply()
        set_topic(mock_service)
        mock_votes.count_votes.return_value = {'likes': 1, 'dislikes': 0}

        result = replies_routers.vote_reply(1, VoteCreate(vote=1), make_user(user_id=5))

        mock_votes.vote.assert_called_once_with(5, 1, 1)
        self.assertEqual({'likes': 1, 'dislikes': 0}, result)

    @patch('routers.api.replies_routers.votes_service')
    def test_voteReply_raises403_whenVotingOnOwnReply(self, mock_votes, mock_service):
        mock_service.get_by_id.return_value = make_reply(author_id=4)
        set_topic(mock_service)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.vote_reply(1, VoteCreate(vote=1), make_user(user_id=4))

        self.assertEqual(403, ctx.exception.status_code)
        mock_votes.vote.assert_not_called()

    @patch('routers.api.replies_routers.votes_service')
    def test_voteReply_raises403_whenTopicIsPrivateAndUserNotInvited(self, mock_votes, mock_service):
        mock_service.get_by_id.return_value = make_reply(author_id=4)
        set_topic(mock_service, is_private=True, member_ids=[2])

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.vote_reply(1, VoteCreate(vote=1), make_user(user_id=6))

        self.assertEqual(403, ctx.exception.status_code)
        mock_votes.vote.assert_not_called()

    @patch('routers.api.replies_routers.votes_service')
    def test_deleteVote_removesVote_whenVoteExists(self, mock_votes, mock_service):
        mock_service.get_by_id.return_value = make_reply()
        mock_votes.get_vote.return_value = object()

        replies_routers.delete_vote(1, make_user(user_id=4))

        mock_votes.remove_vote.assert_called_once_with(4, 1)

    @patch('routers.api.replies_routers.votes_service')
    def test_deleteVote_raises404_whenNoVote(self, mock_votes, mock_service):
        mock_service.get_by_id.return_value = make_reply()
        mock_votes.get_vote.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.delete_vote(1, make_user())

        self.assertEqual(404, ctx.exception.status_code)
        mock_votes.remove_vote.assert_not_called()
        
    def test_getUserReplies_returnsRepliesOfUser(self, mock_service):
        mock_service.get_public_by_author.return_value = [make_reply(author_id=4)]

        result = replies_routers.get_user_replies(4)

        self.assertEqual([make_reply(author_id=4)], result)
        mock_service.get_public_by_author.assert_called_once_with(4)
        
        
    def test_getBestReply_returnsBestReply(self, mock_service):
        set_topic(mock_service)
        mock_service.get_best_reply.return_value = make_reply()
        result = replies_routers.get_best_reply(1,None)
        self.assertEqual(make_reply(), result)
        
    def test_getBestReply_raises404_whenNoBestReply(self, mock_service):
        set_topic(mock_service)
        mock_service.get_best_reply.return_value = None
        with self.assertRaises(HTTPException) as ctx:
            replies_routers.get_best_reply(1,None)
        self.assertEqual(404, ctx.exception.status_code)

    def test_getBestReply_raises404_whenTopicIsMissing(self, mock_service):
        mock_service.get_topic.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.get_best_reply(1, None)

        self.assertEqual(404, ctx.exception.status_code)
        
    def test_getBestReply_raises403_whenPrivateAndNotInvited(self, mock_service):
        set_topic(mock_service, is_private=True, member_ids=[2])

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.get_best_reply(1, make_user(user_id=6))

        self.assertEqual(403, ctx.exception.status_code)
        
    def test_setBestReply_setsBestReply_whenUserIsAuthor(self, mock_service):
        set_topic(mock_service)
        mock_service.belongs_to_topic.return_value = True
        mock_service.get_best_reply.return_value = make_reply()
        body = BestReplyCreate(reply_id=1)

        result = replies_routers.set_best_reply(1, body, make_user(user_id=9))

        mock_service.set_best_reply.assert_called_once_with(1, 1)
        self.assertEqual(make_reply(), result)
        
    def test_setBestReply_raises403_whenUserIsNotAuthor(self, mock_service):
        set_topic(mock_service)
        body = BestReplyCreate(reply_id=1)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.set_best_reply(1, body, make_user(user_id=4))

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.set_best_reply.assert_not_called()
        
    def test_setBestReply_raises403_whenAuthorIsBlocked(self, mock_service):
        set_topic(mock_service)
        body = BestReplyCreate(reply_id=1)
        author = make_user(user_id=9, is_blocked=True)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.set_best_reply(1, body, author)

        self.assertEqual(403, ctx.exception.status_code)
        
    def test_setBestReply_raises400_whenReplyIsNotInTopic(self, mock_service):
        set_topic(mock_service)
        mock_service.belongs_to_topic.return_value = False
        body = BestReplyCreate(reply_id=7)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.set_best_reply(1, body, make_user(user_id=9))

        self.assertEqual(400, ctx.exception.status_code)
        mock_service.set_best_reply.assert_not_called()
        
    def test_setBestReply_raises404_whenTopicIsMissing(self, mock_service):
        mock_service.get_topic.return_value = None
        body = BestReplyCreate(reply_id=1)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.set_best_reply(1, body, make_user(user_id=9))

        self.assertEqual(404, ctx.exception.status_code)
        
    def test_deleteBestReply_removesBestReply_whenUserIsAuthor(self, mock_service):
        set_topic(mock_service)
        mock_service.get_best_reply.return_value = make_reply()

        replies_routers.delete_best_reply(1, make_user(user_id=9))

        mock_service.remove_best_reply.assert_called_once_with(1)
        
    def test_deleteBestReply_raises403_whenUserIsNotAuthor(self, mock_service):
        set_topic(mock_service)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.delete_best_reply(1, make_user(user_id=4))

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.remove_best_reply.assert_not_called()
        
    def test_deleteBestReply_raises404_whenNoBestReply(self, mock_service):
        set_topic(mock_service)
        mock_service.get_best_reply.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.delete_best_reply(1, make_user(user_id=9))

        self.assertEqual(404, ctx.exception.status_code)
        
    def test_deleteBestReply_raises404_whenTopicIsMissing(self, mock_service):
        mock_service.get_topic.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.delete_best_reply(1, make_user(user_id=9))

        self.assertEqual(404, ctx.exception.status_code)


class ReplyMutationHttp_Should(unittest.TestCase):

    def setUp(self):
        app = FastAPI()
        app.include_router(replies_routers.replies_router)
        self.client = TestClient(app, headers={'Authorization': 'Bearer fixture-token'})
        self.addCleanup(self.client.close)
        self.user = self.enterContext(patch('common.auth.resolve_user', return_value=make_user()))
        self.reply = make_reply()
        self.topic = Topic(topic_id=1, author_id=9, title='Fixture topic', content='Fixture discussion',
                           is_private=False, is_locked=False)
        service = replies_routers.replies_service
        self.enterContext(patch.object(service, 'get_by_id', return_value=self.reply))
        self.enterContext(patch.object(service, 'get_topic', return_value=self.topic))
        self.members = self.enterContext(patch.object(service, 'get_topic_member_ids', return_value=[]))
        self.update = self.enterContext(patch.object(service, 'update', return_value=self.reply))
        self.delete = self.enterContext(patch.object(service, 'delete'))
        self.create = self.enterContext(patch.object(service, 'create'))

    def test_authorCanEditOwnPublicReply(self):
        response = self.client.put('/replies/1', json={'content': 'Updated fixture reply'})

        self.assertEqual(200, response.status_code)
        self.assertEqual(1, response.json()['reply_id'])
        self.update.assert_called_once_with(1, 'Updated fixture reply')

    def test_currentPrivateMemberCanEditOwnReply(self):
        self.topic.is_private = True
        self.members.return_value = [4]

        response = self.client.put('/replies/1', json={'content': 'Updated fixture reply'})

        self.assertEqual(200, response.status_code)
        self.update.assert_called_once_with(1, 'Updated fixture reply')

    def test_formerPrivateMemberCannotEditOwnReply(self):
        self.topic.is_private = True

        response = self.client.put('/replies/1', json={'content': 'Updated fixture reply'})

        self.assertEqual(403, response.status_code)
        self.update.assert_not_called()

    def test_formerPrivateMemberCannotDeleteOwnReply(self):
        self.topic.is_private = True

        response = self.client.delete('/replies/1')

        self.assertEqual(403, response.status_code)
        self.delete.assert_not_called()

    def test_nonAuthorCannotEditOrDeletePublicReply(self):
        self.user.return_value = make_user(user_id=6)

        edited = self.client.put('/replies/1', json={'content': 'Updated fixture reply'})
        deleted = self.client.delete('/replies/1')

        self.assertEqual(403, edited.status_code)
        self.assertEqual(403, deleted.status_code)
        self.update.assert_not_called()
        self.delete.assert_not_called()

    def test_ownerCanDeleteAnotherUsersReply_inPrivateTopic(self):
        self.topic.is_private = True
        self.user.return_value = make_user(user_id=6).model_copy(update={'role_name': 'owner'})

        response = self.client.delete('/replies/1')

        self.assertEqual(204, response.status_code)
        self.assertEqual(b'', response.content)
        self.delete.assert_called_once_with(1)

    def test_lockedTopicBlocksNewReplies_butAllowsAuthorToMaintainExistingReply(self):
        self.topic.is_locked = True

        created = self.client.post('/topics/1/replies', json={'content': 'New fixture reply'})
        edited = self.client.put('/replies/1', json={'content': 'Updated fixture reply'})
        deleted = self.client.delete('/replies/1')

        self.assertEqual(403, created.status_code)
        self.create.assert_not_called()
        self.assertEqual(200, edited.status_code)
        self.update.assert_called_once_with(1, 'Updated fixture reply')
        self.assertEqual(204, deleted.status_code)
        self.delete.assert_called_once_with(1)


@patch('routers.api.replies_routers.replies_service')
class ReplyVisibility_Should(unittest.TestCase):

    def test_deletesOwnReply(self, mock_service):
        set_topic(mock_service)
        mock_service.get_by_id.return_value = make_reply()

        replies_routers.delete_reply(1, make_user())

        mock_service.delete.assert_called_once_with(1)

    def test_rejectsDeletionOfAnotherUsersReply(self, mock_service):
        mock_service.get_by_id.return_value = make_reply()

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.delete_reply(1, make_user(user_id=6))

        self.assertEqual(403, ctx.exception.status_code)
        mock_service.delete.assert_not_called()

    @patch('routers.api.replies_routers.votes_service')
    def test_countsVotesForInvitedMemberOfPrivateTopic(self, mock_votes, mock_service):
        mock_service.get_by_id.return_value = make_reply()
        set_topic(mock_service, is_private=True, member_ids=[6])
        mock_votes.count_votes.return_value = {'likes': 2, 'dislikes': 1}

        self.assertEqual({'likes': 2, 'dislikes': 1}, replies_routers.get_votes(1, make_user(user_id=6)))
        mock_votes.count_votes.assert_called_once_with(1)

    @patch('routers.api.replies_routers.votes_service')
    def test_hidesPrivateTopicVotesFromNonMember(self, mock_votes, mock_service):
        mock_service.get_by_id.return_value = make_reply()
        set_topic(mock_service, is_private=True)

        with self.assertRaises(HTTPException) as ctx:
            replies_routers.get_votes(1, make_user(user_id=6))

        self.assertEqual(403, ctx.exception.status_code)
        mock_votes.count_votes.assert_not_called()


@patch('routers.api.stats_routers.stats_service')
class StatsRouters_Should(unittest.TestCase):

    def test_homeStats_returnsServiceResult(self, mock_service):
        mock_service.get_home_stats.return_value = {'users': 1}

        self.assertEqual({'users': 1}, stats_routers.home_stats())

    def test_recentTopics_returnsServiceResult(self, mock_service):
        mock_service.get_recent_topics.return_value = [{'topic_id': 1}]

        self.assertEqual([{'topic_id': 1}], stats_routers.recent_topics())

    def test_topTopics_returnsServiceResult(self, mock_service):
        mock_service.get_topics_by_replies.return_value = [{'topic_id': 2}]

        self.assertEqual([{'topic_id': 2}], stats_routers.top_topics())
        
    def test_topUsers_returnsServiceResult(self, mock_service):
        mock_service.get_top_users.return_value = [{'user_id': 5}]

        self.assertEqual([{'user_id': 5}], stats_routers.top_users())
        
