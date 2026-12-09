import unittest
from common import permissions
from data.models.topics import Topic
from data.models.user import User, Role
from data.models.reply import Reply



def make_user(user_id=4, role='user', is_blocked=False):
    return User(user_id=user_id, username='test_user', role_name=role, is_blocked=is_blocked)


def make_topic(topic_id=1, author_id=4, is_locked=False, is_private=False):
    return Topic(topic_id=topic_id, author_id=author_id, title='A valid topic title',
                 content='A valid topic content that is at least 32 chars',
                 is_private=is_private, is_locked=is_locked)

def make_reply(author_id=4):
    return Reply(reply_id=1, topic_id=1, author_id=author_id, content='A valid reply')

class CanCreateTopic_Should(unittest.TestCase):

    def test_returnsTrue_whenUserIsNotBlocked(self):
        user = make_user(is_blocked=False)

        self.assertTrue(permissions.can_create_topic(user))

    def test_returnsFalse_whenUserIsBlocked(self):
        user = make_user(is_blocked=True)

        self.assertFalse(permissions.can_create_topic(user))

    def test_returnsTrue_whenAdminIsNotBlocked(self):
        user = make_user(role='admin', is_blocked=False)

        self.assertTrue(permissions.can_create_topic(user))

    def test_returnsFalse_whenAdminIsBlocked(self):
        user = make_user(role='admin', is_blocked=True)

        self.assertFalse(permissions.can_create_topic(user))



class CanEditTopic_Should(unittest.TestCase):

    def test_returnsTrue_whenUserIsAuthor_andTopicIsNotLocked(self):
        user = make_user(user_id=4)
        topic = make_topic(author_id=4, is_locked=False)

        self.assertTrue(permissions.can_edit_topic(user, topic))

    def test_returnsFalse_whenTopicIsLocked(self):
        user = make_user(user_id=4)
        topic = make_topic(author_id=4, is_locked=True)

        self.assertFalse(permissions.can_edit_topic(user, topic))

    def test_returnsFalse_whenUserIsNotAuthor(self):
        user = make_user(user_id=4)
        topic = make_topic(author_id=5)

        self.assertFalse(permissions.can_edit_topic(user, topic))

    def test_returnsFalse_whenUserIsBlocked(self):
        user = make_user(user_id=4, is_blocked=True)
        topic = make_topic(author_id=4)

        self.assertFalse(permissions.can_edit_topic(user, topic))

    def test_returnsFalse_whenUserIsNone(self):
        topic = make_topic(author_id=4)

        self.assertFalse(permissions.can_edit_topic(None, topic))

    def test_returnsFalse_whenAdminIsNotAuthor(self):
        # Admins can't edit other people's topics (they can only delete them)
        user = make_user(user_id=1, role='admin')
        topic = make_topic(author_id=4)

        self.assertFalse(permissions.can_edit_topic(user, topic))

    def test_returnsTrue_whenTopicIsPrivate_andUserIsAuthor(self):
        # Privacy doesn't affect editing, only lock/author/blocked do
        user = make_user(user_id=4)
        topic = make_topic(author_id=4, is_private=True)

        self.assertTrue(permissions.can_edit_topic(user, topic))



class CanDeleteTopic_Should(unittest.TestCase):

    def test_returnsTrue_whenUserIsAuthor(self):
        user = make_user(user_id=4)
        topic = make_topic(author_id=4)

        self.assertTrue(permissions.can_delete_topic(user, topic))

    def test_returnsTrue_whenUserIsAdmin_andNotAuthor(self):
        user = make_user(user_id=1, role='admin')
        topic = make_topic(author_id=4)

        self.assertTrue(permissions.can_delete_topic(user, topic))

    def test_returnsFalse_whenUserIsNotAuthor_andNotAdmin(self):
        user = make_user(user_id=4)
        topic = make_topic(author_id=5)

        self.assertFalse(permissions.can_delete_topic(user, topic))

    def test_returnsTrue_whenTopicIsLocked_andUserIsAuthor(self):
        user = make_user(user_id=4)
        topic = make_topic(author_id=4, is_locked=True)

        self.assertTrue(permissions.can_delete_topic(user, topic))

    def test_returnsTrue_whenAdmin_andTopicIsLocked(self):
        user = make_user(user_id=1, role='admin')
        topic = make_topic(author_id=4, is_locked=True)

        self.assertTrue(permissions.can_delete_topic(user, topic))
        
class CanEditReply_Should(unittest.TestCase):

    def test_returnsTrue_whenUserIsAuthor(self):
        self.assertTrue(permissions.can_edit_reply(make_user(user_id=4), make_reply(author_id=4)))

    def test_returnsFalse_whenUserIsNotAuthor(self):
        self.assertFalse(permissions.can_edit_reply(make_user(user_id=5), make_reply(author_id=4)))

    def test_returnsFalse_whenAuthorIsBlocked(self):
        user = make_user(user_id=4, is_blocked=True)

        self.assertFalse(permissions.can_edit_reply(user, make_reply(author_id=4)))

    def test_returnsFalse_whenAdminIsNotAuthor(self):
        admin = make_user(user_id=9, role=Role.ADMIN)

        self.assertFalse(permissions.can_edit_reply(admin, make_reply(author_id=4)))

    def test_returnsFalse_whenNoUser(self):
        self.assertFalse(permissions.can_edit_reply(None, make_reply()))


class CanDeleteReply_Should(unittest.TestCase):

    def test_returnsTrue_whenUserIsAuthor(self):
        self.assertTrue(permissions.can_delete_reply(make_user(user_id=4), make_reply(author_id=4)))

    def test_returnsTrue_whenUserIsAdmin(self):
        admin = make_user(user_id=9, role=Role.ADMIN)

        self.assertTrue(permissions.can_delete_reply(admin, make_reply(author_id=4)))

    def test_returnsFalse_whenUserIsNotAuthorOrAdmin(self):
        self.assertFalse(permissions.can_delete_reply(make_user(user_id=5), make_reply(author_id=4)))

    def test_returnsFalse_whenNoUser(self):
        self.assertFalse(permissions.can_delete_reply(None, make_reply()))


class CanRemoveMember_Should(unittest.TestCase):

    def test_memberCanLeaveLockedTopic(self):
        member = make_user(user_id=5)
        topic = make_topic(author_id=4, is_locked=True)

        self.assertTrue(permissions.can_remove_member(member, topic, 5))
        self.assertFalse(permissions.can_remove_member(member, topic, 6))

    def test_onlyAdminCanRemoveAnotherMemberFromLockedTopic(self):
        author = make_user(user_id=4)
        admin = make_user(user_id=9, role=Role.ADMIN)
        topic = make_topic(author_id=4, is_locked=True)

        self.assertFalse(permissions.can_remove_member(author, topic, 5))
        self.assertTrue(permissions.can_remove_member(admin, topic, 5))


class CanChooseBestReply_Should(unittest.TestCase):

    def test_returnsTrue_forTopicAuthor(self):
        self.assertTrue(permissions.can_choose_best_reply(make_user(user_id=4), make_topic(author_id=4)))

    def test_returnsTrue_forTopicAuthor_evenWhenTopicIsLocked(self):
        self.assertTrue(permissions.can_choose_best_reply(make_user(user_id=4), make_topic(author_id=4, is_locked=True)))

    def test_returnsFalse_forOtherUser(self):
        self.assertFalse(permissions.can_choose_best_reply(make_user(user_id=7), make_topic(author_id=4)))

    def test_returnsFalse_forAdminWhoIsNotTheAuthor(self):
        self.assertFalse(permissions.can_choose_best_reply(make_user(user_id=1, role='admin'), make_topic(author_id=4)))

    def test_returnsFalse_forBlockedAuthor(self):
        self.assertFalse(permissions.can_choose_best_reply(make_user(user_id=4, is_blocked=True), make_topic(author_id=4)))

    def test_returnsFalse_forGuest(self):
        self.assertFalse(permissions.can_choose_best_reply(None, make_topic(author_id=4)))
