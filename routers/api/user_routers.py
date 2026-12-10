from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from data.models.user import User, UserProfile, UserUpdate, UserCreate, BlockUpdate, RoleUpdate, LoginData, PasswordUpdate, EmailVerification, EmailResend, ForgotPassword, ResetPassword
from services.users_service import login, get_user_profile, update_user_profile, self_delete_user, admin_search_users, admin_set_blocked, admin_set_role, admin_delete_user, create_pending_registration, verify_registration, resend_verification_email, forgot_password, reset_password
from services.auth_service import create_token, get_session_from_token
from common.auth import get_current_user, get_current_admin, bearer_scheme, get_viewer
from services.avatar_service import save_avatar, delete_avatar
from services.users_service import check_admin_avatar_access, change_password
from services.sessions_service import delete_session, get_online_users_count
from services.topics_service import get_user_topics
from data.models.topics import TopicListItem
from common.errors import PASSWORD_RESET_HEADERS


user_router = APIRouter(prefix='/users', tags=['Users'])


@user_router.get('/{user_id}/topics', response_model=list[TopicListItem])
def get_public_user_topics(user_id: int):
    return get_user_topics(user_id, public_only=True)


@user_router.post('', status_code=202)
def register_user(new_user: UserCreate) -> dict:
    result, error = create_pending_registration(new_user)

    if not result:
        if error == 'email_failed':
            raise HTTPException(status_code=503, detail='Unable to send verification email')

        if error == 'existing_user':
            raise HTTPException(status_code=409, detail='Username or email already exists')

        if error == 'pending_registration':
            raise HTTPException(status_code=409, detail='Registration is already pending')

        raise HTTPException(status_code=500, detail='Registration failed')

    return {'message': 'Please check your email to complete your registration'}


@user_router.post('/verify-email', status_code=201)
def verify_email(data: EmailVerification) -> dict:
    user_id, error = verify_registration(data.token)

    if user_id is None:
        if error == 'invalid_token':
            raise HTTPException(status_code=400, detail='Invalid or expired verification token')

        if error == 'existing_user':
            raise HTTPException(status_code=409, detail='Username or email already exists')

        raise HTTPException(status_code=500, detail='Email verification failed')

    return {
        'user_id': user_id,
        'message': 'Email successfully verified. You can now log in.'
    }


@user_router.post('/resend-verification', status_code=202)
def resend_verification(data: EmailResend) -> dict:
    resend_verification_email(str(data.email))

    return {'message': 'If a pending registration exists, a verification email will be sent when available'}


@user_router.post('/login', status_code=200)
def login_user(data: LoginData) -> dict:
    logged_or_not = login(data)

    if logged_or_not is None:
        raise HTTPException(
            status_code=401,
            detail='Invalid username or password'
        )

    logged_user, password_hash = logged_or_not

    token, error = create_token(logged_user.user_id, password_hash)

    if error == 'invalid_credentials':
        raise HTTPException(status_code=401, detail='Invalid username or password')

    if token is None:
        raise HTTPException(status_code=500, detail='Could not create session')

    return {'access_token' : token,
            'token_type' : 'bearer'}


@user_router.post('/logout', status_code=200)
def logout_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> dict:
    if credentials is None:
        raise HTTPException(401, 'Not authenticated')

    session = get_session_from_token(credentials.credentials)

    if session is None:
        raise HTTPException(401, 'Invalid or expired token')

    user_id, session_id = session

    delete_session(user_id, session_id)

    return {'message': 'Successfully logged out'}


@user_router.get('/me', response_model=UserProfile , status_code=200)
def my_profile(current_user: User = Depends(get_current_user)) -> UserProfile:
    user = get_user_profile(current_user)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail='User not found'
        )

    return user


@user_router.patch('/me', status_code=200)
def update_profile(data: UserUpdate, current_user: User = Depends(get_current_user)) -> dict:
    updated_profile = update_user_profile(current_user, data)

    if updated_profile is None:
        raise HTTPException(
            status_code=404,
            detail='User not found'
        )

    if updated_profile is False:
        raise HTTPException(
            status_code=409,
            detail='Email address already exists'
        )

    return {'message' : 'Profile updated successfully'}


async def read_password_update(request: Request) -> PasswordUpdate:
    try:
        return PasswordUpdate.model_validate(await request.json())
    except ValueError:
        raise HTTPException(status_code=422, detail='Enter all passwords. The new password must be 8 to 128 characters') from None


@user_router.patch('/me/password', status_code=200,
                   openapi_extra={'requestBody': {'required': True, 'content': {
                       'application/json': {'schema': PasswordUpdate.model_json_schema()}
                   }}})
def update_password(current_user: User = Depends(get_current_user),
                    data: PasswordUpdate = Depends(read_password_update)) -> dict:
    success, error = change_password(current_user, data)

    if not success:
        if error == 'unavailable_user':
            raise HTTPException(status_code=401, detail='User is unavailable')
        elif error == 'incorrect_password':
            raise HTTPException(status_code=403, detail='Current password is incorrect')
        elif error == 'password_mismatch':
            raise HTTPException(status_code=422, detail='New passwords do not match')
        elif error == 'same_password':
            raise HTTPException(status_code=422, detail='New password must differ from the current password')
        else:
            raise HTTPException(status_code=409, detail='Could not change password')

    return {'message': 'Password changed successfully. Please log in again'}


@user_router.delete('/me', status_code=204)
def delete_profile(current_user: User = Depends(get_current_user)) -> None:
    deleted_or_not = self_delete_user(current_user)

    if deleted_or_not is False:
        raise HTTPException(
            status_code=409,
            detail='Account could not be deactivated'
        )

@user_router.get('', response_model=list[UserProfile])
def admin_search(search: str, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), current_user: User = Depends(get_current_admin)) -> list[UserProfile]:
    result = admin_search_users(current_user, search, limit, offset)

    if result is None:
        raise HTTPException(
            status_code=403,
            detail='Admin access required'
        )

    return result


@user_router.delete('/{user_id}', status_code=200)
def admin_delete(user_id: int, current_user: User = Depends(get_current_admin)) -> dict:
    success, error = admin_delete_user(current_user, user_id)

    if not success:
        if error == 'not_admin':
            raise HTTPException(
                status_code=403,
                detail='Admin access required'
            )
        elif error == 'self_change':
            raise HTTPException(
                status_code=403,
                detail='Cannot delete your own account'
            )
        elif error == 'not_found':
            raise HTTPException(
                status_code=404,
                detail='User not found'
            )
        elif error == 'deleted_user':
            raise HTTPException(
                status_code=409,
                detail='User account is already deleted'
            )
        elif error == 'invalid_change':
            raise HTTPException(
                status_code=403,
                detail='Cannot delete an Admin or Owner'
            )
        else:
            raise HTTPException(
                status_code=400,
                detail='Could not delete user account'
            )

    return {'message': 'User deleted successfully'}


@user_router.patch('/{user_id}/block', status_code=200)
def admin_block_user(user_id: int, data: BlockUpdate, current_user: User = Depends(get_current_admin)) -> dict:
    success, error = admin_set_blocked(current_user, user_id, data.is_blocked)

    if not success:
        if error == 'not_admin':
            raise HTTPException(
                status_code=403,
                detail='Admin access required'
            )
        elif error == 'self_change':
            raise HTTPException(
                status_code=403,
                detail='Cannot change your own status'
            )
        elif error == 'not_found':
            raise HTTPException(
                status_code=404,
                detail='User not found'
            )
        elif error == 'deleted_user':
            raise HTTPException(
                status_code=403,
                detail='Cannot change the status of a deleted user'
            )
        elif error == 'invalid_change':
            raise HTTPException(
                status_code=403,
                detail='Cannot block or unblock an Admin or Owner'
            )
        else:
            raise HTTPException(
                status_code=400,
                detail='Could not update user status'
            )

    return {'message': 'User blocked successfully' if data.is_blocked else 'User unblocked successfully'}


@user_router.patch('/{user_id}/role', status_code=200)
def admin_change_role(user_id: int, data: RoleUpdate, current_user: User = Depends(get_current_admin)) -> dict:
    success, error = admin_set_role(current_user, user_id, data.role_name)

    if not success:
        if error == 'not_admin':
            raise HTTPException(
                status_code=403,
                detail='Admin access required'
            )
        elif error == 'self_change':
            raise HTTPException(
                status_code=403,
                detail='Cannot change your own role'
            )
        elif error == 'not_found':
            raise HTTPException(
                status_code=404,
                detail='User not found'
            )
        elif error == 'invalid_role':
            raise HTTPException(
                status_code=422,
                detail='Invalid role'
            )
        elif error == 'invalid_change':
            raise HTTPException(
                status_code=403,
                detail='You do not have permission to perform this role change'
            )
        elif error == 'deleted_user':
            raise HTTPException(
                status_code=403,
                detail='Cannot change the role of a deleted user'
            )
        elif error == 'blocked_user':
            raise HTTPException(
                status_code=403,
                detail='Cannot change the role of a blocked user'
            )
        else:
            raise HTTPException(
                status_code=400,
                detail='Could not update user role'
            )

    return {'message': 'User role updated successfully'}


@user_router.post('/me/avatar', status_code=200)
def upload_avatar(file: UploadFile = File(...), current_user: User = Depends(get_current_user)):
    avatar_url, error = save_avatar(current_user.user_id, file.file)

    if error == 'too_large':
        raise HTTPException(status_code=413, detail='Image is too large')

    if error == 'invalid_image':
        raise HTTPException(status_code=422, detail='Invalid image')

    if error == 'not_configured':
        raise HTTPException(status_code=503, detail='Cloudinary is not configured')

    if error == 'upload_failed':
        raise HTTPException(status_code=502, detail='Avatar upload failed')

    if error == 'inactive_user':
        raise HTTPException(status_code=401, detail='User is inactive')

    return {'avatar_url': avatar_url}


@user_router.delete('/me/avatar')
def remove_avatar(current_user: User = Depends(get_current_user)):
    success, error = delete_avatar(current_user.user_id)

    if error == 'not_found':
        raise HTTPException(status_code=404, detail='User not found')

    if error == 'not_configured':
        raise HTTPException(status_code=503, detail='Cloudinary is not configured')

    if not success:
        raise HTTPException(status_code=500, detail='Avatar deletion failed')

    return {'message': 'Avatar deleted successfully'}


@user_router.post('/{user_id}/avatar', status_code=200)
def admin_upload_avatar(user_id: int, file: UploadFile = File(...), current_user: User = Depends(get_current_admin)):
    error = check_admin_avatar_access(current_user, user_id)

    if error == 'not_admin':
        raise HTTPException(status_code=403, detail='Admin access required')

    if error == 'not_found':
        raise HTTPException(status_code=404, detail='User not found')

    if error == 'self_change':
        raise HTTPException(status_code=403, detail='Manage your own avatar from your profile')

    if error == 'invalid_change':
        raise HTTPException(status_code=403, detail='Cannot manage the avatar of an Admin or Owner')

    if error == 'deleted_user':
        raise HTTPException(status_code=409, detail='Cannot manage the avatar of a deleted user')

    if error is not None:
        raise HTTPException(status_code=403, detail='Avatar access denied')

    avatar_url, error = save_avatar(user_id, file.file, allow_blocked=True)

    if error == 'too_large':
        raise HTTPException(status_code=413, detail='Image is too large')

    if error == 'invalid_image':
        raise HTTPException(status_code=422, detail='Invalid image')

    if error == 'not_configured':
        raise HTTPException(status_code=503, detail='Cloudinary is not configured')

    if error == 'inactive_user':
        raise HTTPException(status_code=409, detail='User is no longer available')

    if error is not None:
        raise HTTPException(status_code=502, detail='Avatar upload failed')

    return {'avatar_url': avatar_url}


@user_router.delete('/{user_id}/avatar')
def admin_remove_avatar(user_id: int, current_user: User = Depends(get_current_admin)):
    error = check_admin_avatar_access(current_user, user_id)

    if error == 'not_admin':
        raise HTTPException(status_code=403, detail='Admin access required')

    if error == 'not_found':
        raise HTTPException(status_code=404, detail='User not found')

    if error == 'self_change':
        raise HTTPException(status_code=403, detail='Manage your own avatar from your profile')

    if error == 'invalid_change':
        raise HTTPException(status_code=403, detail='Cannot manage the avatar of an Admin or Owner')

    if error == 'deleted_user':
        raise HTTPException(status_code=409, detail='Cannot manage the avatar of a deleted user')

    if error is not None:
        raise HTTPException(status_code=403, detail='Avatar access denied')

    success, error = delete_avatar(user_id)

    if error == 'not_found':
        raise HTTPException(status_code=404, detail='User not found')

    if error == 'not_configured':
        raise HTTPException(status_code=503, detail='Cloudinary is not configured')

    if not success:
        raise HTTPException(status_code=500, detail='Avatar deletion failed')

    return {'message': 'Avatar deleted successfully'}


@user_router.get('/online', status_code=200)
def online_users(current_user: User | None = Depends(get_viewer)) -> dict:
    return {'online_users': get_online_users_count()}


@user_router.post('/forgot-password', status_code=202)
def forgot_user_password(data: ForgotPassword, response: Response) -> dict:
    response.headers.update(PASSWORD_RESET_HEADERS)

    forgot_password(data)

    return {'message': 'If an account exists with this email address, a password reset link has been sent.'}


@user_router.post('/reset-password', status_code=200)
def reset_user_password(data: ResetPassword, response: Response) -> dict:
    response.headers.update(PASSWORD_RESET_HEADERS)

    success, error = reset_password(data)

    if not success:
        if error == 'passwords_do_not_match':
            raise HTTPException(status_code=400, detail='Passwords do not match.', headers=PASSWORD_RESET_HEADERS)

        if error == 'invalid_token':
            raise HTTPException(status_code=400, detail='Invalid, expired or already used password reset link.', headers=PASSWORD_RESET_HEADERS)

        raise HTTPException(status_code=500, detail='Password reset failed.', headers=PASSWORD_RESET_HEADERS)

    return {'message': 'Password has been successfully reset. You can now log in with your new password.'}