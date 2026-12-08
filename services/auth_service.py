from pwdlib import PasswordHash
from datetime import datetime, timedelta, timezone
from os import environ
import jwt
from jwt.exceptions import InvalidTokenError
from dotenv import load_dotenv
from services.sessions_service import create_session

load_dotenv()

SECRET_KEY = environ['JWT_SECRET']
ALGORITHM = 'HS256'
EXPIRE_MINUTES = int(environ.get('JWT_EXPIRE_MINUTES', '30'))

password_hasher = PasswordHash.recommended()

def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return password_hasher.verify(password, password_hash)


def create_token(user_id: int, password_hash: str) -> tuple[str | None, str | None]:
    expires_at = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(minutes=EXPIRE_MINUTES)

    session_id, error = create_session(user_id, expires_at, password_hash)

    if error is not None:
        return None, error

    payload = {
        'sub': str(user_id),
        'jti': session_id,
        'exp': expires_at
    }

    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

    return token, None


def get_session_from_token(token: str) -> tuple[int, str] | None:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={'require': ['sub', 'jti', 'exp']})

        user_id = int(payload['sub'])
        session_id = payload['jti']

        if user_id < 1:
            return None

        if not isinstance(session_id, str) or not session_id:
            return None

        return user_id, session_id

    except (InvalidTokenError, ValueError, TypeError):
        return None