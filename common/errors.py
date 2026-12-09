from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse


CANNOT_LOCK_TOPIC = "Only admins can lock topics"
CANNOT_EDIT_TOPIC = "You cannot edit this topic"
CANNOT_DELETE_TOPIC = "You cannot delete this topic"
CANNOT_EDIT_REPLY = "You cannot edit this reply"
CANNOT_DELETE_REPLY = "You cannot delete this reply"
CANNOT_REPLY = "You cannot reply to this topic"
CANNOT_CHOOSE_BEST_REPLY = "Only the topic author can choose the best reply"
CANNOT_VOTE = "You cannot vote in this topic"
CANNOT_VOTE_OWN_REPLY = "You cannot vote for your own reply"
INVALID_VOTE = "A vote must be 1 (like) or -1 (dislike)"
CANNOT_VIEW_TOPIC = "You cannot view this topic"
CANNOT_CHANGE_PRIVACY = "Only admins and authors can change privacy"
CANNOT_MANAGE_MEMBERS = "Only admins and authors can manage members of a private topic"
TOPIC_NOT_FOUND = "Topic not found"
NOT_ADMIN = "Only admins can lock topics"
ALREADY_LOCKED = "Topic is already locked"
USER_IS_BLOCKED = "User is blocked"
TOPIC_IS_LOCKED = "This topic is locked"
REPLY_NOT_FOUND = "Reply not found"
LOGIN_REQUIRED = "Login required to view this topic"
TOPIC_IS_PUBLIC = "This topic is public"
USER_NOT_FOUND = "No such user was found"
AUTHOR_IS_ALREADY_A_MEMBER = "The author of a private topic is already a member"
ALREADY_A_MEMBER = "This user is already a member of this topic"
NOT_A_MEMBER = "This user is not a member of this topic"
AI_ACCESS_DENIED = "You cannot generate topic summaries"
AI_PRIVATE_TOPIC = "Private topics cannot be summarized"
AI_NOT_ENOUGH_REPLIES = "At least 2 replies are required"
AI_EMPTY_DISCUSSION = "The discussion is empty"
AI_DISCUSSION_TOO_LONG = "The discussion is too long to summarize"
AI_RATE_LIMIT_REACHED = "AI request limit reached. Please try again later."
AI_UNAVAILABLE = "AI service is currently unavailable"
AI_SUMMARY_FAILED = "Could not generate topic summary"

PASSWORD_RESET_HEADERS = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'}


async def validation_exception_handler(request: Request, error: RequestValidationError):
    path = request.url.path
    root_path = request.scope.get('root_path', '').rstrip('/')

    if root_path and path.startswith(root_path + '/'):
        path = path[len(root_path):]

    if path in ('/users/forgot-password', '/users/reset-password', '/forgot-password', '/reset-password'):
        return JSONResponse(status_code=422, content={'detail': 'Invalid password recovery data.'}, headers=PASSWORD_RESET_HEADERS)

    return await request_validation_exception_handler(request, error)