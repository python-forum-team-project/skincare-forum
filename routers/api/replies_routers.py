from fastapi import APIRouter, HTTPException, status, Depends
from services import replies_service, votes_service
from data.models.reply import Reply, ReplyCreate, ReplyUpdate, VoteCreate, BestReplyCreate
from data.models.user import User
from common import auth, permissions

replies_router = APIRouter(tags=['Replies'])


def _reply_or_404(reply_id: int):
    reply = replies_service.get_by_id(reply_id)
    if reply is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f'Reply with ID: ({reply_id}) was not found!')
    return reply

def _topic_or_404(topic_id: int):
    topic = replies_service.get_topic(topic_id)
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail= 'Topic with this ID was not found!')
    return topic

@replies_router.get('/topics/{topic_id}/replies')
def get_replies(topic_id: int, user: User | None = Depends(auth.get_viewer)):
    topic = _topic_or_404(topic_id)
    
    if not permissions.can_view_topic(user, topic, replies_service.get_topic_member_ids(topic_id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail = 'You are not authorized to view this topic!')
    
    return replies_service.get_by_topic(topic_id)


@replies_router.post('/topics/{topic_id}/replies', status_code=status.HTTP_201_CREATED)
def create_reply(topic_id: int, body: ReplyCreate, user: User = Depends(auth.get_current_user)):
    topic = _topic_or_404(topic_id)
    
    if not permissions.can_reply(user, topic, replies_service.get_topic_member_ids(topic_id)):
        raise HTTPException(status_code = status.HTTP_403_FORBIDDEN, detail = 'You cannot reply to this topic!')
    
    reply = Reply(topic_id=topic_id, author_id=user.user_id, content=body.content)
    return replies_service.create(reply)


@replies_router.put('/replies/{reply_id}')
def update_reply(reply_id: int, body: ReplyUpdate, user: User = Depends(auth.get_current_user)):
    reply = _reply_or_404(reply_id)

    if not permissions.can_edit_reply(user, reply):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='You cannot edit this reply!')

    topic = _topic_or_404(reply.topic_id)
    if not permissions.can_view_topic(user, topic, replies_service.get_topic_member_ids(reply.topic_id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='You cannot access this topic!')

    return replies_service.update(reply_id, body.content)

@replies_router.delete('/replies/{reply_id}', status_code=status.HTTP_204_NO_CONTENT)
def delete_reply(reply_id: int, user: User = Depends(auth.get_current_user)):
    reply = _reply_or_404(reply_id)

    if not permissions.can_delete_reply(user, reply):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='You cannot delete this reply!')

    topic = _topic_or_404(reply.topic_id)
    if not permissions.can_view_topic(user, topic, replies_service.get_topic_member_ids(reply.topic_id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='You cannot access this topic!')

    replies_service.delete(reply_id)
    
@replies_router.get('/replies/{reply_id}/votes')
def get_votes(reply_id: int, user: User | None = Depends(auth.get_viewer)):
    reply = _reply_or_404(reply_id)
    topic = _topic_or_404(reply.topic_id)
    
    if not permissions.can_view_topic(user, topic, replies_service.get_topic_member_ids(reply.topic_id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail = 'You cannot access this topic!')
    return votes_service.count_votes(reply_id)


@replies_router.put('/replies/{reply_id}/votes')
def vote_reply(reply_id : int, body: VoteCreate, user: User = Depends(auth.get_current_user)):
    reply = _reply_or_404(reply_id)
    
    if reply.author_id == user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail = 'You cannot vote for your own reply!')
    topic = _topic_or_404(reply.topic_id)
    if not permissions.can_vote(user, topic, replies_service.get_topic_member_ids(reply.topic_id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail = 'You cannot vote for this reply!')
    
    votes_service.vote(user.user_id, reply_id, body.vote)
    return votes_service.count_votes(reply_id)


@replies_router.delete('/replies/{reply_id}/votes', status_code=204)
def delete_vote(reply_id: int, user: User = Depends(auth.get_current_user)):
    _reply_or_404(reply_id)
    if votes_service.get_vote(user.user_id, reply_id) is None:
        raise HTTPException(status_code=404, detail='Vote not found')
    votes_service.remove_vote(user.user_id, reply_id)
    
@replies_router.get('/users/{user_id}/replies')
def get_user_replies(user_id : int):
    return replies_service.get_public_by_author(user_id)

def _check_topic_author(user, topic):
    if not permissions.can_choose_best_reply(user, topic):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Only the topic author can manage the best reply!')


@replies_router.get('/topics/{topic_id}/best-reply')
def get_best_reply(topic_id: int, user: User | None = Depends(auth.get_viewer)):
    topic = _topic_or_404(topic_id)
    if not permissions.can_view_topic(user, topic, replies_service.get_topic_member_ids(topic_id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='You cannot access this topic!')
    reply = replies_service.get_best_reply(topic_id)
    if reply is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='This topic has no best reply!')
    return reply


@replies_router.put('/topics/{topic_id}/best-reply')
def set_best_reply(topic_id: int, body: BestReplyCreate, user: User = Depends(auth.get_current_user)):
    topic = _topic_or_404(topic_id)
    _check_topic_author(user, topic)
    if not replies_service.belongs_to_topic(body.reply_id, topic_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='This reply does not belong to the topic!')
    replies_service.set_best_reply(topic_id, body.reply_id)
    return replies_service.get_best_reply(topic_id)


@replies_router.delete('/topics/{topic_id}/best-reply', status_code=status.HTTP_204_NO_CONTENT)
def delete_best_reply(topic_id: int, user: User = Depends(auth.get_current_user)):
    topic = _topic_or_404(topic_id)
    _check_topic_author(user, topic)
    if replies_service.get_best_reply(topic_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='This topic has no best reply!')
    replies_service.remove_best_reply(topic_id)