from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from common import errors
from common.auth import get_web_current_user
from common.csrf import csrf_context
from services.topics_service import get_all_topics, get_topic_by_id, get_topic_permissions, SORT_OPTIONS


web_topic_router = APIRouter(prefix='/forum', tags=['Web Topics'])
templates = Jinja2Templates(directory='templates', context_processors=[csrf_context])

TOPICS_PER_PAGE = 10

ERROR_PAGES = {
    errors.TOPIC_NOT_FOUND: (404, 'This topic does not exist or has been deleted.'),
    errors.LOGIN_REQUIRED: (401, 'This topic is private. Log in to see if you have access.'),
    errors.CANNOT_VIEW_TOPIC: (403, 'This topic is private. Only its author and invited members can see it.'),
}

def render_error(request: Request, current_user, error: str):
    status_code, message = ERROR_PAGES[error]

    return templates.TemplateResponse(request=request, name='error.html',
                                      context={'current_user': current_user,
                                               'status_code': status_code,
                                               'message': message},
                                      status_code=status_code)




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
                                               'has_next_page': len(topics) == TOPICS_PER_PAGE})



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
                                               **topic_permissions})
