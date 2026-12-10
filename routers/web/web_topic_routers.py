from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from common import errors, permissions
from common.auth import get_web_current_user
from common.csrf import csrf_context, verify_csrf
from data.models.topics import TopicCreate, TopicUpdate
from data.models.reply import Reply, ReplyCreate, ReplyUpdate
from services import replies_service, votes_service
from services.ai_service import summarize_topic
from common.translations import get_language, translate_message, translation_context
from services.topics_service import (get_all_topics, get_topic_by_id, get_topic_permissions, get_reply_permissions,
                                     create_topic, update_topic, delete_topic, set_topic_lock,
                                     set_topic_privacy, get_topic_members, add_topic_member,
                                     remove_topic_member, SORT_OPTIONS)
from services.users_service import get_user_by_username


web_topic_router = APIRouter(prefix='/forum', tags=['Web Topics'])
templates = Jinja2Templates(directory='templates', context_processors=[csrf_context, translation_context])

TOPICS_PER_PAGE = 10


ERROR_PAGES = {
    errors.TOPIC_NOT_FOUND: (404, 'This topic does not exist or has been deleted.'),
    errors.LOGIN_REQUIRED: (401, 'This topic is private. Log in to see if you have access.'),
    errors.CANNOT_VIEW_TOPIC: (403, 'This topic is private. Only its author and invited members can see it.'),
    errors.CANNOT_EDIT_TOPIC: (403, 'Only the author can edit a topic, and locked topics cannot be edited.'),
    errors.CANNOT_DELETE_TOPIC: (403, 'Only the author or an admin can delete this topic.'),
    errors.CANNOT_LOCK_TOPIC: (403, 'Only admins can lock or unlock topics.'),
    errors.CANNOT_CHANGE_PRIVACY: (403, 'Only the author or an admin can change who can see this topic.'),
    errors.CANNOT_MANAGE_MEMBERS: (403, 'Only the author or an admin can add or remove members, and not on a locked topic.'),
    errors.CANNOT_REPLY: (403, 'You cannot reply to this topic. It may be locked, or your account may be blocked.'),
    errors.CANNOT_CHOOSE_BEST_REPLY: (403, 'Only the author of the topic can choose its best reply.'),
    errors.REPLY_NOT_FOUND: (404, 'This reply does not exist or has been deleted.'),
    errors.CANNOT_EDIT_REPLY: (403, 'You can only edit your own replies.'),
    errors.CANNOT_DELETE_REPLY: (403, 'Only the author of a reply or an admin can delete it.'),
    errors.CANNOT_VOTE: (403, 'You cannot vote in this topic.'),
    errors.CANNOT_VOTE_OWN_REPLY: (403, 'You cannot vote for your own reply.'),
    errors.INVALID_VOTE: (400, 'A vote can only be a like or a dislike.'),
    errors.AI_ACCESS_DENIED: (403, errors.AI_ACCESS_DENIED),
    errors.AI_PRIVATE_TOPIC: (403, errors.AI_PRIVATE_TOPIC),
    errors.AI_NOT_ENOUGH_REPLIES: (400, errors.AI_NOT_ENOUGH_REPLIES),
    errors.AI_EMPTY_DISCUSSION: (400, errors.AI_EMPTY_DISCUSSION),
    errors.AI_DISCUSSION_TOO_LONG: (400, errors.AI_DISCUSSION_TOO_LONG),
    errors.AI_RATE_LIMIT_REACHED: (429, errors.AI_RATE_LIMIT_REACHED),
    errors.AI_UNAVAILABLE: (503, errors.AI_UNAVAILABLE),
    errors.AI_SUMMARY_FAILED: (502, errors.AI_SUMMARY_FAILED)
}

MEMBER_FORM_ERRORS = {
    errors.USER_NOT_FOUND: 'There is no user with that username.',
    errors.ALREADY_A_MEMBER: 'That user is already a member of this topic.',
    errors.AUTHOR_IS_ALREADY_A_MEMBER: 'The author always has access to their own topic.',
    errors.TOPIC_IS_PUBLIC: 'Members can only be added to private topics. Make the topic private first.',
    errors.NOT_A_MEMBER: 'That user is not a member of this topic.',
}


FIELD_RULES = {
    'title': 'The title must be between 16 and 128 characters.',
    'content': 'The content must be between 32 and 8192 characters.',
}

# Replies have their own limit for 'content', so they get their own rules
REPLY_FIELD_RULES = {
    'content': 'Your reply must be between 2 and 8192 characters.',
}


def render_error(request: Request, current_user, error: str):
    status_code, message = ERROR_PAGES[error]

    return templates.TemplateResponse(request=request, name='error.html',
                                      context={'current_user': current_user,
                                               'status_code': status_code,
                                               'message': message},
                                      status_code=status_code)


def topic_page_context(request: Request, topic, current_user, ai_summary=None) -> dict:
    # Everything topic.html needs. Both the normal topic page and the AI summary page use this,
    # so a new piece of page data only has to be added here.
    best_reply = replies_service.get_best_reply(topic.id)

    return {'current_user': current_user,
            'topic': topic,
            # Public topics have no member list, so we only ask for one when the topic is private
            'members': get_topic_members(topic.id, current_user) if topic.is_private else [],
            'best_reply_id': best_reply.reply_id if best_reply else None,
            'reply_permissions': get_reply_permissions(topic.replies, current_user),
            'my_votes': votes_service.get_user_votes_in_topic(current_user.user_id, topic.id) if current_user else {},
            'ai_summary': ai_summary,
            'message': request.session.pop('message', None),
            'error': request.session.pop('error', None),
            **get_topic_permissions(topic.id, current_user)}


def describe_validation_error(error: ValidationError, rules: dict = FIELD_RULES) -> str:
    messages = []
    for problem in error.errors():
        field = problem['loc'][0]
        message = rules.get(field, 'Please check the form and try again.')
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

    return templates.TemplateResponse(request=request, name='topic.html',
                                      context=topic_page_context(request, topic, current_user))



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

    return templates.TemplateResponse(request=request, name='topic.html',
                                      context=topic_page_context(request, topic, current_user, ai_summary=summary))



# ---------- Members of a private topic ----------

def member_error_response(request: Request, current_user, error: str, topic_url: str):
    # Small mistakes (wrong username, already a member...) -> a red note on the topic page.
    # Serious ones (no permission, topic gone) -> the full error page.
    if error in MEMBER_FORM_ERRORS:
        request.session['error'] = MEMBER_FORM_ERRORS[error]
        return RedirectResponse(url=topic_url, status_code=303)

    return render_error(request, current_user, error)


@web_topic_router.post('/topics/{topic_id}/members/add')
def add_member_submit(request: Request, topic_id: int, username: str = Form(''),
                      csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic_url = f'/forum/topics/{topic_id}'
    username = username.strip()

    if not username:
        request.session['error'] = 'Enter the username of the person you want to add.'
        return RedirectResponse(url=topic_url, status_code=303)

    # People type a username, but the service works with ids, so we look the user up first
    new_member = get_user_by_username(username)
    if new_member is None:
        request.session['error'] = MEMBER_FORM_ERRORS[errors.USER_NOT_FOUND]
        return RedirectResponse(url=topic_url, status_code=303)

    result = add_topic_member(topic_id, current_user, new_member.user_id)
    if isinstance(result, str):
        return member_error_response(request, current_user, result, topic_url)

    message = translate_message(request, '{username} can now see this topic.')
    request.session['message'] = message.format(username=new_member.username)
    return RedirectResponse(url=topic_url, status_code=303)


@web_topic_router.post('/topics/{topic_id}/members/{member_id}/remove')
def remove_member_submit(request: Request, topic_id: int, member_id: int, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic_url = f'/forum/topics/{topic_id}'
    result = remove_topic_member(topic_id, current_user, member_id)
    if isinstance(result, str):
        return member_error_response(request, current_user, result, topic_url)

    if member_id == current_user.user_id:
        # They left, so they may no longer be allowed to see the topic: go back to the list
        request.session['message'] = 'You left the topic.'
        return RedirectResponse(url='/forum/topics', status_code=303)

    request.session['message'] = 'The member was removed.'
    return RedirectResponse(url=topic_url, status_code=303)


# ---------- Replies ----------

@web_topic_router.get('/topics/{topic_id}/replies/create', response_class=HTMLResponse)
def create_reply_page(request: Request, topic_id: int):
    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    if not get_topic_permissions(topic_id, current_user)['can_reply']:
        return render_error(request, current_user, errors.CANNOT_REPLY)

    return templates.TemplateResponse(request=request, name='create_reply.html',
                                      context={'current_user': current_user,
                                               'topic': topic,
                                               'content': '',
                                               'error': None})


@web_topic_router.post('/topics/{topic_id}/replies/create')
def create_reply_submit(request: Request, topic_id: int, content: str = Form(''),
                        csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    if not get_topic_permissions(topic_id, current_user)['can_reply']:
        return render_error(request, current_user, errors.CANNOT_REPLY)

    try:
        new_reply = ReplyCreate(content=content.strip())
    except ValidationError as error:
        return templates.TemplateResponse(request=request, name='create_reply.html',
                                          context={'current_user': current_user,
                                                   'topic': topic,
                                                   'content': content,
                                                   'error': describe_validation_error(error, REPLY_FIELD_RULES)},
                                          status_code=422)

    created = replies_service.create(Reply(topic_id=topic_id, author_id=current_user.user_id,
                                           content=new_reply.content))

    request.session['message'] = 'Your reply was posted.'
    return RedirectResponse(url=f'/forum/topics/{topic_id}#reply-{created.reply_id}', status_code=303)


# ---------- Best reply ----------

@web_topic_router.post('/topics/{topic_id}/best-reply')
def choose_best_reply_submit(request: Request, topic_id: int, reply_id: int = Form(...),
                             csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    if not get_topic_permissions(topic_id, current_user)['can_choose_best_reply']:
        return render_error(request, current_user, errors.CANNOT_CHOOSE_BEST_REPLY)

    topic_url = f'/forum/topics/{topic_id}'
    if not replies_service.belongs_to_topic(reply_id, topic_id):
        request.session['error'] = 'That reply is not part of this topic.'
        return RedirectResponse(url=topic_url, status_code=303)

    replies_service.set_best_reply(topic_id, reply_id)

    request.session['message'] = 'You marked the best reply.'
    return RedirectResponse(url=f'{topic_url}#reply-{reply_id}', status_code=303)


@web_topic_router.post('/topics/{topic_id}/best-reply/remove')
def remove_best_reply_submit(request: Request, topic_id: int, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    if not get_topic_permissions(topic_id, current_user)['can_choose_best_reply']:
        return render_error(request, current_user, errors.CANNOT_CHOOSE_BEST_REPLY)

    topic_url = f'/forum/topics/{topic_id}'
    if replies_service.get_best_reply(topic_id) is None:
        request.session['error'] = 'This topic has no best reply.'
        return RedirectResponse(url=topic_url, status_code=303)

    replies_service.remove_best_reply(topic_id)

    request.session['message'] = 'The best reply was unmarked.'
    return RedirectResponse(url=topic_url, status_code=303)



# ---------- Editing, deleting and voting on replies ----------

def load_reply(topic_id: int, reply_id: int):
    # The reply must exist AND belong to the topic in the URL, otherwise /topics/1/replies/<a reply from topic 2>
    # would let someone act on a topic they are not looking at.
    reply = replies_service.get_by_id(reply_id)
    if reply is None or reply.topic_id != topic_id:
        return errors.REPLY_NOT_FOUND
    return reply


@web_topic_router.get('/topics/{topic_id}/replies/{reply_id}/edit', response_class=HTMLResponse)
def edit_reply_page(request: Request, topic_id: int, reply_id: int):
    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    reply = load_reply(topic_id, reply_id)
    if isinstance(reply, str):
        return render_error(request, current_user, reply)

    if not permissions.can_edit_reply(current_user, reply):
        return render_error(request, current_user, errors.CANNOT_EDIT_REPLY)

    return templates.TemplateResponse(request=request, name='edit_reply.html',
                                      context={'current_user': current_user,
                                               'topic': topic,
                                               'reply_id': reply_id,
                                               'content': reply.content,
                                               'error': None})


@web_topic_router.post('/topics/{topic_id}/replies/{reply_id}/edit')
def edit_reply_submit(request: Request, topic_id: int, reply_id: int, content: str = Form(''),
                      csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    reply = load_reply(topic_id, reply_id)
    if isinstance(reply, str):
        return render_error(request, current_user, reply)

    if not permissions.can_edit_reply(current_user, reply):
        return render_error(request, current_user, errors.CANNOT_EDIT_REPLY)

    try:
        changes = ReplyUpdate(content=content.strip())
    except ValidationError as error:
        return templates.TemplateResponse(request=request, name='edit_reply.html',
                                          context={'current_user': current_user,
                                                   'topic': topic,
                                                   'reply_id': reply_id,
                                                   'content': content,
                                                   'error': describe_validation_error(error, REPLY_FIELD_RULES)},
                                          status_code=422)

    replies_service.update(reply_id, changes.content)

    request.session['message'] = 'Your reply was updated.'
    return RedirectResponse(url=f'/forum/topics/{topic_id}#reply-{reply_id}', status_code=303)


@web_topic_router.post('/topics/{topic_id}/replies/{reply_id}/delete')
def delete_reply_submit(request: Request, topic_id: int, reply_id: int, csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    reply = load_reply(topic_id, reply_id)
    if isinstance(reply, str):
        return render_error(request, current_user, reply)

    if not permissions.can_delete_reply(current_user, reply):
        return render_error(request, current_user, errors.CANNOT_DELETE_REPLY)

    # The database also removes its votes, and its best-reply mark if it had one (ON DELETE CASCADE)
    replies_service.delete(reply_id)

    request.session['message'] = 'The reply was deleted.'
    return RedirectResponse(url=f'/forum/topics/{topic_id}', status_code=303)


@web_topic_router.post('/topics/{topic_id}/replies/{reply_id}/vote')
def vote_reply_submit(request: Request, topic_id: int, reply_id: int, vote: int = Form(...),
                      csrf_token: str = Form(...)):
    verify_csrf(request, csrf_token)

    # Forms send text, and FastAPI turns '1' into the int 1 for us. Literal[1, -1] would not accept the
    # text '1', so we take an int and check the two allowed values ourselves.
    if vote not in (1, -1):
        return render_error(request, get_web_current_user(request), errors.INVALID_VOTE)

    current_user = get_web_current_user(request)
    if current_user is None:
        return RedirectResponse(url='/login', status_code=303)

    topic = get_topic_by_id(topic_id, current_user)
    if isinstance(topic, str):
        return render_error(request, current_user, topic)

    reply = load_reply(topic_id, reply_id)
    if isinstance(reply, str):
        return render_error(request, current_user, reply)

    if reply.author_id == current_user.user_id:
        return render_error(request, current_user, errors.CANNOT_VOTE_OWN_REPLY)

    if not get_topic_permissions(topic_id, current_user)['can_vote']:
        return render_error(request, current_user, errors.CANNOT_VOTE)

    # Clicking the button you already chose takes your vote back; otherwise it is saved (or switched)
    current_vote = votes_service.get_vote(current_user.user_id, reply_id)
    if current_vote is not None and current_vote.vote == vote:
        votes_service.remove_vote(current_user.user_id, reply_id)
    else:
        votes_service.vote(current_user.user_id, reply_id, vote)

    return RedirectResponse(url=f'/forum/topics/{topic_id}#reply-{reply_id}', status_code=303)
