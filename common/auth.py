from data.models.user import User
from services.auth_service import get_session_from_token
from services.users_service import get_user_by_id
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from services.sessions_service import is_session_valid, update_last_seen

bearer_scheme = HTTPBearer(auto_error=False)

def resolve_user(token: str | None) -> User | None:
    if not token:
        return None

    session = get_session_from_token(token)

    if session is None:
        return None

    user_id, session_id = session

    user = get_user_by_id(user_id)

    if user is None or user.is_blocked:
        return None

    if not is_session_valid(user_id, session_id):
        return None

    update_last_seen(user_id, session_id)

    return user

def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> User:
    if credentials is None:
        raise HTTPException(401, "Not authenticated")

    user = resolve_user(credentials.credentials)

    if user is None:
        raise HTTPException(401, "Not authenticated")

    return user

def get_viewer(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> User | None:
    if credentials is None:
        return None

    return resolve_user(credentials.credentials)

def get_current_admin(current_user: User = Depends(get_current_user)) -> User:

    if not current_user.is_admin():
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )

    return current_user

def get_web_current_user(request: Request) -> User | None:
    token = request.cookies.get('access_token')
    return resolve_user(token)