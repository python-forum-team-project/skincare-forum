from fastapi import APIRouter, Request, Query, HTTPException, UploadFile, File, Form
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from services.users_service import login, get_user_profile, self_delete_user, update_user_profile, admin_search_users, admin_set_blocked, admin_set_role, admin_delete_user, create_pending_registration, verify_registration, resend_verification_email, check_admin_avatar_access, change_password, get_admin_user_profile, EMAIL_VERIFICATION_EXPIRE_MINUTES, forgot_password, reset_password, is_password_reset_token_valid
from services.users_service import get_public_user
from data.models.user import UserCreate, LoginData, UserUpdate, PasswordUpdate, EmailResend, ResetPassword, ForgotPassword
from pydantic import ValidationError
from services.auth_service import create_token, EXPIRE_MINUTES, get_session_from_token
from common.auth import get_current_admin, get_web_current_user
from common.csrf import csrf_context, verify_csrf
from common.permissions import can_create_topic
from services.avatar_service import save_avatar, delete_avatar
from services.email_service import get_pending_registration, get_check_email_registration
from services.sessions_service import delete_session, get_online_user_ids, get_last_active_times
from services.topics_service import get_user_topics
from services.replies_service import get_admin_replies_by_author, get_own_replies, get_public_replies_by_author
from os import environ
from common.errors import PASSWORD_RESET_HEADERS
from common.translations import get_language, translation_context, SUPPORTED_LANGUAGES

COOKIE_SECURE = environ.get('COOKIE_SECURE', 'False').lower() == 'true'

web_user_router = APIRouter(tags=['Web Users'])
templates = Jinja2Templates(directory='templates', context_processors=[csrf_context, translation_context])


@web_user_router.get('/register', response_class=HTMLResponse)
def register_page(request: Request):
    error = request.session.pop('error_message', None)

    return templates.TemplateResponse(request=request, name='register.html',
                                      context={'error': error, 'current_user': None})


@web_user_router.post('/register')
def register_user(request: Request, first_name: str = Form(...), last_name: str = Form(...), email: str = Form(...), username: str = Form(...), password: str = Form(...), csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    try:
        new_user = UserCreate(first_name=first_name, last_name=last_name, email=email, username=username, password=password)
    except ValidationError:
       return templates.TemplateResponse(request=request, name='register.html',
                                         context={'error': 'Invalid registration data', 'current_user': None, 'csrf_token': csrf_token}, status_code=422)

    result, error = create_pending_registration(new_user, language=get_language(request))

    if not result:
        if error == 'existing_user':
            request.session['error_message'] = 'Username or email already exists.'

        elif error == 'pending_registration':
            request.session['error_message'] = 'Registration is already pending. Please check your email.'

        elif error == 'email_failed':
            request.session['error_message'] = 'Unable to send verification email. Please try again.'

        else:
            request.session['error_message'] = 'Registration failed.'

        return RedirectResponse(url='/register', status_code=303)

    registration_email = str(new_user.email)
    registration = get_pending_registration(registration_email)
    request.session.pop('pending_registration', None)
    request.session.pop('check_email_message', None)

    if registration is not None:
        request.session['pending_registration'] = {'id': registration[0], 'email': registration_email}

    return RedirectResponse(url='/check-email', status_code=303)


@web_user_router.get('/check-email', response_class=HTMLResponse)
def check_email_page(request: Request):
    registration = get_check_email_registration(request.session)

    if registration is None:
        return RedirectResponse(url='/register', status_code=303)

    email = registration[0]
    message = request.session.pop('check_email_message', None)

    return templates.TemplateResponse(request=request, name='check_email.html', headers={'Cache-Control': 'no-store'},
                                      context={'email': email, 'message': message,
                                               'expiry_minutes': EMAIL_VERIFICATION_EXPIRE_MINUTES, 'current_user': None})


@web_user_router.post('/check-email/resend')
def resend_pending_verification(request: Request, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    registration = get_check_email_registration(request.session)

    if registration is None:
        return RedirectResponse(url='/register', status_code=303)

    email, registration_id, _ = registration
    result, error = resend_verification_email(email, expected_registration_id=registration_id,
                                              language=get_language(request))

    if result:
        message = {'style': 'success', 'text': 'A new verification email has been sent. Please check your inbox.'}
    elif error == 'resend_not_available':
        message = {'style': 'error', 'text': 'Please wait a moment before requesting another verification email.'}
    elif error == 'registration_not_found':
        request.session.pop('pending_registration', None)
        request.session.pop('check_email_message', None)
        request.session['error_message'] = 'This pending registration is no longer available. Please register again.'
        return RedirectResponse(url='/register', status_code=303)
    else:
        message = {'style': 'error', 'text': 'Unable to send verification email. Please try again.'}

    request.session['check_email_message'] = message

    return RedirectResponse(url='/check-email', status_code=303)


@web_user_router.get('/verify-email')
def verify_email(request: Request, token: str = ''):
    if len(token) != 43:
        request.session['error_message'] = 'Invalid or expired verification link.'
        return RedirectResponse(url='/login', status_code=303)

    user_id, error = verify_registration(token)

    if user_id is None:
        if error == 'invalid_token':
            request.session['error_message'] = 'Invalid, expired or already used verification link.'

        elif error == 'existing_user':
            request.session['error_message'] = 'Username or email already exists.'

        else:
            request.session['error_message'] = 'Email verification failed.'

        return RedirectResponse(url='/login', status_code=303)

    request.session['success_message'] = 'Your email has been successfully verified. You can now log in.'
    get_check_email_registration(request.session)

    return RedirectResponse(url='/login', status_code=303)


@web_user_router.post('/resend-verification')
def resend_verification(request: Request, email: str = Form(...), csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    try:
        data = EmailResend(email=email)

    except ValidationError:
        request.session['error_message'] = 'Invalid email address.'
        return RedirectResponse(url='/login', status_code=303)

    resend_verification_email(str(data.email), language=get_language(request))

    request.session['success_message'] = 'If a pending registration exists, a verification email will be sent when available.'

    return RedirectResponse(url='/login', status_code=303)


@web_user_router.get('/login', response_class=HTMLResponse)
def login_page(request: Request):
    message = request.session.pop('success_message', None)
    password_message = request.session.pop('password_success_message', None)
    error = request.session.pop('error_message', None)

    if password_message is not None:
        message = password_message

    return templates.TemplateResponse(request=request, name='login.html',
                                      context={'error': error, 'current_user': None, 'message': message})


@web_user_router.post('/login')
def login_user(request: Request, username: str = Form(...), password: str = Form(...), csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    try:
        login_data = LoginData(username=username, password=password)

    except ValidationError:
        return templates.TemplateResponse(request=request, name='login.html',
                                          context={'error': 'Invalid login data', 'current_user': None, 'csrf_token': csrf_token}, status_code=422)

    logged_or_not = login(login_data)

    if logged_or_not is None:
        return templates.TemplateResponse(request=request, name='login.html',
                                          context={'error': 'Invalid username or password', 'current_user': None, 'csrf_token': csrf_token}, status_code=401)

    logged_user, password_hash = logged_or_not

    token, error = create_token(logged_user.user_id, password_hash)

    if error == 'invalid_credentials':
        return templates.TemplateResponse(request=request, name='login.html',
                                          context={'error': 'Invalid username or password', 'current_user': None, 'csrf_token': csrf_token}, status_code=401)

    if token is None:
        return templates.TemplateResponse(request=request, name='login.html',
                                          context={'error': 'Could not create session', 'current_user': None, 'csrf_token': csrf_token}, status_code=500)

    response = RedirectResponse(url='/', status_code=303)
    response.set_cookie(key='access_token', value=token, httponly=True, secure=COOKIE_SECURE, samesite='lax', max_age=EXPIRE_MINUTES * 60)

    return response


@web_user_router.post('/logout')
def logout(request: Request, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    token = request.cookies.get('access_token')

    if token:
        session = get_session_from_token(token)

        if session is not None:
            user_id, session_id = session

            delete_session(user_id, session_id)

    response = RedirectResponse(url='/', status_code=303)
    response.delete_cookie(key='access_token')

    return response


def profile_activity(current_user):
    return {'my_topics': get_user_topics(current_user.user_id),
            'my_replies': get_own_replies(current_user),
            'can_create_topic': can_create_topic(current_user)}


@web_user_router.get('/profile', response_class=HTMLResponse)
def user_profile(request: Request):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    profile = get_user_profile(current_user)

    message = request.session.pop('success_message', None)
    error = request.session.pop('delete_error_message', None)

    return templates.TemplateResponse(request=request, name='profile.html',
                                      context={'error': error, 'message': message, 'current_user': current_user, 'profile': profile,
                                               **profile_activity(current_user)})


@web_user_router.get('/profile/replies', response_class=HTMLResponse)
def my_replies(request: Request):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    replies = get_own_replies(current_user)
    return templates.TemplateResponse(request=request, name='my_replies.html',
                                      context={'current_user': current_user, 'replies': replies})


@web_user_router.get('/forum/users/activity', response_class=HTMLResponse)
def public_user_activity(request: Request, username: str):
    current_user = get_web_current_user(request)
    user = get_public_user(username)

    if user is None:
        return templates.TemplateResponse(request=request, name='error.html',
                                          context={'current_user': current_user, 'status_code': 404,
                                                   'message': 'User not found'}, status_code=404)

    topics = get_user_topics(user['user_id'], public_only=True)
    replies = get_public_replies_by_author(user['user_id'])

    return templates.TemplateResponse(request=request, name='public_user_activity.html',
                                      context={'current_user': current_user, 'user': user, 'topics': topics, 'replies': replies})


@web_user_router.post('/profile/password')
def update_password(request: Request, current_password: str = Form(''), new_password: str = Form(''),
                    confirm_password: str = Form(''), csrf_token: str = Form('')):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    try:
        data = PasswordUpdate(current_password=current_password, new_password=new_password, confirm_password=confirm_password)
    except ValidationError:
        request.session['password_error_message'] = 'Enter all passwords. The new password must be 8 to 128 characters'
        return RedirectResponse(url='/profile', status_code=303)

    success, error = change_password(current_user, data)

    if not success:
        if error == 'unavailable_user':
            request.session['password_error_message'] = 'User is unavailable'
        elif error == 'incorrect_password':
            request.session['password_error_message'] = 'Current password is incorrect'
        elif error == 'password_mismatch':
            request.session['password_error_message'] = 'New passwords do not match'
        elif error == 'same_password':
            request.session['password_error_message'] = 'New password must differ from the current password'
        else:
            request.session['password_error_message'] = 'Could not change password'

        return RedirectResponse(url='/profile', status_code=303)

    request.session.pop('password_error_message', None)
    request.session['password_success_message'] = 'Password changed successfully. Please log in again'
    response = RedirectResponse(url='/login', status_code=303)
    response.delete_cookie(key='access_token')

    return response


@web_user_router.post('/profile/delete')
def delete_user(request: Request, username: str = Form(...), password: str = Form(...), csrf_token: str = Form(...)):

    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    profile = get_user_profile(current_user)

    try:
        confirmed_user = login(LoginData(username=username, password=password))

    except ValidationError:
        confirmed_user = None

    if confirmed_user is None or confirmed_user[0].user_id != current_user.user_id:
        return templates.TemplateResponse(request=request, name='profile.html',
                                          context={'error': 'Invalid username or password', 'current_user': current_user,
                                                   'profile': profile, **profile_activity(current_user)}, status_code=401)

    is_deleted = self_delete_user(current_user)

    if is_deleted is False:
        request.session['delete_error_message'] = 'Account could not be deactivated'
        return RedirectResponse(url='/profile', status_code=303)

    response = RedirectResponse(url='/', status_code=303)
    response.delete_cookie(key='access_token')

    return response


@web_user_router.get('/profile/edit', response_class=HTMLResponse)
def edit_profile_page(request: Request):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    profile = get_user_profile(current_user)

    return templates.TemplateResponse( request=request, name='edit_profile.html',
                                       context={'error': None, 'current_user': current_user, 'profile': profile})


@web_user_router.post('/profile/edit')
def update_user(request: Request, first_name: str | None = Form(None), last_name: str | None = Form(None), email: str | None = Form(None), csrf_token: str = Form(...)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    profile = get_user_profile(current_user)

    first_name = (first_name or '').strip() or None
    last_name = (last_name or '').strip() or None
    email = (email or '').strip() or None

    try:
        user_update = UserUpdate(first_name=first_name, last_name=last_name, email=email)
    except ValidationError:
        return templates.TemplateResponse(request=request, name='edit_profile.html',
                                          context={'error': 'Invalid data', 'current_user': current_user, 'profile': profile}, status_code=422)

    updated_or_not = update_user_profile(current_user, user_update)

    if updated_or_not is False:
        return templates.TemplateResponse(request=request, name='edit_profile.html',
                                          context={'error': 'Could not update profile. Email is already in use.', 'current_user': current_user, 'profile': profile}, status_code=409)

    if updated_or_not is None:
        return RedirectResponse(url='/', status_code=303)

    request.session['success_message'] = 'Profile updated successfully'

    return RedirectResponse(url='/profile', status_code=303)


@web_user_router.get('/admin/users', response_class=HTMLResponse)
def admin_search(request: Request, search: str = '', limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    if not current_user.is_admin():
        raise HTTPException(
            status_code=403,
            detail='Admin access required'
        )

    result = admin_search_users(current_user, search, limit, offset)

    user_ids = []

    if result is not None:
        for user in result:
            user_ids.append(user.user_id)

    online_user_ids = get_online_user_ids(user_ids)
    last_active_times = get_last_active_times(user_ids)

    message = request.session.pop('success_message', None)
    error_message = request.session.pop('error_message', None)

    return templates.TemplateResponse(request=request, name='admin_panel.html',
                                      context={'error': error_message, 'message': message, 'current_user': current_user, 'result': result, 'search': search, 'limit': limit, 'offset': offset, 'online_user_ids': online_user_ids,
                                               'last_active_times': last_active_times})


@web_user_router.get('/admin/users/{user_id}/activity', response_class=HTMLResponse)
def admin_user_activity(request: Request, user_id: int):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    get_current_admin(current_user)
    user = get_admin_user_profile(user_id)

    if user is None:
        raise HTTPException(status_code=404, detail='User not found')

    if user.is_admin() and not current_user.is_owner():
        raise HTTPException(status_code=403, detail='Cannot view activity of an Admin or Owner')

    topics = get_user_topics(user_id)
    replies = get_admin_replies_by_author(user_id)
    online_user_ids = get_online_user_ids([user_id])
    last_active_at = get_last_active_times([user_id]).get(user_id)

    return templates.TemplateResponse(request=request, name='admin_user_activity.html', headers={'Cache-Control': 'no-store'},
                                      context={'current_user': current_user, 'user': user, 'topics': topics, 'replies': replies,'online_user_ids': online_user_ids, 'last_active_at': last_active_at})


@web_user_router.post('/admin/users/{user_id}/delete')
def admin_delete(request: Request, user_id: int, csrf_token: str = Form(...)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    if not current_user.is_admin():
        raise HTTPException(
            status_code=403,
            detail='Admin access required'
        )

    success, error = admin_delete_user(current_user, user_id)

    if not success:
        if error == 'not_admin':
            raise HTTPException(
                status_code=403,
                detail='Admin access required'
            )

        elif error == 'self_change':
            request.session['error_message'] = 'Cannot delete your own account'

        elif error == 'not_found':
            request.session['error_message'] = 'User not found'

        elif error == 'deleted_user':
            request.session['error_message'] = 'User account is already deleted'

        elif error == 'invalid_change':
            request.session['error_message'] = 'Cannot delete an Admin or Owner'

        else:
            request.session['error_message'] = 'Could not delete user account'

    else:
        request.session['success_message'] = 'User deleted successfully'

    return RedirectResponse(url='/admin/users', status_code=303)


@web_user_router.post('/admin/users/{user_id}/block')
def admin_block(request: Request, user_id: int, is_blocked: bool = Form(...), csrf_token: str = Form(...)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    if not current_user.is_admin():
        raise HTTPException(
            status_code=403,
            detail='Admin access required'
        )

    success, error = admin_set_blocked(current_user, user_id, is_blocked)

    if not success:
        if error == 'not_admin':
            raise HTTPException(
                status_code=403,
                detail='Admin access required'
            )

        elif error == 'self_change':
            request.session['error_message'] = 'Cannot change your own status'

        elif error == 'not_found':
            request.session['error_message'] = 'User not found'

        elif error == 'deleted_user':
            request.session['error_message'] = 'Cannot change the status of a deleted user'

        elif error == 'invalid_change':
            request.session['error_message'] = 'Cannot block or unblock an Admin or Owner'

        else:
            request.session['error_message'] = 'Could not update user status'

    else:
        request.session['success_message'] = ('User blocked successfully' if is_blocked else 'User unblocked successfully')

    return RedirectResponse(url='/admin/users', status_code=303)


@web_user_router.post('/admin/users/{user_id}/role')
def admin_role_update(request: Request, user_id: int, role_name: str = Form(...), csrf_token: str = Form(...)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    if not current_user.is_admin():
        raise HTTPException(
            status_code=403,
            detail='Admin access required'
        )

    success, error = admin_set_role(current_user, user_id, role_name)

    if not success:
        if error == 'not_admin':
            raise HTTPException(
                status_code=403,
                detail='Admin access required'
            )

        elif error == 'self_change':
            request.session['error_message'] = 'Cannot change your own role'

        elif error == 'not_found':
            request.session['error_message'] = 'User not found'

        elif error == 'invalid_role':
            request.session['error_message'] = 'Invalid role'

        elif error == 'invalid_change':
            request.session['error_message'] = 'You do not have permission to perform this role change'

        elif error == 'deleted_user':
            request.session['error_message'] = 'Cannot change the role of a deleted user'

        elif error == 'blocked_user':
            request.session['error_message'] = 'Cannot change the role of a blocked user'

        else:
            request.session['error_message'] = 'Could not update user role'

    else:
        request.session['success_message'] = 'User role updated successfully'

    return RedirectResponse(url='/admin/users', status_code=303)


@web_user_router.post('/admin/users/{user_id}/avatar')
def admin_update_avatar(request: Request, user_id: int, action: str = Form(...), file: UploadFile | None = File(None), csrf_token: str = Form(...)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    error = check_admin_avatar_access(current_user, user_id)

    if error == 'not_admin':
        raise HTTPException(status_code=403, detail='Admin access required')

    if error == 'not_found':
        request.session['error_message'] = 'User not found'

    elif error == 'self_change':
        request.session['error_message'] = 'Manage your own avatar from your profile'

    elif error == 'invalid_change':
        request.session['error_message'] = 'Cannot manage the avatar of an Admin or Owner'

    elif error == 'deleted_user':
        request.session['error_message'] = 'Cannot manage the avatar of a deleted user'

    elif action == 'delete':
        success, error = delete_avatar(user_id)

        if error == 'not_configured':
            request.session['error_message'] = 'Avatar service is unavailable'
        elif not success:
            request.session['error_message'] = 'Avatar deletion failed'
        else:
            request.session['success_message'] = 'Avatar deleted successfully'

    elif action == 'upload':
        if file is None:
            request.session['error_message'] = 'Please choose a photo'
        else:
            _, error = save_avatar(user_id, file.file, allow_blocked=True)

            if error == 'too_large':
                request.session['error_message'] = 'Image must be at most 5 MiB'
            elif error == 'invalid_image':
                request.session['error_message'] = 'Invalid image. Please upload JPEG or PNG'
            elif error == 'not_configured':
                request.session['error_message'] = 'Avatar service is unavailable'
            elif error is not None:
                request.session['error_message'] = 'Avatar upload failed'
            else:
                request.session['success_message'] = 'Avatar updated successfully'

    else:
        request.session['error_message'] = 'Invalid avatar action'

    return RedirectResponse(url='/admin/users', status_code=303)


@web_user_router.post('/profile/avatar')
def upload_profile_avatar(request: Request, file: UploadFile = File(...), csrf_token: str = Form(...)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    _ , error = save_avatar(current_user.user_id, file.file)

    if error == 'too_large':
        request.session['error_message'] = 'Image must be at most 5 MiB'

    elif error == 'invalid_image':
        request.session['error_message'] = 'Invalid image. Please upload JPEG or PNG'

    elif error == 'not_configured':
        request.session['error_message'] = 'Avatar service is unavailable'

    elif error == 'upload_failed':
        request.session['error_message'] = 'Avatar upload failed'

    elif error == 'inactive_user':
        request.session['error_message'] = 'User is inactive'

    elif error is not None:
        request.session['error_message'] = 'Something went wrong'

    else:
        request.session['success_message'] = 'Avatar updated successfully'

    return RedirectResponse(url='/profile', status_code=303)


@web_user_router.post('/profile/avatar/delete')
def remove_profile_avatar(request: Request, csrf_token: str = Form(...)):
    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    verify_csrf(request, csrf_token)

    success, error = delete_avatar(current_user.user_id)

    if error == 'not_found':
        request.session['error_message'] = 'User not found'

    elif error == 'not_configured':
        request.session['error_message'] = 'Avatar service is unavailable'

    elif not success:
        request.session['error_message'] = 'Avatar deletion failed'

    else:
        request.session['success_message'] = 'Avatar deleted successfully'

    return RedirectResponse(url='/profile', status_code=303)


@web_user_router.get('/forgot-password', response_class=HTMLResponse)
def forgot_password_page(request: Request):
    error = request.session.pop('password_reset_error', None)
    message = request.session.pop('password_reset_message', None)

    return templates.TemplateResponse(request=request, name='forgot_password.html',
                                      context={'current_user': None, 'error': error, 'message': message}, headers=PASSWORD_RESET_HEADERS)


@web_user_router.post('/forgot-password')
def forgot_user_password(request: Request, email: str = Form(...), csrf_token: str = Form(...)):
    try:
        verify_csrf(request, csrf_token)

    except HTTPException as error:
        error.headers = PASSWORD_RESET_HEADERS
        raise

    try:
        data = ForgotPassword(email=email)

    except ValidationError:
        request.session['password_reset_error'] = 'Invalid email address.'
        return RedirectResponse(url='/forgot-password', status_code=303, headers=PASSWORD_RESET_HEADERS)

    forgot_password(data, language=get_language(request))

    request.session['password_reset_message'] = 'If an account exists with this email address, a password reset link has been sent.'

    return RedirectResponse(url='/forgot-password', status_code=303, headers=PASSWORD_RESET_HEADERS)


@web_user_router.get('/reset-password', response_class=HTMLResponse)
def reset_password_page(request: Request, token: str = ''):
    if not is_password_reset_token_valid(token):
        request.session['password_reset_error'] = 'Invalid, expired or already used password reset link.'
        return RedirectResponse(url='/forgot-password', status_code=303, headers=PASSWORD_RESET_HEADERS)

    return templates.TemplateResponse(request=request, name='reset_password.html',
                                      context={'current_user': None, 'token': token, 'error': None}, headers=PASSWORD_RESET_HEADERS)


@web_user_router.post('/reset-password')
def reset_user_password(request: Request, token: str = Form(...), new_password: str = Form(...), confirm_password: str = Form(...), csrf_token: str = Form(...)):
    try:
        verify_csrf(request, csrf_token)

    except HTTPException as error:
        error.headers = PASSWORD_RESET_HEADERS
        raise

    if not is_password_reset_token_valid(token):
        request.session['password_reset_error'] = 'Invalid, expired or already used password reset link.'
        return RedirectResponse(url='/forgot-password', status_code=303, headers=PASSWORD_RESET_HEADERS)

    try:
        data = ResetPassword(token=token, new_password=new_password, confirm_password=confirm_password)

    except ValidationError:
        return templates.TemplateResponse(request=request, name='reset_password.html',
                                          context={'current_user': None, 'token': token, 'error': 'Invalid password data.'}, status_code=422, headers=PASSWORD_RESET_HEADERS)

    success, error = reset_password(data, language=get_language(request))

    if not success:
        if error == 'passwords_do_not_match':
            return templates.TemplateResponse(request=request, name='reset_password.html',
                                              context={'current_user': None, 'token': token, 'error': 'Passwords do not match.'}, status_code=400, headers=PASSWORD_RESET_HEADERS)

        if error == 'invalid_token':
            request.session['password_reset_error'] = 'Invalid, expired or already used password reset link.'
            return RedirectResponse(url='/forgot-password', status_code=303, headers=PASSWORD_RESET_HEADERS)

        raise HTTPException(status_code=500, detail='Password reset failed.')

    request.session['password_success_message'] = 'Your password has been successfully reset. You can now log in with your new password.'

    return RedirectResponse(url='/login', status_code=303, headers=PASSWORD_RESET_HEADERS)


@web_user_router.post('/language', include_in_schema=False)
def change_language(request: Request, language: str = Form(...), return_to: str = Form('/'), csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    if language not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail='Unsupported language')

    if not return_to.startswith('/') or return_to.startswith('//') or '\\' in return_to:
        return_to = '/'

    if not return_to.isprintable():
        return_to = '/'

    response = RedirectResponse(url=return_to, status_code=303)

    response.set_cookie(key='language', value=language, max_age=365 * 24 * 60 * 60, httponly=True, secure=COOKIE_SECURE, samesite='lax', path='/')

    return response
