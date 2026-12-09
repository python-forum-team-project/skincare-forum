from datetime import datetime, timezone
from secrets import token_hex
from mariadb import IntegrityError
from data.database import read_query, update_query, _get_connection


ONLINE_TIMEOUT_MINUTES = 5


def create_session(user_id: int, expires_at: datetime, password_hash: str) -> tuple[str | None, str | None]:
    session_id = token_hex(32)

    created_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

    expires_at = expires_at.astimezone(timezone.utc).replace(tzinfo=None)

    with _get_connection() as conn:
        cursor = conn.cursor()

        try:
            cursor.execute('''SELECT password_hash, is_blocked FROM users WHERE user_id = ? FOR UPDATE''',
                           (user_id,)
                           )

            result = cursor.fetchone()

            if not result or result[1] or result[0] != password_hash:
                conn.rollback()
                return None, 'invalid_credentials'

            cursor.execute('''DELETE FROM user_sessions WHERE user_id = ? AND expires_at <= UTC_TIMESTAMP()''',
                           (user_id,)
                           )

            cursor.execute('''INSERT INTO user_sessions (user_id, session_id, created_at, last_seen, expires_at) VALUES (?, ?, ?, ?, ?)''',
                           (user_id, session_id, created_at, created_at, expires_at)
                           )

            conn.commit()

        except IntegrityError as error:
            conn.rollback()

            if error.errno == 1062:
                return None, 'session_failed'

            raise

        except Exception:
            conn.rollback()
            raise

    update_last_seen(user_id, session_id)

    return session_id, None


def is_session_valid(user_id: int, session_id: str) -> bool:
    session = read_query('''SELECT session_id FROM user_sessions WHERE user_id = ? AND session_id = ? AND expires_at > UTC_TIMESTAMP()''',
                         (user_id, session_id)
                         )

    is_valid = bool(session)

    return is_valid


def update_last_seen(user_id: int, session_id: str) -> None:
    update_query('''UPDATE users u JOIN user_sessions s ON s.user_id = u.user_id SET s.last_seen = GREATEST(s.last_seen, UTC_TIMESTAMP()), u.last_active_at = GREATEST(COALESCE(u.last_active_at, UTC_TIMESTAMP()), UTC_TIMESTAMP()) WHERE u.user_id = ? AND s.session_id = ? AND s.expires_at > UTC_TIMESTAMP() AND u.is_blocked = FALSE AND (s.last_seen < UTC_TIMESTAMP() OR u.last_active_at IS NULL OR u.last_active_at < UTC_TIMESTAMP())''',
                 (user_id, session_id)
                 )


def delete_session(user_id: int, session_id: str) -> bool:
    deleted_session = update_query('''DELETE FROM user_sessions WHERE user_id = ? AND session_id = ?''',
                                   (user_id, session_id)
                                   )

    is_deleted = deleted_session > 0

    return is_deleted


def delete_user_sessions(user_id: int, expired_only: bool = False) -> bool:
    if expired_only:
        deleted_sessions = update_query('''DELETE FROM user_sessions WHERE user_id = ? AND expires_at <= UTC_TIMESTAMP()''',
                                        (user_id,)
                                        )
    else:
        deleted_sessions = update_query('''DELETE FROM user_sessions WHERE user_id = ?''',
                                        (user_id,)
                                        )

    is_deleted = deleted_sessions > 0

    return is_deleted


def get_online_users_count() -> int:
    online_users = read_query('''SELECT COUNT(DISTINCT s.user_id) FROM user_sessions s JOIN users u ON s.user_id = u.user_id WHERE s.expires_at > UTC_TIMESTAMP() AND s.last_seen > UTC_TIMESTAMP() - INTERVAL ? MINUTE AND u.is_blocked = FALSE''',
                              (ONLINE_TIMEOUT_MINUTES,)
                              )

    return online_users[0][0]


def get_online_user_ids(user_ids: list[int]) -> set[int]:
    if not user_ids:
        return set()

    placeholders = ', '.join(['?'] * len(user_ids))
    parameters = (ONLINE_TIMEOUT_MINUTES,) + tuple(user_ids)

    online_users = read_query(f'''SELECT DISTINCT s.user_id FROM user_sessions s JOIN users u ON s.user_id = u.user_id WHERE s.expires_at > UTC_TIMESTAMP() AND s.last_seen > UTC_TIMESTAMP() - INTERVAL ? MINUTE AND u.is_blocked = FALSE AND s.user_id IN ({placeholders})''',
                              parameters
                              )

    result = set()

    for row in online_users:
        result.add(row[0])

    return result


def get_last_active_times(user_ids: list[int]) -> dict[int, datetime | None]:
    if not user_ids:
        return {}

    placeholders = ', '.join(['?'] * len(user_ids))
    rows = read_query(f'''SELECT user_id, last_active_at FROM users WHERE user_id IN ({placeholders})''',
                      tuple(user_ids)
                      )

    return dict(rows)
