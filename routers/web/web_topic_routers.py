from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from common import errors
from common.auth import get_web_current_user
from common.csrf import csrf_context, verify_csrf
from data.models.topics import TopicCreate, TopicUpdate
from services.ai_service import summarize_topic
from common.translations import get_language, translation_context
from services.topics_service import (get_all_topics, get_topic_by_id, get_topic_permissions,
                                     create_topic, update_topic, delete_topic, set_topic_lock,
                                     set_topic_privacy, SORT_OPTIONS)


web_topic_router = APIRouter(prefix='/forum', tags=['Web Topics'])
templates = Jinja2Templates(directory='templates', context_processors=[csrf_context, translation_context])

TOPICS_PER_PAGE = 10

# Each service error the topic pages can get -> (HTTP status, message for the person)
ERROR_PAGES = {
    errors.TOPIC_NOT_FOUND: (404, 'This topic does not exist or has been deleted.'),
    errors.LOGIN_REQUIRED: (401, 'This topic is private. Log in to see if you have access.'),
    errors.CANNOT_VIEW_TOPIC: (403, 'This topic is private. Only its author and invited members can see it.'),
    errors.CANNOT_EDIT_TOPIC: (403, 'Only the author can edit a topic, and locked topics cannot be edited.'),
    errors.CANNOT_DELETE_TOPIC: (403, 'Only the author or an admin can delete this topic.'),
    errors.CANNOT_LOCK_TOPIC: (403, 'Only admins can lock or unlock topics.'),
    errors.CANNOT_CHANGE_PRIVACY: (403, 'Only the author or an admin can change who can see this topic.'),
    errors.AI_ACCESS_DENIED: (403, errors.AI_ACCESS_DENIED),
    errors.AI_PRIVATE_TOPIC: (403, errors.AI_PRIVATE_TOPIC),
    errors.AI_NOT_ENOUGH_REPLIES: (400, errors.AI_NOT_ENOUGH_REPLIES),
    errors.AI_EMPTY_DISCUSSION: (400, errors.AI_EMPTY_DISCUSSION),
    errors.AI_DISCUSSION_TOO_LONG: (400, errors.AI_DISCUSSION_TOO_LONG),
    errors.AI_RATE_LIMIT_REACHED: (429, errors.AI_RATE_LIMIT_REACHED),
    errors.AI_UNAVAILABLE: (503, errors.AI_UNAVAILABLE),
    errors.AI_SUMMARY_FAILED: (502, errors.AI_SUMMARY_FAILED)
}

# Form field -> the rule a person should read when that field is invalid
FIELD_RULES = {
    'title': 'The title must be between 16 and 128 characters.',
    'content': 'The content must be between 32 and 8192 characters.',
}


def render_error(request: Request, current_user, error: str):
    status_code, message = ERROR_PAGES[error]

    return templates.TemplateResponse(request=request, name='error.html',
                                      context={'current_user': current_user,
                                               'status_code': status_code,
                                               'message': message},
                                      status_code=status_code)


def describe_validation_error(error: ValidationError) -> str:
    messages = []
    for problem in error.errors():
        field = problem['loc'][0]
        message = FIELD_RULES.get(field, 'Please check the form and try again.')
        if message not in messages:
            messages.append(message)

    return ' '.join(messages)


@web_topic_router.get('/topics', response_class=HTMLResponse)
def topics_page(request: Request, search: str = '', sort: str = 'newest', page: int = 1):
    current_user = get_web_current_user(request)

    search = search.strip()
    if sort not in SORT_OPTIONS:
        sort = 'newest'
    page = max(page, 1)

    topics = get_all_topics(search=search or None, sort=sort, page=page,
                            limit=TOPICS_PER_PAGE, user=current_user)

    return templates.TemplateResponse(request=request, name='topics.html',
                                      context={'current_user': current_user,
                                               'topics': topics,
                                               'search': search,
                                               'sort': sort,
                                               'page': page,
                                               'has_next_page': len(topics) == TOPICS_PER_PAGE,
                                               'message': request.session.pop('message', None)})



@web_topic_router.get('/topics/create', response_class=HTMLResponse)
def create_topic_page(request: Request):
    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    return templates.TemplateResponse(request=request, name='create_topic.html',
                                      context={'current_user': current_user,
                                               'title': '',
                                               'content': '',
                                               'is_private': False,
                                               'error': None})


@web_topic_router.post('/topics/create')
def create_topic_submit(request: Request, title: str = Form(''), content: str = Form(''),
                        is_private: bool = Form(False), csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    # What the person typed, so the form can be shown again without losing it
    form_values = {'current_user': current_user, 'title': title, 'content': content, 'is_private': is_private}

    try:
        new_topic = TopicCreate(title=title, content=content, is_private=is_private)
    except ValidationError as error:
        return templates.TemplateResponse(request=request, name='create_topic.html',
                                          context={**form_values, 'error': describe_validation_error(error)},
                                          status_code=422)

    result = create_topic(new_topic, current_user)
    if isinstance(result, str):
        return templates.TemplateResponse(request=request, name='create_topic.html',
                                          context={**form_values, 'error': result},
                                          status_code=403)

    request.session['message'] = 'Your topic was created.'
    return RedirectResponse(url=f'/forum/topics/{result.id}', status_code=303)


@web_topic_router.get('/topics/{topic_id}', response_class=HTMLResponse)
def topic_page(request: Request, topic_id: int):
    current_user = get_web_current_user(request)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    topic_permissions = get_topic_permissions(topic_id, current_user)

    return templates.TemplateResponse(request=request, name='topic.html',
                                      context={'current_user': current_user,
                                               'topic': topic,
                                               'ai_summary': None,
                                               'message': request.session.pop('message', None),
                                               **topic_permissions})



@web_topic_router.get('/topics/{topic_id}/edit', response_class=HTMLResponse)
def edit_topic_page(request: Request, topic_id: int):
    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    if not get_topic_permissions(topic_id, current_user)['can_edit_topic']:
        return render_error(request, current_user, errors.CANNOT_EDIT_TOPIC)

    return templates.TemplateResponse(request=request, name='edit_topic.html',
                                      context={'current_user': current_user,
                                               'topic_id': topic_id,
                                               'title': topic.title,
                                               'content': topic.content,
                                               'error': None})


@web_topic_router.post('/topics/{topic_id}/edit')
def edit_topic_submit(request: Request, topic_id: int, title: str = Form(''), content: str = Form(''),
                      csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    form_values = {'current_user': current_user, 'topic_id': topic_id, 'title': title, 'content': content}

    try:
        changes = TopicUpdate(title=title, content=content)
    except ValidationError as error:
        return templates.TemplateResponse(request=request, name='edit_topic.html',
                                          context={**form_values, 'error': describe_validation_error(error)},
                                          status_code=422)

    result = update_topic(topic_id, changes, current_user)
    if isinstance(result, str):
        return render_error(request, current_user, result)

    request.session['message'] = 'Your changes were saved.'
    return RedirectResponse(url=f'/forum/topics/{topic_id}', status_code=303)


# ---------- Action buttons on the topic page (POST only, no page of their own) ----------

@web_topic_router.post('/topics/{topic_id}/delete')
def delete_topic_submit(request: Request, topic_id: int, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    result = delete_topic(topic_id, current_user)
    if isinstance(result, str):
        return render_error(request, current_user, result)

    # The topic no longer exists, so we go back to the list instead of to the topic
    request.session['message'] = 'The topic was deleted.'
    return RedirectResponse(url='/forum/topics', status_code=303)


@web_topic_router.post('/topics/{topic_id}/lock')
def lock_topic_submit(request: Request, topic_id: int, is_locked: bool = Form(...),
                      csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    result = set_topic_lock(topic_id, is_locked, current_user)
    if isinstance(result, str):
        return render_error(request, current_user, result)

    request.session['message'] = 'The topic is now locked.' if is_locked else 'The topic is now unlocked.'
    return RedirectResponse(url=f'/forum/topics/{topic_id}', status_code=303)


@web_topic_router.post('/topics/{topic_id}/privacy')
def privacy_topic_submit(request: Request, topic_id: int, is_private: bool = Form(...),
                         csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    result = set_topic_privacy(topic_id, is_private, current_user)
    if isinstance(result, str):
        return render_error(request, current_user, result)

    request.session['message'] = ('The topic is now private.' if is_private
                                  else 'The topic is now public.')
    return RedirectResponse(url=f'/forum/topics/{topic_id}', status_code=303)


@web_topic_router.post('/topics/{topic_id}/summary')
def summarize_topic_submit(request: Request, topic_id: int, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)

    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    summary, error = summarize_topic(topic_id, current_user, language=get_language(request))

    if error is not None:
        return render_error(request, current_user, error)

    if summary is None:
        return render_error(request, current_user, errors.AI_SUMMARY_FAILED)

    topic = get_topic_by_id(topic_id, current_user)

    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    if topic.is_private:
        return render_error(request, current_user, errors.AI_PRIVATE_TOPIC)

    topic_permissions = get_topic_permissions(topic_id, current_user)

    return templates.TemplateResponse(request=request, name='topic.html',
                                      context={'current_user': current_user, 'topic': topic, 'ai_summary': summary, 'message': None, **topic_permissions})
