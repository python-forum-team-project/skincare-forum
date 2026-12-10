from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from services.stats_service import get_home_stats, get_recent_topics, get_topics_by_replies, get_top_users
from common.auth import get_web_current_user
from common.csrf import csrf_context
from services.sessions_service import get_online_users_count
from common.translations import translation_context


web_home_router = APIRouter()
templates = Jinja2Templates(directory='templates', context_processors=[csrf_context, translation_context])


@web_home_router.get('/', response_class=HTMLResponse)
def index(request: Request):
    current_user = get_web_current_user(request)

    stats = get_home_stats()
    recent_topics = get_recent_topics()
    popular_topics = get_topics_by_replies()
    top_users = get_top_users()

    return templates.TemplateResponse(request=request, name='index.html',
                                      context={'stats' : stats, 'current_user' : current_user, 'recent_topics': recent_topics,
                                               'popular_topics': popular_topics, 'top_users': top_users})


@web_home_router.get('/online')
def online_users(request: Request) -> dict:
    get_web_current_user(request)

    return {'online_users': get_online_users_count()}