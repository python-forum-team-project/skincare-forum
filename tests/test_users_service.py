import unittest
from unittest.mock import patch
from mariadb import Error, IntegrityError

with patch.dict('os.environ', {'JWT_SECRET': 'test-secret'}):
    from services import users_service
from data.models.user import User, UserProfile, UserUpdate, LoginData, PasswordUpdate


USER_ROW = (4, 'test_user', 'user', False)
PROFILE_ROW = (*USER_ROW, 'Test', 'User', 'test@example.com', True)


def make_user(user_id=4, role='user', is_blocked=False):
    return User(user_id=user_id, username='test_user', role_name=role, is_blocked=is_blocked)


@patch('services.users_service.read_query')
class GetUser_Should(unittest.TestCase):

    def test_returnsUser_whenIdExists(self, mock_read):
        mock_read.return_value = [USER_ROW]

        result = users_service.get_user_by_id(4)

        self.assertEqual(User.from_query_result(*USER_ROW), result)
        self.assertEqual((4,), mock_read.call_args[0][1])

    def test_returnsNone_whenIdDoesNotExist(self, mock_read):
        mock_read.return_value = []

        self.assertIsNone(users_service.get_user_by_id(99))

    def test_returnsUser_whenUsernameExists(self, mock_read):
        mock_read.return_value = [USER_ROW]

        result = users_service.get_user_by_username('test_user')

        self.assertEqual(User.from_query_result(*USER_ROW), result)
        self.assertEqual(('test_user',), mock_read.call_args[0][1])

    def test_returnsNone_whenUsernameDoesNotExist(self, mock_read):
        mock_read.return_value = []

        self.assertIsNone(users_service.get_user_by_username('unknown'))

    def test_returnsProfile_whenUserExists(self, mock_read):
        mock_read.return_value = [(*PROFILE_ROW, None)]

        result = users_service.get_user_profile(make_user())

        self.assertEqual(UserProfile.from_query_result(*PROFILE_ROW), result)
        self.assertEqual((4,), mock_read.call_args[0][1])

    def test_returnsProfileWithAvatarUrl_whenUserHasAvatar(self, mock_read):
        avatar_url = 'https://res.cloudinary.com/test/image/upload/avatar-4.jpg'
        mock_read.return_value = [(*PROFILE_ROW, avatar_url)]

        result = users_service.get_user_profile(make_user())

        self.assertEqual(UserProfile.from_query_result(*PROFILE_ROW, avatar_url), result)
        self.assertIn('u.avatar_url', mock_read.call_args.args[0])

    def test_returnsNone_whenProfileDoesNotExist(self, mock_read):
        mock_read.return_value = []

        self.assertIsNone(users_service.get_user_profile(make_user()))


@patch('services.users_service.verify_password')
@patch('services.users_service.read_query')
class Login_Should(unittest.TestCase):

    def test_returnsUser_whenCredentialsAreValid(self, mock_read, mock_verify):
        mock_read.return_value = [(*USER_ROW, 'hashed-password')]
        mock_verify.return_value = True

        result = users_service.login(LoginData(username='test_user', password='password123'))

        self.assertEqual((make_user(), 'hashed-password'), result)
        mock_verify.assert_called_once_with('password123', 'hashed-password')
        self.assertEqual(('test_user',), mock_read.call_args[0][1])

    def test_returnsNone_whenUsernameDoesNotExist(self, mock_read, mock_verify):
        mock_read.return_value = []

        result = users_service.login(LoginData(username='unknown', password='password123'))

        self.assertIsNone(result)
        mock_verify.assert_not_called()

    def test_returnsNone_whenPasswordIsWrong(self, mock_read, mock_verify):
        mock_read.return_value = [(*USER_ROW, 'hashed-password')]
        mock_verify.return_value = False

        self.assertIsNone(users_service.login(LoginData(username='test_user', password='wrong')))

    def test_returnsNone_whenUserIsBlocked(self, mock_read, mock_verify):
        mock_read.return_value = [(4, 'test_user', 'user', True, 'hashed-password')]

        result = users_service.login(LoginData(username='test_user', password='password123'))

        self.assertIsNone(result)
        mock_verify.assert_not_called()

    def test_returnsOwner_whenCredentialsAreValid(self, mock_read, mock_verify):
        mock_read.return_value = [(4, 'test_user', 'owner', False, 'hashed-password')]
        mock_verify.return_value = True

        result = users_service.login(LoginData(username='test_user', password='password123'))

        self.assertEqual((make_user(role='owner'), 'hashed-password'), result)
        mock_verify.assert_called_once_with('password123', 'hashed-password')

    def test_returnsNone_whenOwnerIsDeleted(self, mock_read, mock_verify):
        mock_read.return_value = [(4, 'deleted4', 'owner', True, 'deleted password')]

        result = users_service.login(LoginData(username='deleted4', password='password123'))

        self.assertIsNone(result)
        mock_verify.assert_not_called()


@patch('services.users_service._get_connection')
@patch('services.users_service.get_user_by_id')
class UpdateUserProfile_Should(unittest.TestCase):

    def test_rollsBack_whenUserDisappearsBeforeTheUpdate(self, mock_get, mock_connection):
        mock_get.return_value = make_user()
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = None

        self.assertIsNone(users_service.update_user_profile(make_user(), UserUpdate(first_name='New')))
        cursor.execute.assert_called_once()
        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()

    def test_rollsBack_whenCommitFails(self, mock_get, mock_connection):
        mock_get.return_value = make_user()
        conn = mock_connection.return_value.__enter__.return_value
        conn.cursor.return_value.fetchone.return_value = ('test@example.com',)
        conn.commit.side_effect = Error('Commit failed')

        with self.assertRaises(Error):
            users_service.update_user_profile(make_user(), UserUpdate(first_name='New'))

        conn.rollback.assert_called_once_with()

    def test_returnsNone_whenUserDoesNotExist(self, mock_get, mock_connection):
        mock_get.return_value = None

        result = users_service.update_user_profile(make_user(), UserUpdate(first_name='New'))

        self.assertIsNone(result)
        mock_connection.assert_not_called()

    def test_returnsTrue_withoutQuery_whenNoFieldsAreChanged(self, mock_get, mock_connection):
        mock_get.return_value = make_user()

        self.assertTrue(users_service.update_user_profile(make_user(), UserUpdate()))
        mock_connection.assert_not_called()

    def test_updatesOnlyProvidedFields(self, mock_get, mock_connection):
        mock_get.return_value = make_user()

        cursor = mock_connection.return_value.__enter__.return_value.cursor.return_value
        cursor.fetchone.return_value = ('old@example.com',)

        result = users_service.update_user_profile(make_user(), UserUpdate(first_name='New'))

        self.assertTrue(result)
        self.assertEqual(2, cursor.execute.call_count)
        self.assertEqual(('New', 4), cursor.execute.call_args_list[1].args[1])
        sql = cursor.execute.call_args_list[1].args[0]
        self.assertIn('first_name = ?', sql)
        self.assertNotIn('last_name =', sql)
        self.assertNotIn('username =', sql)

    def test_updatesAllEditableFields(self, mock_get, mock_connection):
        mock_get.return_value = make_user()
        data = UserUpdate(first_name='New', last_name='Name', email='new@example.com')

        cursor = mock_connection.return_value.__enter__.return_value.cursor.return_value
        cursor.fetchone.return_value = ('old@example.com',)

        self.assertTrue(users_service.update_user_profile(make_user(), data))
        self.assertIn('DELETE FROM password_reset_tokens', cursor.execute.call_args.args[0])
        self.assertEqual(('New', 'Name', 'new@example.com', 'new@example.com', 4), cursor.execute.call_args_list[1].args[1])
        self.assertIn('is_email_verified = IF(BINARY email = BINARY ?, is_email_verified, FALSE)',
                      cursor.execute.call_args_list[1].args[0])

    def test_returnsFalse_whenEmailAlreadyExists(self, mock_get, mock_connection):
        mock_get.return_value = make_user()
        error = IntegrityError('Duplicate email')
        error.errno = 1062
        cursor = mock_connection.return_value.__enter__.return_value.cursor.return_value
        cursor.fetchone.return_value = ('old@example.com',)
        cursor.execute.side_effect = [None, error]

        self.assertFalse(users_service.update_user_profile(make_user(), UserUpdate(email='used@example.com')))

    def test_raisesError_whenDatabaseErrorIsNotDuplicate(self, mock_get, mock_connection):
        mock_get.return_value = make_user()
        error = IntegrityError('Foreign key error')
        error.errno = 1452
        cursor = mock_connection.return_value.__enter__.return_value.cursor.return_value
        cursor.fetchone.return_value = ('old@example.com',)
        cursor.execute.side_effect = [None, error]

        with self.assertRaises(IntegrityError):
            users_service.update_user_profile(make_user(), UserUpdate(first_name='New'))


    def test_keepsResetToken_whenEmailIsUnchanged(self, mock_get, mock_connection):
        mock_get.return_value = make_user()
        cursor = mock_connection.return_value.__enter__.return_value.cursor.return_value
        cursor.fetchone.return_value = ('same@example.com',)
        self.assertTrue(users_service.update_user_profile(make_user(), UserUpdate(email='same@example.com')))
        self.assertEqual(2, cursor.execute.call_count)


@patch('services.users_service._get_connection')
@patch('services.users_service.hash_password', return_value='new-hash')
@patch('services.users_service.verify_password', return_value=True)
@patch('services.users_service.read_query', return_value=[('old-hash',)])
class ChangePassword_Should(unittest.TestCase):

    def setUp(self):
        self.user = make_user()
        self.data = PasswordUpdate(current_password='old-password', new_password='new-password',
                                   confirm_password='new-password')

    def test_savesOnlyNewHash_andExpiresAllUserSessions(self, mock_read, mock_verify, mock_hash, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        cursor = conn.cursor.return_value
        cursor.rowcount = 1

        self.assertEqual((True, None), users_service.change_password(self.user, self.data))

        mock_verify.assert_called_once_with('old-password', 'old-hash')
        mock_hash.assert_called_once_with('new-password')
        update, token_delete, session_delete = cursor.execute.call_args_list
        sql, params = update.args
        self.assertEqual(('new-hash', 4, 'deleted password', 'old-hash'), params)
        self.assertIn('BINARY password_hash = ?', sql)
        self.assertEqual(('DELETE FROM password_reset_tokens WHERE user_id = ?', (4,)), token_delete.args)
        self.assertEqual(('DELETE FROM user_sessions WHERE user_id = ?', (4,)), session_delete.args)
        conn.commit.assert_called_once_with()

    def test_returnsIncorrectPassword_withoutChangingSession(self, mock_read, mock_verify, mock_hash, mock_connection):
        mock_verify.return_value = False

        self.assertEqual((False, 'incorrect_password'), users_service.change_password(self.user, self.data))
        mock_hash.assert_not_called()
        mock_connection.assert_not_called()

    def test_returnsPasswordMismatch_whenConfirmationDiffers(self, mock_read, mock_verify, mock_hash, mock_connection):
        self.data.confirm_password = 'other-password'

        self.assertEqual((False, 'password_mismatch'), users_service.change_password(self.user, self.data))
        mock_hash.assert_not_called()
        mock_connection.assert_not_called()

    def test_returnsSamePassword_whenNewPasswordEqualsCurrent(self, mock_read, mock_verify, mock_hash, mock_connection):
        self.data.new_password = 'old-password'
        self.data.confirm_password = 'old-password'

        self.assertEqual((False, 'same_password'), users_service.change_password(self.user, self.data))
        mock_hash.assert_not_called()
        mock_connection.assert_not_called()

    def test_rejectsUnavailableAccount_beforeVerifyingPassword(self, mock_read, mock_verify, mock_hash, mock_connection):
        mock_read.return_value = []

        self.assertEqual((False, 'unavailable_user'), users_service.change_password(self.user, self.data))
        sql, params = mock_read.call_args.args
        self.assertEqual((4, 'deleted password'), params)
        self.assertIn('is_blocked = FALSE AND password_hash != ?', sql)
        mock_verify.assert_not_called()
        mock_connection.assert_not_called()

    def test_preservesSession_whenConcurrentChangePreventsUpdate(self, mock_read, mock_verify, mock_hash, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        conn.cursor.return_value.rowcount = 0

        self.assertEqual((False, 'password_not_changed'), users_service.change_password(self.user, self.data))
        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()

    def test_preservesSession_whenUpdateRaisesError(self, mock_read, mock_verify, mock_hash, mock_connection):
        conn = mock_connection.return_value.__enter__.return_value
        conn.cursor.return_value.execute.side_effect = Error('Database unavailable')

        with self.assertRaises(Error):
            users_service.change_password(self.user, self.data)

        conn.rollback.assert_called_once_with()
        conn.commit.assert_not_called()

class LoginAfterPasswordChange_Should(unittest.TestCase):

    @patch('services.users_service._get_connection')
    @patch('services.users_service.read_query')
    def test_acceptsNewPassword_andRejectsOldPassword(self, mock_read, mock_connection):
        old_hash = users_service.hash_password('old-password')
        mock_read.return_value = [(old_hash,)]
        data = PasswordUpdate(current_password='old-password', new_password='new-password',
                              confirm_password='new-password')

        cursor = mock_connection.return_value.__enter__.return_value.cursor.return_value
        cursor.rowcount = 1
        self.assertEqual((True, None), users_service.change_password(make_user(), data))
        new_hash = cursor.execute.call_args_list[0].args[1][0]
        self.assertNotEqual('new-password', new_hash)
        mock_read.return_value = [(*USER_ROW, new_hash)]

        self.assertIsNone(users_service.login(LoginData(username='test_user', password='old-password')))
        self.assertEqual((make_user(), new_hash), users_service.login(LoginData(username='test_user', password='new-password')))


@patch('services.users_service.read_query')
class IsDeletedUser_Should(unittest.TestCase):

    def test_returnsTrue_whenPasswordMarksDeletedAccount(self, mock_read):
        mock_read.return_value = [('deleted password',)]

        self.assertTrue(users_service.is_deleted_user(7))
        self.assertEqual((7,), mock_read.call_args[0][1])

    def test_returnsFalse_whenAccountHasHashedPassword(self, mock_read):
        mock_read.return_value = [('hashed-password',)]

        self.assertFalse(users_service.is_deleted_user(7))

    def test_returnsFalse_whenUserDoesNotExist(self, mock_read):
        mock_read.return_value = []

        self.assertFalse(users_service.is_deleted_user(99))


@patch('services.users_service.read_query', return_value=[])
class SelfDeleteUser_Should(unittest.TestCase):

    def setUp(self):
        avatar_patch = patch('services.users_service.delete_avatar', return_value=(True, None))
        self.mock_delete_avatar = avatar_patch.start()
        self.addCleanup(avatar_patch.stop)
        connection_patch = patch('services.users_service._get_connection')
        self.mock_connection = connection_patch.start()
        self.addCleanup(connection_patch.stop)
        self.conn = self.mock_connection.return_value.__enter__.return_value
        self.cursor = self.conn.cursor.return_value

    def test_anonymizesCurrentUser_whenAccountIsActive(self, mock_read):
        self.cursor.rowcount = 1

        self.assertTrue(users_service.self_delete_user(make_user()))
        self.assertEqual(('deleted4', 'deleted4@deleted.com', 4), mock_read.call_args[0][1])
        self.assertEqual(('deleted4', 'deleted4@deleted.com', 'deleted password', 4),
                         self.cursor.execute.call_args_list[0].args[1])
        self.assertIn('is_blocked = TRUE', self.cursor.execute.call_args_list[0].args[0])
        self.assertIn('is_email_verified = FALSE', self.cursor.execute.call_args_list[0].args[0])
        self.mock_delete_avatar.assert_called_once_with(4)
        self.cursor.execute.assert_any_call('DELETE FROM password_reset_tokens WHERE user_id = ?', (4,))
        self.cursor.execute.assert_any_call('DELETE FROM user_sessions WHERE user_id = ?', (4,))

    def test_retriesAnonymization_whenIdentifiersCollide(self, mock_read):
        user_id = 2147483647
        duplicate = IntegrityError('Duplicate username')
        duplicate.errno = 1062
        mock_read.side_effect = [[], [(9,)], []]
        self.cursor.execute.side_effect = [duplicate, None, None, None]
        self.cursor.rowcount = 1

        self.assertTrue(users_service.self_delete_user(make_user(user_id=user_id)))

        self.assertEqual('del2147483647', mock_read.call_args_list[0].args[1][0])
        self.assertEqual('del7fffffff_1', mock_read.call_args_list[1].args[1][0])
        self.assertEqual(('del7fffffff_2', 'deleted2147483647_2@deleted.com', 'deleted password', user_id),
                         self.cursor.execute.call_args_list[1].args[1])
        self.conn.rollback.assert_called_once_with()
        self.conn.commit.assert_called_once_with()
        self.mock_delete_avatar.assert_called_once_with(user_id)

    def test_propagatesNonDuplicateError_withoutRemovingAvatar(self, mock_read):
        error = IntegrityError('Foreign key error')
        error.errno = 1452
        self.cursor.execute.side_effect = error

        with self.assertRaises(IntegrityError):
            users_service.self_delete_user(make_user())

        self.conn.rollback.assert_called_once_with()
        self.conn.commit.assert_not_called()
        self.mock_delete_avatar.assert_not_called()

    def test_returnsFalse_whenNoUniqueAnonymizedIdentifierIsAvailable(self, mock_read):
        mock_read.return_value = [(9,)]

        self.assertFalse(users_service.self_delete_user(make_user()))

        self.assertEqual(1000, mock_read.call_count)
        self.mock_connection.assert_not_called()
        self.mock_delete_avatar.assert_not_called()

    def test_returnsFalse_whenNoAccountIsChanged(self, mock_read):
        self.cursor.rowcount = 0

        self.assertFalse(users_service.self_delete_user(make_user()))
        self.mock_delete_avatar.assert_not_called()

    def test_keepsAccountDeleted_whenAvatarCleanupFails(self, mock_read):
        self.cursor.rowcount = 1
        self.mock_delete_avatar.return_value = (False, 'delete_failed')

        with self.assertLogs(level='WARNING') as logs:
            self.assertTrue(users_service.self_delete_user(make_user()))

        self.mock_delete_avatar.assert_called_once_with(4)
        self.assertIn('Failed to delete avatar for user 4: delete_failed', logs.output[0])

    def test_doesNotDeleteLastActiveOwner_whenOtherOwnersAreBlockedOrDeleted(self, mock_read):
        mock_read.return_value = [(1,)]

        self.assertFalse(users_service.self_delete_user(make_user(role='owner')))
        mock_read.assert_called_once()
        sql, params = mock_read.call_args[0]
        self.assertEqual(('owner',), params)
        self.assertIn('r.role_name = ?', sql)
        self.assertIn('u.is_blocked = FALSE', sql)
        self.mock_connection.assert_not_called()
        self.mock_delete_avatar.assert_not_called()

    def test_deletesOwner_whenAnotherOwnerIsActive(self, mock_read):
        mock_read.side_effect = [[(2,)], []]
        self.cursor.rowcount = 1

        self.assertTrue(users_service.self_delete_user(make_user(role='owner')))
        self.assertEqual(('deleted4', 'deleted4@deleted.com', 'deleted password', 4),
                         self.cursor.execute.call_args_list[0].args[1])
        self.assertIn('is_blocked = TRUE', self.cursor.execute.call_args_list[0].args[0])


@patch('services.users_service.get_user_by_id')
class AdminSetBlocked_Should(unittest.TestCase):

    def setUp(self):
        connection_patch = patch('services.users_service._get_connection')
        self.mock_connection = connection_patch.start()
        self.addCleanup(connection_patch.stop)
        self.conn = self.mock_connection.return_value.__enter__.return_value
        self.cursor = self.conn.cursor.return_value

    def test_rollsBack_whenChangingBlockedStatusFails(self, mock_get):
        mock_get.return_value = make_user(user_id=7)
        self.cursor.fetchone.return_value = (False, 'hashed-password')
        self.cursor.execute.side_effect = [None, Error('Update failed')]

        with self.assertRaises(Error):
            users_service.admin_set_blocked(make_user(role='admin'), 7, True)

        self.conn.rollback.assert_called_once_with()
        self.conn.commit.assert_not_called()
        self.assertEqual(2, self.cursor.execute.call_count)

    def test_returnsNotAdmin_whenUserIsNotAdmin(self, mock_get):
        self.assertEqual((False, 'not_admin'), users_service.admin_set_blocked(make_user(), 7, True))
        mock_get.assert_not_called()
        self.mock_connection.assert_not_called()

    def test_returnsSelfChange_whenAdminChangesOwnStatus(self, mock_get):
        self.assertEqual((False, 'self_change'), users_service.admin_set_blocked(make_user(role='admin'), 4, True))
        mock_get.assert_not_called()
        self.mock_connection.assert_not_called()

    def test_returnsNotFound_whenUserDoesNotExist(self, mock_get):
        mock_get.return_value = None

        self.assertEqual((False, 'not_found'), users_service.admin_set_blocked(make_user(role='admin'), 7, True))
        self.mock_connection.assert_not_called()

    def test_blocksUser_whenUserIsActive(self, mock_get):
        mock_get.return_value = make_user(user_id=7)
        self.cursor.fetchone.return_value = (False, 'hashed-password')

        self.assertEqual((True, None), users_service.admin_set_blocked(make_user(role='admin'), 7, True))
        self.assertEqual((True, 7), self.cursor.execute.call_args_list[1].args[1])
        self.cursor.execute.assert_any_call('DELETE FROM password_reset_tokens WHERE user_id = ?', (7,))
        self.cursor.execute.assert_any_call('DELETE FROM user_sessions WHERE user_id = ?', (7,))

    def test_unblocksUser_whenUserIsBlocked(self, mock_get):
        mock_get.return_value = make_user(user_id=7, is_blocked=True)
        self.cursor.fetchone.return_value = (True, 'hashed-password')

        self.assertEqual((True, None), users_service.admin_set_blocked(make_user(role='admin'), 7, False))
        self.assertEqual((False, 7), self.cursor.execute.call_args_list[1].args[1])
        self.assertNotIn('DELETE FROM user_sessions', str(self.cursor.execute.call_args_list))

    def test_doesNotUpdate_whenStatusIsAlreadyTheSame(self, mock_get):
        mock_get.return_value = make_user(user_id=7, is_blocked=True)
        self.cursor.fetchone.return_value = (True, 'hashed-password')

        self.assertEqual((True, None), users_service.admin_set_blocked(make_user(role='admin'), 7, True))
        self.assertNotIn('UPDATE users', str(self.cursor.execute.call_args_list))
        self.cursor.execute.assert_any_call('DELETE FROM password_reset_tokens WHERE user_id = ?', (7,))
        self.cursor.execute.assert_any_call('DELETE FROM user_sessions WHERE user_id = ?', (7,))

    def test_returnsNotFound_whenLockedAccountIsMissing(self, mock_get):
        mock_get.return_value = make_user(user_id=7)
        self.cursor.fetchone.return_value = None

        self.assertEqual((False, 'not_found'), users_service.admin_set_blocked(make_user(role='admin'), 7, True))
        self.assertNotIn('DELETE FROM user_sessions', str(self.cursor.execute.call_args_list))

    def test_returnsInvalidChange_whenAdminBlocksAdminOrOwner(self, mock_get):
        admin = make_user(role='admin')

        for role in ('admin', 'owner'):
            mock_get.return_value = make_user(user_id=7, role=role)
            self.assertEqual((False, 'invalid_change'), users_service.admin_set_blocked(admin, 7, True))

        self.mock_connection.assert_not_called()

    def test_returnsInvalidChange_whenAdminUnblocksAdminOrOwner(self, mock_get):
        admin = make_user(role='admin')

        for role in ('admin', 'owner'):
            mock_get.return_value = make_user(user_id=7, role=role, is_blocked=True)
            self.assertEqual((False, 'invalid_change'), users_service.admin_set_blocked(admin, 7, False))

        self.mock_connection.assert_not_called()

    def test_blocksAdmin_whenCurrentUserIsOwner(self, mock_get):
        mock_get.return_value = make_user(user_id=7, role='admin')
        self.cursor.fetchone.return_value = (False, 'hashed-password')

        self.assertEqual((True, None), users_service.admin_set_blocked(make_user(role='owner'), 7, True))
        self.assertEqual((True, 7), self.cursor.execute.call_args_list[1].args[1])

    def test_blocksAnotherOwner_whenCurrentUserIsOwner(self, mock_get):
        mock_get.return_value = make_user(user_id=7, role='owner')
        self.cursor.fetchone.return_value = (False, 'hashed-password')

        self.assertEqual((True, None), users_service.admin_set_blocked(make_user(role='owner'), 7, True))
        self.assertEqual((True, 7), self.cursor.execute.call_args_list[1].args[1])

    def test_unblocksAdmin_whenCurrentUserIsOwner(self, mock_get):
        mock_get.return_value = make_user(user_id=7, role='admin', is_blocked=True)
        self.cursor.fetchone.return_value = (True, 'hashed-password')

        self.assertEqual((True, None), users_service.admin_set_blocked(make_user(role='owner'), 7, False))
        self.assertEqual((False, 7), self.cursor.execute.call_args_list[1].args[1])

    def test_unblocksAnotherOwner_whenCurrentUserIsOwner(self, mock_get):
        mock_get.return_value = make_user(user_id=7, role='owner', is_blocked=True)
        self.cursor.fetchone.return_value = (True, 'hashed-password')

        self.assertEqual((True, None), users_service.admin_set_blocked(make_user(role='owner'), 7, False))
        self.assertEqual((False, 7), self.cursor.execute.call_args_list[1].args[1])

    def test_returnsSelfChange_whenOwnerChangesOwnStatus(self, mock_get):
        owner = make_user(role='owner')

        self.assertEqual((False, 'self_change'), users_service.admin_set_blocked(owner, 4, True))
        mock_get.assert_not_called()
        self.mock_connection.assert_not_called()

    def test_cannotUnblockDeletedUser_asAdminOrOwner(self, mock_get):
        mock_get.return_value = make_user(user_id=7, is_blocked=True)

        self.cursor.fetchone.return_value = (True, 'deleted password')
        for role in ('admin', 'owner'):
            user = make_user(role=role)
            self.assertEqual((False, 'deleted_user'), users_service.admin_set_blocked(user, 7, False))

        self.assertEqual(2, self.cursor.execute.call_count)


@patch('services.users_service.read_query')
@patch('services.users_service.get_user_by_id')
class AdminDeleteUser_Should(unittest.TestCase):

    def setUp(self):
        avatar_patch = patch('services.users_service.delete_avatar', return_value=(True, None))
        self.mock_delete_avatar = avatar_patch.start()
        self.addCleanup(avatar_patch.stop)
        connection_patch = patch('services.users_service._get_connection')
        self.mock_connection = connection_patch.start()
        self.addCleanup(connection_patch.stop)
        self.conn = self.mock_connection.return_value.__enter__.return_value
        self.cursor = self.conn.cursor.return_value

    def test_retriesAnonymization_whenIdentifiersCollide(self, mock_get, mock_read):
        user_id = 2147483647
        mock_get.return_value = make_user(user_id=user_id)
        mock_read.side_effect = [[('hashed-password',)], [], [(9,)], []]
        duplicate = IntegrityError('Duplicate username')
        duplicate.errno = 1062
        self.cursor.execute.side_effect = [duplicate, None, None, None]
        self.cursor.rowcount = 1

        self.assertEqual((True, None), users_service.admin_delete_user(make_user(role='admin'), user_id))

        self.assertEqual('del2147483647', mock_read.call_args_list[1].args[1][0])
        self.assertEqual('del7fffffff_1', mock_read.call_args_list[2].args[1][0])
        self.assertEqual(('deleted2147483647_2@deleted.com', 'del7fffffff_2', 'deleted password', user_id, 'deleted password'),
                         self.cursor.execute.call_args_list[1].args[1])
        self.conn.rollback.assert_called_once_with()
        self.conn.commit.assert_called_once_with()
        self.mock_delete_avatar.assert_called_once_with(user_id)

    def test_propagatesNonDuplicateError_withoutRemovingAvatar(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7)
        mock_read.side_effect = [[('hashed-password',)], []]
        error = IntegrityError('Foreign key error')
        error.errno = 1452
        self.cursor.execute.side_effect = error

        with self.assertRaises(IntegrityError):
            users_service.admin_delete_user(make_user(role='admin'), 7)

        self.conn.rollback.assert_called_once_with()
        self.conn.commit.assert_not_called()
        self.mock_delete_avatar.assert_not_called()

    def test_returnsDeleteFailed_whenNoUniqueAnonymizedIdentifierIsAvailable(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7)
        mock_read.side_effect = [[('hashed-password',)]] + [[(9,)]] * 1000

        self.assertEqual((False, 'delete_failed'), users_service.admin_delete_user(make_user(role='admin'), 7))

        self.assertEqual(1001, mock_read.call_count)
        self.mock_connection.assert_not_called()
        self.mock_delete_avatar.assert_not_called()

    def test_returnsNotAdmin_whenUserIsModerator(self, mock_get, mock_read):
        moderator = make_user(role='moderator')

        self.assertEqual((False, 'not_admin'), users_service.admin_delete_user(moderator, 7))
        mock_get.assert_not_called()
        mock_read.assert_not_called()
        self.mock_connection.assert_not_called()

    def test_returnsSelfChange_whenOwnerDeletesOwnAccount(self, mock_get, mock_read):
        owner = make_user(role='owner')

        self.assertEqual((False, 'self_change'), users_service.admin_delete_user(owner, 4))
        mock_get.assert_not_called()
        mock_read.assert_not_called()
        self.mock_connection.assert_not_called()

    def test_returnsNotFound_whenUserDoesNotExist(self, mock_get, mock_read):
        mock_get.return_value = None

        self.assertEqual((False, 'not_found'), users_service.admin_delete_user(make_user(role='owner'), 99))
        mock_read.assert_not_called()
        self.mock_connection.assert_not_called()

    def test_returnsInvalidChange_whenAdminDeletesAdminOrOwner(self, mock_get, mock_read):
        admin = make_user(role='admin')

        for role in ('admin', 'owner'):
            mock_get.return_value = make_user(user_id=7, role=role)
            self.assertEqual((False, 'invalid_change'), users_service.admin_delete_user(admin, 7))

        mock_read.assert_not_called()
        self.mock_connection.assert_not_called()

    def test_anonymizesBlockedModerator_whenCurrentUserIsAdmin(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7, role='moderator', is_blocked=True)
        mock_read.side_effect = [[('hashed-password',)], []]
        self.cursor.rowcount = 1

        self.assertEqual((True, None), users_service.admin_delete_user(make_user(role='admin'), 7))
        self.assertEqual(('deleted7@deleted.com', 'deleted7', 'deleted password', 7, 'deleted password'),
                         self.cursor.execute.call_args_list[0].args[1])
        self.mock_delete_avatar.assert_called_once_with(7)
        self.cursor.execute.assert_any_call('DELETE FROM password_reset_tokens WHERE user_id = ?', (7,))
        self.cursor.execute.assert_any_call('DELETE FROM user_sessions WHERE user_id = ?', (7,))

    def test_keepsAdminDeletionSuccessful_whenAvatarCleanupFails(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7)
        mock_read.side_effect = [[('hashed-password',)], []]
        self.cursor.rowcount = 1
        self.mock_delete_avatar.return_value = (False, 'delete_failed')

        with self.assertLogs(level='WARNING') as logs:
            self.assertEqual((True, None), users_service.admin_delete_user(make_user(role='admin'), 7))

        self.mock_delete_avatar.assert_called_once_with(7)
        self.assertIn('Failed to delete avatar for user 7: delete_failed', logs.output[0])

    def test_anonymizesAdmin_whenCurrentUserIsOwner(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7, role='admin')
        mock_read.side_effect = [[('hashed-password',)], []]
        self.cursor.rowcount = 1

        self.assertEqual((True, None), users_service.admin_delete_user(make_user(role='owner'), 7))
        self.assertEqual(('deleted7@deleted.com', 'deleted7', 'deleted password', 7, 'deleted password'),
                         self.cursor.execute.call_args_list[0].args[1])
        sql = self.cursor.execute.call_args_list[0].args[0]
        self.assertIn("first_name = 'Deleted', last_name = 'Deleted'", sql)
        self.assertIn('is_blocked = TRUE', sql)
        self.assertIn('is_email_verified = FALSE', sql)

    def test_anonymizesAnotherOwner_whenCurrentUserIsOwner(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7, role='owner')
        mock_read.side_effect = [[('hashed-password',)], []]
        self.cursor.rowcount = 1

        self.assertEqual((True, None), users_service.admin_delete_user(make_user(role='owner'), 7))
        self.assertEqual(('deleted7@deleted.com', 'deleted7', 'deleted password', 7, 'deleted password'),
                         self.cursor.execute.call_args_list[0].args[1])

    def test_returnsDeletedUser_whenTargetIsAlreadyDeleted(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7, role='owner', is_blocked=True)
        mock_read.return_value = [('deleted password',)]

        self.assertEqual((False, 'deleted_user'), users_service.admin_delete_user(make_user(role='owner'), 7))
        self.mock_connection.assert_not_called()
        self.mock_delete_avatar.assert_not_called()

    def test_returnsDeletedUser_whenUpdateChangesNoRowsAndUserIsDeleted(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7)
        mock_read.side_effect = [[('hashed-password',)], [], [('deleted password',)]]
        self.cursor.rowcount = 0

        self.assertEqual((False, 'deleted_user'), users_service.admin_delete_user(make_user(role='owner'), 7))
        self.cursor.execute.assert_called_once()

    def test_returnsNotFound_whenUpdateChangesNoRowsAndUserIsMissing(self, mock_get, mock_read):
        mock_get.return_value = make_user(user_id=7)
        mock_read.side_effect = [[('hashed-password',)], [], []]
        self.cursor.rowcount = 0

        self.assertEqual((False, 'not_found'), users_service.admin_delete_user(make_user(role='owner'), 7))
        self.cursor.execute.assert_called_once()


@patch('services.users_service.update_query')
@patch('services.users_service.get_user_by_id')
class AdminSetRole_Should(unittest.TestCase):

    def setUp(self):
        read_patch = patch('services.users_service.read_query', return_value=[('hashed-password',)])
        read_patch.start()
        self.addCleanup(read_patch.stop)

    def test_returnsNotAdmin_whenUserIsNotAdmin(self, mock_get, mock_update):
        self.assertEqual((False, 'not_admin'), users_service.admin_set_role(make_user(), 7, 'moderator'))
        mock_get.assert_not_called()
        mock_update.assert_not_called()

    def test_returnsSelfChange_whenAdminChangesOwnRole(self, mock_get, mock_update):
        self.assertEqual((False, 'self_change'), users_service.admin_set_role(make_user(role='admin'), 4, 'user'))
        mock_update.assert_not_called()

    def test_returnsInvalidRole_whenRoleDoesNotExist(self, mock_get, mock_update):
        self.assertEqual((False, 'invalid_role'), users_service.admin_set_role(make_user(role='admin'), 7, 'unknown'))
        mock_get.assert_not_called()
        mock_update.assert_not_called()

    def test_returnsNotFound_whenUserDoesNotExist(self, mock_get, mock_update):
        mock_get.return_value = None

        self.assertEqual((False, 'not_found'), users_service.admin_set_role(make_user(role='admin'), 7, 'moderator'))
        mock_update.assert_not_called()

    def test_promotesUser_toModerator(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7)
        mock_update.return_value = 1

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='admin'), 7, 'moderator'))
        self.assertEqual(('moderator', 7), mock_update.call_args[0][1])

    def test_promotesUser_toAdmin(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7)
        mock_update.return_value = 1

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='admin'), 7, 'admin'))
        self.assertEqual(('admin', 7), mock_update.call_args[0][1])

    def test_demotesModerator_toUser(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, role='moderator')
        mock_update.return_value = 1

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='admin'), 7, 'user'))
        self.assertEqual(('user', 7), mock_update.call_args[0][1])

    def test_returnsInvalidChange_whenTargetIsAdmin(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, role='admin')

        self.assertEqual((False, 'invalid_change'), users_service.admin_set_role(make_user(role='admin'), 7, 'user'))
        mock_update.assert_not_called()

    def test_doesNotUpdate_whenRoleIsAlreadyTheSame(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7)

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='admin'), 7, 'user'))
        mock_update.assert_not_called()

    def test_returnsNotFound_whenUpdateChangesNoRows(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7)
        mock_update.return_value = 0

        self.assertEqual((False, 'not_found'), users_service.admin_set_role(make_user(role='admin'), 7, 'moderator'))

    def test_returnsInvalidChange_whenAdminAssignsOwnerRole(self, mock_get, mock_update):
        admin = make_user(role='admin')

        self.assertEqual((False, 'invalid_change'), users_service.admin_set_role(admin, 7, 'owner'))
        mock_get.assert_not_called()
        mock_update.assert_not_called()

    def test_returnsInvalidChange_whenAdminChangesOwnerRole(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, role='owner')

        self.assertEqual((False, 'invalid_change'), users_service.admin_set_role(make_user(role='admin'), 7, 'user'))
        mock_update.assert_not_called()

    def test_returnsBlockedUser_whenAdminChangesBlockedUserRole(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, role='moderator', is_blocked=True)

        self.assertEqual((False, 'blocked_user'), users_service.admin_set_role(make_user(role='admin'), 7, 'user'))
        mock_update.assert_not_called()

    def test_promotesModerator_toAdmin_whenCurrentUserIsAdmin(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, role='moderator')
        mock_update.return_value = 1

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='admin'), 7, 'admin'))
        self.assertEqual(('admin', 7), mock_update.call_args[0][1])

    def test_promotesAdmin_toOwner_whenCurrentUserIsOwner(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, role='admin')
        mock_update.return_value = 1

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='owner'), 7, 'owner'))
        self.assertEqual(('owner', 7), mock_update.call_args[0][1])

    def test_demotesOwner_toUser_whenCurrentUserIsOwner(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, role='owner')
        mock_update.return_value = 1

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='owner'), 7, 'user'))
        self.assertEqual(('user', 7), mock_update.call_args[0][1])

    def test_changesRoleOfBlockedUser_whenCurrentUserIsOwner(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, is_blocked=True)
        mock_update.return_value = 1

        self.assertEqual((True, None), users_service.admin_set_role(make_user(role='owner'), 7, 'moderator'))
        self.assertEqual(('moderator', 7), mock_update.call_args[0][1])

    def test_returnsSelfChange_whenOwnerChangesOwnRole(self, mock_get, mock_update):
        owner = make_user(role='owner')

        self.assertEqual((False, 'self_change'), users_service.admin_set_role(owner, 4, 'admin'))
        mock_get.assert_not_called()
        mock_update.assert_not_called()

    def test_cannotChangeDeletedUserRole_asAdminOrOwner(self, mock_get, mock_update):
        mock_get.return_value = make_user(user_id=7, is_blocked=True)

        with patch('services.users_service.read_query', return_value=[('deleted password',)]):
            for role in ('admin', 'owner'):
                user = make_user(role=role)
                self.assertEqual((False, 'deleted_user'), users_service.admin_set_role(user, 7, 'moderator'))

        mock_update.assert_not_called()


@patch('services.users_service.read_query')
class AdminSearchUsers_Should(unittest.TestCase):

    def test_returnsNone_whenUserIsNotAdmin(self, mock_read):
        self.assertIsNone(users_service.admin_search_users(make_user(), 'Test', 20, 0))
        mock_read.assert_not_called()

    def test_returnsProfiles_whenUsersAreFound(self, mock_read):
        avatar_url = 'https://res.cloudinary.com/test/image/upload/avatar-4.jpg'
        mock_read.return_value = [(*PROFILE_ROW, avatar_url, 0)]

        result = users_service.admin_search_users(make_user(role='admin'), 'Test', 10, 20)

        self.assertEqual([UserProfile.from_query_result(*PROFILE_ROW, avatar_url)], result)
        self.assertEqual(('%Test%', '%Test%', '%Test%', '%Test%', 10, 20), mock_read.call_args[0][1])
        sql = mock_read.call_args[0][0]
        self.assertIn('u.username LIKE ?', sql)
        self.assertIn('u.email LIKE ?', sql)
        self.assertIn('u.first_name LIKE ?', sql)
        self.assertIn('u.last_name LIKE ?', sql)
        self.assertIn('u.avatar_url', sql)

    def test_returnsEmptyList_whenNoUsersMatch(self, mock_read):
        mock_read.return_value = []

        self.assertEqual([], users_service.admin_search_users(make_user(role='admin'), 'unknown', 20, 0))

    def test_usesAllUsersPattern_whenSearchIsEmpty(self, mock_read):
        mock_read.return_value = []

        users_service.admin_search_users(make_user(role='admin'), '', 20, 0)

        self.assertEqual(('%%', '%%', '%%', '%%', 20, 0), mock_read.call_args[0][1])

    def test_returnsActiveBlockedAndDeletedProfiles_whenCurrentUserIsOwner(self, mock_read):
        mock_read.return_value = [
            (*PROFILE_ROW, None, 0),
            (7, 'blocked', 'admin', True, 'Test', 'Blocked', 'blocked@example.com', False, None, 0),
            (8, 'deleted8', 'owner', True, 'Deleted', 'Deleted', 'deleted8@deleted.com', False, None, 1),
        ]

        result = users_service.admin_search_users(make_user(role='owner'), '', 20, 0) or []

        self.assertEqual([4, 7, 8], [user.user_id for user in result])
        self.assertEqual([(False, False), (True, False), (True, True)],
                         [(user.is_blocked, user.is_deleted) for user in result])
        self.assertEqual('owner', result[2].role_name)
        self.assertEqual([True, False, False], [user.is_email_verified for user in result])
        self.assertNotIn('password_hash', result[2].model_dump())
        self.assertIn("(u.password_hash = 'deleted password') AS is_deleted", mock_read.call_args[0][0])


class AdminUserProfile_Should(unittest.TestCase):

    @patch('services.users_service.read_query')
    def test_returnsSelectedProfile_withDeletedStatus(self, mock_read):
        mock_read.side_effect = [[(7, 'deleted7', 'user', True, 'Deleted', 'Deleted', 'deleted7@deleted.com', False, None, True)], []]

        profile = users_service.get_admin_user_profile(7)

        self.assertEqual(7, profile.user_id)
        self.assertTrue(profile.is_deleted)
        sql, params = mock_read.call_args.args
        self.assertIn('WHERE u.user_id = ?', sql)
        self.assertEqual((7,), params)
        self.assertIsNone(users_service.get_admin_user_profile(99))


@patch('services.users_service.read_query')
class UserCounts_Should(unittest.TestCase):

    def test_returnsAllUsersCount(self, mock_read):
        mock_read.return_value = [(12,)]

        self.assertEqual(12, users_service.get_all_users_count())

    def test_returnsActiveUsersCount(self, mock_read):
        mock_read.return_value = [(8,)]

        self.assertEqual(8, users_service.get_active_users_count())
        self.assertIn('is_blocked = FALSE', mock_read.call_args[0][0])

    def test_returnsZero_whenNoUsersExist(self, mock_read):
        mock_read.return_value = [(0,)]

        self.assertEqual(0, users_service.get_all_users_count())
        self.assertEqual(0, users_service.get_active_users_count())
