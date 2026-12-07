from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from common.auth import get_web_current_user
from common.csrf import csrf_context
from services.topics_service import get_all_topics, SORT_OPTIONS


web_topic_router = APIRouter(prefix='/forum', tags=['Web Topics'])
templates = Jinja2Templates(directory='templates', context_processors=[csrf_context])

TOPICS_PER_PAGE = 10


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
