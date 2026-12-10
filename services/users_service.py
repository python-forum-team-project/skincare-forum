from data.models.user import User, UserCreate, UserProfile, UserUpdate, Role, LoginData, PasswordUpdate, ForgotPassword, ResetPassword
from data.database import read_query, insert_query, update_query, _get_connection
from services.auth_service import hash_password, verify_password
from mariadb import Error, IntegrityError
from services.avatar_service import delete_avatar
from logging import warning
from services.sessions_service import delete_user_sessions
from os import environ
from secrets import token_urlsafe
from hashlib import sha256
from services.email_service import send_email
from datetime import datetime, timedelta, timezone
from common.translations import get_translations


APP_BASE_URL = environ.get('APP_BASE_URL', 'http://localhost:8000').rstrip('/')
EMAIL_VERIFICATION_EXPIRE_MINUTES = int(environ.get('EMAIL_VERIFICATION_EXPIRE_MINUTES', '60'))
PASSWORD_RESET_EXPIRE_MINUTES = int(environ.get('PASSWORD_RESET_EXPIRE_MINUTES', '30'))
PASSWORD_RESET_COOLDOWN_SECONDS = 60


def get_user_by_id(user_id: int) -> User | None:
    data = read_query('''SELECT u.user_id, u.username, r.role_name, u.is_blocked
                         FROM users u JOIN roles r ON u.role_id = r.role_id
                         WHERE u.user_id = ?''',
                      (user_id, )
                      )

    if not data:
        return None

    return User.from_query_result(*data[0])


def get_user_by_username(username: str) -> User | None:
    data = read_query('''SELECT u.user_id, u.username, r.role_name, u.is_blocked
                         FROM users u JOIN roles r ON u.role_id = r.role_id
                         WHERE u.username = ?''',
                      (username, )
                      )

    if not data:
        return None

    return User.from_query_result(*data[0])


def get_public_user(username: str) -> dict | None:
    data = read_query('''SELECT user_id, username, avatar_url FROM users WHERE username = ?''',
                      (username,)
                      )

    if not data:
        return None

    user_id, username, avatar_url = data[0]
    return {'user_id': user_id, 'username': username, 'avatar_url': avatar_url}


def delete_expired_registrations() -> int:
    return update_query('''DELETE FROM pending_registrations WHERE expires_at <= UTC_TIMESTAMP()''')


def send_registration_email(first_name: str, email: str, token: str, language: str = 'en') -> bool:
    verification_link = f'{APP_BASE_URL}/verify-email?token={token}'

    translations = get_translations(language)['emails']
    subject = translations['verification_subject']
    body = translations['verification_body'].format(first_name=first_name, verification_link=verification_link,
                                                    expiry_minutes=EMAIL_VERIFICATION_EXPIRE_MINUTES)

    return send_email(email, subject, body)


def create_pending_registration(new_user: UserCreate, language: str = 'en') -> tuple[bool, str | None]:
    delete_expired_registrations()

    existing_user = read_query('''SELECT user_id FROM users WHERE username = ? OR email = ?''',
                               (new_user.username, str(new_user.email))
                               )

    if existing_user:
        return False, 'existing_user'

    pending_registration = read_query('''SELECT registration_id FROM pending_registrations WHERE username = ? OR email = ?''',
                                      (new_user.username, str(new_user.email))
                                      )

    if pending_registration:
        return False, 'pending_registration'

    password_hash = hash_password(new_user.password)

    token = token_urlsafe(32)
    token_hash = sha256(token.encode()).hexdigest()

    try:
        insert_query(
            '''INSERT INTO pending_registrations (first_name, last_name, username, email, password_hash, token_hash,
                                                  created_at, last_sent_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP() + INTERVAL ? MINUTE)''',
                     (new_user.first_name, new_user.last_name, new_user.username, str(new_user.email), password_hash, token_hash, EMAIL_VERIFICATION_EXPIRE_MINUTES)
                     )

    except IntegrityError as error:
        if error.errno == 1062:
            return False, 'pending_registration'
        raise

    if not send_registration_email(new_user.first_name, str(new_user.email), token, language=language):
        update_query('''DELETE
                        FROM pending_registrations
                        WHERE token_hash = ?''',
                     (token_hash,)
                     )

        return False, 'email_failed'

    return True, None



def register(cursor, first_name: str, last_name: str, username: str, email: str, password_hash: str) -> int:
    cursor.execute('''INSERT INTO users (first_name, last_name, username, email, password_hash, role_id, is_email_verified) VALUES (?, ?, ?, ?, ?, (SELECT role_id FROM roles WHERE role_name = ?), TRUE)''',
                   (first_name, last_name, username, email, password_hash, Role.USER)
                   )

    return cursor.lastrowid


def verify_registration(token: str) -> tuple[int | None, str | None]:
    token_hash = sha256(token.encode()).hexdigest()

    with _get_connection() as conn:
        cursor = conn.cursor()

        try:
            cursor.execute('''SELECT registration_id, first_name, last_name, username, email, password_hash FROM pending_registrations WHERE token_hash = ? AND expires_at > UTC_TIMESTAMP() FOR UPDATE''',
                           (token_hash, )
                           )

            registration = cursor.fetchone()

            if registration is None:
                conn.rollback()
                return None, 'invalid_token'

            registration_id, first_name, last_name, username, email, password_hash = registration

            user_id = register(cursor, first_name, last_name, username, email, password_hash)

            cursor.execute('''DELETE FROM pending_registrations WHERE registration_id = ? AND expires_at > UTC_TIMESTAMP()''',
                           (registration_id, )
                           )

            if cursor.rowcount != 1:
                conn.rollback()
                return None, 'invalid_token'

            conn.commit()

        except IntegrityError as error:
            conn.rollback()

            if error.errno == 1062:
                return None, 'existing_user'
            raise

        except Exception:
            conn.rollback()
            raise

    return user_id, None


def resend_verification_email(email: str, expected_registration_id: int | None = None,
                              language: str = 'en') -> tuple[bool, str | None]:
    delete_expired_registrations()

    result = read_query('''SELECT registration_id, first_name, email, token_hash FROM pending_registrations WHERE email = ? AND expires_at > UTC_TIMESTAMP()''',
                        (email, )
                        )

    if not result:
        return False, 'registration_not_found'

    registration_id, first_name, email, old_token_hash = result[0]

    if expected_registration_id is not None and registration_id != expected_registration_id:
        return False, 'registration_not_found'

    token = token_urlsafe(32)
    token_hash = sha256(token.encode()).hexdigest()

    updated = update_query('''UPDATE pending_registrations SET token_hash = ?, last_sent_at = UTC_TIMESTAMP() WHERE registration_id = ? AND token_hash = ? AND expires_at > UTC_TIMESTAMP() AND last_sent_at <= UTC_TIMESTAMP() - INTERVAL 60 SECOND''',
                           (token_hash, registration_id, old_token_hash)
                           )

    if updated == 0:
        return False, 'resend_not_available'

    if not send_registration_email(first_name, email, token, language=language):
        update_query('''UPDATE pending_registrations SET token_hash = ? WHERE registration_id = ? AND token_hash = ?''',
                     (old_token_hash, registration_id, token_hash)
                     )

        return False, 'email_failed'

    return True, None


def login(data: LoginData) -> tuple[User, str] | None:
    result = read_query('''SELECT u.user_id, u.username, r.role_name, u.is_blocked, u.password_hash FROM users u JOIN roles r ON u.role_id = r.role_id WHERE u.username = ?''',
                        (data.username,)
                        )

    if not result:
        return None

    if result[0][3] or not verify_password(data.password, result[0][4]):
        return None

    logged_user = User.from_query_result(*result[0][:4])
    password_hash = result[0][4]

    return logged_user, password_hash


def get_user_profile(current_user: User) -> UserProfile | None:
    profile_data = read_query('''SELECT u.user_id, u.username, r.role_name, u.is_blocked, u.first_name, u.last_name, u.email, u.is_email_verified, u.avatar_url 
                            FROM users u JOIN roles r ON u.role_id = r.role_id 
                            WHERE u.user_id = ?;''',
                         (current_user.user_id, )
                         )

    if not profile_data:
        return None

    return UserProfile.from_query_result(*profile_data[0])


def update_user_profile(current_user: User, data: UserUpdate) -> bool | None:
    user_id = current_user.user_id

    if get_user_by_id(user_id) is None:
        return None

    updates = []
    params = []

    if data.first_name is not None:
        updates.append('first_name = ?')
        params.append(data.first_name)

    if data.last_name is not None:
        updates.append('last_name = ?')
        params.append(data.last_name)

    if data.email is not None:
        updates.append('is_email_verified = IF(BINARY email = BINARY ?, is_email_verified, FALSE)')
        params.append(str(data.email))

        updates.append('email = ?')
        params.append(str(data.email))

    if not updates:
        return True

    sql = f'''UPDATE users SET {', '.join(updates)} WHERE user_id = ?'''
    params.append(user_id)

    with _get_connection() as conn:
        cursor = conn.cursor()

        try:
            cursor.execute('''SELECT email FROM users WHERE user_id = ? FOR UPDATE''',
                           (user_id,)
                           )

            result = cursor.fetchone()

            if not result:
                conn.rollback()
                return None

            current_email = result[0]

            cursor.execute(sql, tuple(params))

            if data.email is not None and str(data.email) != current_email:
                cursor.execute('''DELETE FROM password_reset_tokens WHERE user_id = ?''',
                               (user_id,)
                               )

            conn.commit()

        except IntegrityError as error:
            conn.rollback()

            if error.errno == 1062:
                return False

            raise

        except Exception:
            conn.rollback()
            raise

    return True


def change_password(current_user: User, data: PasswordUpdate) -> tuple[bool, str | None]:
    user_id = current_user.user_id
    deleted_password = 'deleted password'

    rows = read_query('''SELECT password_hash FROM users WHERE user_id = ? AND is_blocked = FALSE AND password_hash != ?''',
                      (user_id, deleted_password)
                      )

    if not rows:
        return False, 'unavailable_user'

    current_hash = rows[0][0]

    if not verify_password(data.current_password, current_hash):
        return False, 'incorrect_password'

    if data.new_password != data.confirm_password:
        return False, 'password_mismatch'

    if data.new_password == data.current_password:
        return False, 'same_password'

    password_hash = hash_password(data.new_password)

    with _get_connection() as conn:
        cursor = conn.cursor()

        try:
            cursor.execute('''UPDATE users SET password_hash = ? WHERE user_id = ? AND is_blocked = FALSE AND password_hash != ? AND BINARY password_hash = ?''',
                           (password_hash, user_id, deleted_password, current_hash)
                           )

            if cursor.rowcount != 1:
                conn.rollback()
                return False, 'password_not_changed'

            cursor.execute('''DELETE FROM password_reset_tokens WHERE user_id = ?''',
                           (user_id,)
                           )

            cursor.execute('''DELETE FROM user_sessions WHERE user_id = ?''',
                           (user_id,)
                           )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

    return True, None


def is_deleted_user(user_id: int) -> bool:

    password = read_query('''SELECT password_hash FROM users WHERE user_id = ?''',
                          (user_id, )
                          )
    if not password:
        return False

    if password[0][0] == 'deleted password':
        return True

    return False


def self_delete_user(current_user: User) -> bool:
    if current_user.is_owner():
        result = read_query('''SELECT COUNT(*) FROM users u JOIN roles r ON u.role_id = r.role_id WHERE r.role_name = ? AND u.is_blocked = FALSE''',
                            (Role.OWNER,)
                            )

        if result[0][0] <= 1:
            return False

    user_id = current_user.user_id
    deleted_password = 'deleted password'

    for attempt in range(1000):
        if attempt == 0:
            deleted_username = f'deleted{user_id}'
            deleted_email = f'deleted{user_id}@deleted.com'

            if len(deleted_username) > 16:
                deleted_username = f'del{user_id}'
        else:
            deleted_username = f'del{user_id:x}_{attempt}'
            deleted_email = f'deleted{user_id}_{attempt}@deleted.com'

        existing_user = read_query('''SELECT user_id FROM users WHERE (username = ? OR email = ?) AND user_id != ?''',
                                   (deleted_username, deleted_email, user_id)
                                   )

        if existing_user:
            continue

        try:
            with _get_connection() as conn:
                cursor = conn.cursor()

                try:
                    cursor.execute('''UPDATE users SET first_name = 'Deleted', last_name = 'Deleted', username = ?, email = ?, password_hash = ?, is_blocked = TRUE, is_email_verified = FALSE WHERE user_id = ? AND is_blocked = FALSE''',
                                   (deleted_username, deleted_email, deleted_password, user_id)
                                   )

                    result = cursor.rowcount

                    if result > 0:
                        cursor.execute('''DELETE FROM password_reset_tokens WHERE user_id = ?''',
                                       (user_id,)
                                       )

                        cursor.execute('''DELETE FROM user_sessions WHERE user_id = ?''',
                                       (user_id,)
                                       )

                    conn.commit()

                except Exception:
                    conn.rollback()
                    raise

        except IntegrityError as error:
            if error.errno == 1062:
                continue
            raise

        if result > 0:
            avatar_deleted, error = delete_avatar(user_id)

            if not avatar_deleted:
                warning(f'Failed to delete avatar for user {user_id}: {error}')

            return True

        return False

    return False


def admin_set_blocked(current_user: User, user_id: int, is_blocked: bool) -> tuple[bool, str | None]:
    if not current_user.is_admin():
        return False, 'not_admin'

    if current_user.user_id == user_id:
        return False, 'self_change'

    user = get_user_by_id(user_id)

    if user is None:
        return False, 'not_found'

    if user.is_admin() and not current_user.is_owner():
        return False, 'invalid_change'

    with _get_connection() as conn:
        cursor = conn.cursor()

        try:
            cursor.execute('''SELECT is_blocked, password_hash FROM users WHERE user_id = ? FOR UPDATE''',
                           (user_id,)
                           )

            result = cursor.fetchone()

            if not result:
                conn.rollback()
                return False, 'not_found'

            current_blocked, current_hash = result

            if current_hash == 'deleted password':
                conn.rollback()
                return False, 'deleted_user'

            if current_blocked != is_blocked:
                cursor.execute('''UPDATE users SET is_blocked = ? WHERE user_id = ?''',
                               (is_blocked, user_id)
                               )

            if is_blocked:
                cursor.execute('''DELETE FROM password_reset_tokens WHERE user_id = ?''',
                               (user_id,)
                               )

                cursor.execute('''DELETE FROM user_sessions WHERE user_id = ?''',
                               (user_id,)
                               )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

    return True, None


def admin_delete_user(current_user: User, user_id: int) -> tuple[bool, str | None]:
    if not current_user.is_admin():
        return False, 'not_admin'

    if current_user.user_id == user_id:
        return False, 'self_change'

    user = get_user_by_id(user_id)

    if user is None:
        return False, 'not_found'

    if user.is_admin() and not current_user.is_owner():
        return False, 'invalid_change'

    if is_deleted_user(user_id):
        return False, 'deleted_user'

    deleted_password = 'deleted password'

    for attempt in range(1000):

        if attempt == 0:
            deleted_username = f'deleted{user_id}'
            deleted_email = f'deleted{user_id}@deleted.com'

            if len(deleted_username) > 16:
                deleted_username = f'del{user_id}'

        else:
            deleted_username = f'del{user_id:x}_{attempt}'
            deleted_email = f'deleted{user_id}_{attempt}@deleted.com'

        existing_user = read_query('''SELECT user_id FROM users WHERE (username = ? OR email = ?) AND user_id != ?''',
                                   (deleted_username, deleted_email, user_id)
                                   )

        if existing_user:
            continue

        try:
            with _get_connection() as conn:
                cursor = conn.cursor()

                try:
                    cursor.execute('''UPDATE users SET first_name = 'Deleted', last_name = 'Deleted', email = ?, username = ?, password_hash = ?, is_blocked = TRUE, is_email_verified = FALSE WHERE user_id = ? AND password_hash != ?''',
                                   (deleted_email, deleted_username, deleted_password, user_id, deleted_password)
                                   )

                    result = cursor.rowcount

                    if result > 0:
                        cursor.execute('''DELETE FROM password_reset_tokens WHERE user_id = ?''',
                                       (user_id,)
                                       )

                        cursor.execute('''DELETE FROM user_sessions WHERE user_id = ?''',
                                       (user_id,)
                                       )

                    conn.commit()

                except Exception:
                    conn.rollback()
                    raise

            if result == 0:
                if is_deleted_user(user_id):
                    return False, 'deleted_user'

                return False, 'not_found'

        except IntegrityError as error:
            if error.errno == 1062:
                continue
            raise

        avatar_deleted, error = delete_avatar(user_id)

        if not avatar_deleted:
            warning(f'Failed to delete avatar for user {user_id}: {error}')

        return True, None

    return False, 'delete_failed'


def admin_set_role(current_user: User, user_id: int, role_name: str) -> tuple[bool, str | None]:
    if not current_user.is_admin():
        return False, 'not_admin'

    if current_user.user_id == user_id:
        return False, 'self_change'

    if role_name not in (Role.USER, Role.ADMIN, Role.MODERATOR, Role.OWNER):
        return False, 'invalid_role'

    if role_name == Role.OWNER and not current_user.is_owner():
        return False, 'invalid_change'

    user = get_user_by_id(user_id)

    if user is None:
        return False, 'not_found'

    if is_deleted_user(user_id):
        return False, 'deleted_user'

    if user.is_blocked and not current_user.is_owner():
        return False, 'blocked_user'

    if user.role_name in (Role.ADMIN, Role.OWNER) and not current_user.is_owner():
        return False, 'invalid_change'

    if user.role_name == role_name:
        return True, None

    result = update_query('''UPDATE users u JOIN roles r ON r.role_name = ? SET u.role_id = r.role_id WHERE u.user_id = ?''',
                          (role_name, user_id)
                          )

    if result == 0:
        return False, 'not_found'

    return True, None


def check_admin_avatar_access(current_user: User, user_id: int) -> str | None:
    if not current_user.is_admin():
        return 'not_admin'

    user = get_user_by_id(user_id)

    if user is None:
        return 'not_found'

    if user.user_id == current_user.user_id:
        return 'self_change'

    if user.is_admin() and not current_user.is_owner():
        return 'invalid_change'

    if is_deleted_user(user_id):
        return 'deleted_user'

    return None


def admin_search_users(current_user: User, search: str, limit: int, offset: int) -> list[UserProfile] | None:
    if not current_user.is_admin():
        return None

    searching_data = f'%{search}%'

    results = read_query('''SELECT u.user_id, u.username, r.role_name, u.is_blocked, u.first_name, u.last_name, u.email, u.is_email_verified, u.avatar_url, (u.password_hash = 'deleted password') AS is_deleted FROM users u
                                JOIN roles r ON u.role_id = r.role_id WHERE u.username LIKE ? OR u.email LIKE ? OR u.first_name LIKE ? OR u.last_name LIKE ?
                                ORDER BY u.user_id LIMIT ? OFFSET ?''',
                         (searching_data, searching_data, searching_data, searching_data, limit, offset)
                         )

    users = []
    for row in results:
        user = UserProfile.from_query_result(*row[:-1])
        user.is_deleted = bool(row[-1])
        users.append(user)

    return users


def get_admin_user_profile(user_id: int) -> UserProfile | None:
    rows = read_query('''SELECT u.user_id, u.username, r.role_name, u.is_blocked, u.first_name, u.last_name, u.email, u.is_email_verified, u.avatar_url, (u.password_hash = 'deleted password') AS is_deleted FROM users u JOIN roles r ON u.role_id = r.role_id WHERE u.user_id = ?''',
                      (user_id,)
                      )

    if not rows:
        return None

    user = UserProfile.from_query_result(*rows[0][:-1])
    user.is_deleted = bool(rows[0][-1])
    return user


def get_all_users_count() -> int:
    result = read_query('''SELECT COUNT(*) FROM users''')

    return result[0][0]


def get_active_users_count() -> int:
    result = read_query('''SELECT COUNT(*) FROM users WHERE is_blocked = FALSE''')

    return result[0][0]


def delete_expired_password_reset_tokens() -> int:
    return update_query('''DELETE FROM password_reset_tokens WHERE expires_at <= UTC_TIMESTAMP()''')


def send_password_reset_email(first_name: str, email: str, token: str, language: str = 'en') -> bool:
    reset_link = f'{APP_BASE_URL}/reset-password?token={token}'

    translations = get_translations(language)['emails']
    subject = translations['password_reset_subject']
    body = translations['password_reset_body'].format(first_name=first_name, reset_link=reset_link,
                                                      expiry_minutes=PASSWORD_RESET_EXPIRE_MINUTES)

    return send_email(email, subject, body)


def send_password_reset_notification(first_name: str, email: str, language: str = 'en') -> bool:
    translations = get_translations(language)['emails']
    subject = translations['password_reset_notification_subject']
    body = translations['password_reset_notification_body'].format(first_name=first_name)

    return send_email(email, subject, body)


def forgot_password(data: ForgotPassword, language: str = 'en') -> bool:
    delete_expired_password_reset_tokens()

    with _get_connection() as conn:
        cursor = conn.cursor()

        try:
            cursor.execute('''SELECT user_id, first_name, email FROM users WHERE email = ? AND is_email_verified = TRUE AND is_blocked = FALSE AND password_hash != ? FOR UPDATE''',
                           (str(data.email), 'deleted password')
                           )

            result = cursor.fetchone()

            if not result:
                conn.rollback()
                return False

            user_id, first_name, email = result

            cursor.execute('''SELECT 1 FROM password_reset_tokens WHERE user_id = ? AND created_at > DATE_SUB(UTC_TIMESTAMP(), INTERVAL ? SECOND)''',
                           (user_id, PASSWORD_RESET_COOLDOWN_SECONDS)
                           )

            if cursor.fetchone():
                conn.rollback()
                return False

            token = token_urlsafe(32)
            token_hash = sha256(token.encode()).hexdigest()

            cursor.execute('''DELETE FROM password_reset_tokens WHERE user_id = ?''',
                           (user_id,)
                           )

            cursor.execute('''INSERT INTO password_reset_tokens (user_id, token_hash, created_at, expires_at) VALUES (?, ?, UTC_TIMESTAMP(), DATE_ADD(UTC_TIMESTAMP(), INTERVAL ? MINUTE))''',
                           (user_id, token_hash, PASSWORD_RESET_EXPIRE_MINUTES)
                           )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

    if not send_password_reset_email(first_name, email, token, language=language):
        update_query('''DELETE FROM password_reset_tokens WHERE user_id = ? AND token_hash = ?''',
                     (user_id, token_hash)
                     )

        return False

    return True


def reset_password(data: ResetPassword, language: str = 'en') -> tuple[bool, str | None]:
    if data.new_password != data.confirm_password:
        return False, 'passwords_do_not_match'

    token_hash = sha256(data.token.encode()).hexdigest()

    result = read_query('''SELECT user_id FROM password_reset_tokens WHERE token_hash = ? AND expires_at > UTC_TIMESTAMP()''',
                        (token_hash,)
                        )

    if not result:
        return False, 'invalid_token'

    user_id = result[0][0]

    with _get_connection() as conn:
        cursor = conn.cursor()

        try:
            cursor.execute('''SELECT first_name, email FROM users WHERE user_id = ? AND is_email_verified = TRUE AND is_blocked = FALSE AND password_hash != ? FOR UPDATE''',
                           (user_id, 'deleted password')
                           )

            result = cursor.fetchone()

            if not result:
                conn.rollback()
                return False, 'invalid_token'

            first_name, email = result

            cursor.execute('''DELETE FROM password_reset_tokens WHERE user_id = ? AND token_hash = ? AND expires_at > UTC_TIMESTAMP()''',
                           (user_id, token_hash)
                           )

            if cursor.rowcount != 1:
                conn.rollback()
                return False, 'invalid_token'

            password_hash = hash_password(data.new_password)

            cursor.execute('''UPDATE users SET password_hash = ? WHERE user_id = ?''',
                           (password_hash, user_id)
                           )

            cursor.execute('''DELETE FROM user_sessions WHERE user_id = ?''',
                           (user_id,)
                           )

            conn.commit()

        except Exception:
            conn.rollback()
            raise

    if not send_password_reset_notification(first_name, email, language=language):
        warning(f'Failed to send password reset notification for user {user_id}')

    return True, None


def is_password_reset_token_valid(token: str) -> bool:
    if len(token) != 43:
        return False

    token_hash = sha256(token.encode()).hexdigest()

    result = read_query('''SELECT 1 FROM password_reset_tokens p JOIN users u ON p.user_id = u.user_id WHERE p.token_hash = ? AND p.expires_at > UTC_TIMESTAMP() AND u.is_blocked = FALSE AND u.is_email_verified = TRUE AND u.password_hash != ?''',
                        (token_hash, 'deleted password')
                        )

    return bool(result)
