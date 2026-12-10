from fastapi import APIRouter, HTTPException, status, Depends, Query
from services import topics_service
from data.models.topics import TopicCreate, TopicUpdate, TopicLock, TopicListItem, TopicPrivacy, TopicMember, AddMemberRequest
from data.models.user import User
from common import errors, auth
from typing import Literal
from services.ai_service import summarize_topic

topics_router = APIRouter(prefix='/topics', tags=['Topics'])


@topics_router.get('/{topic_id}')
def get_topic_by_id(topic_id: int, user: User | None = Depends(auth.get_viewer)):
    result = topics_service.get_topic_by_id(topic_id, user)

    if result == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=404, detail=f'Topic with ID: ({topic_id}) was not found!')
    if result == errors.LOGIN_REQUIRED:
        raise HTTPException(status_code=401, detail='Log in to view this topic')
    if result == errors.CANNOT_VIEW_TOPIC:
        raise HTTPException(status_code=403, detail='This topic is private')


    return result


@topics_router.post('', status_code=status.HTTP_201_CREATED)
def create_topic(topic: TopicCreate, author: User = Depends(auth.get_current_user)):
    new_topic = topics_service.create_topic(topic, author)

    if new_topic is errors.USER_IS_BLOCKED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=('This user is prohibited from creating new topics!'))

    return new_topic


@topics_router.put('/{topic_id}')
def update_topic(topic_id:int, updated_topic: TopicUpdate, user: User = Depends(auth.get_current_user)):
    topic_update = topics_service.update_topic(topic_id, updated_topic, user)

    if topic_update == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f'Topic with ID: ({topic_id}) was not found!')

    if topic_update == errors.CANNOT_EDIT_TOPIC:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=('You cannot edit this topic!'))

    return topic_update


@topics_router.delete('/{topic_id}', status_code=status.HTTP_204_NO_CONTENT)
def delete_topic(topic_id: int, user: User = Depends(auth.get_current_user)):
    result = topics_service.delete_topic(topic_id, user)

    if result == errors.CANNOT_DELETE_TOPIC:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=('You cannot delete this topic!'))
    
    if result == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f'Topic with ID: ({topic_id}) was not found!')



@topics_router.put('/{topic_id}/lock')
def set_topic_lock(topic_id: int, lock: TopicLock, user: User = Depends(auth.get_current_user)):
    result = topics_service.set_topic_lock(topic_id, lock.is_locked, user)

    if result == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f'Topic with ID: ({topic_id}) was not found!')

    if result == errors.CANNOT_LOCK_TOPIC:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Only admins can lock/unlock topics')

    return result


@topics_router.put('/{topic_id}/privacy')
def set_topic_privacy(topic_id: int, privacy: TopicPrivacy, user: User = Depends(auth.get_current_user)):
    result = topics_service.set_topic_privacy(topic_id, privacy.is_private, user)

    if result == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f'Topic with ID: ({topic_id}) was not found!')

    if result == errors.CANNOT_CHANGE_PRIVACY:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Only authors and admins can change privacy')

    return result


@topics_router.get('', response_model=list[TopicListItem])
def get_all_topics(
    search: str | None = None,
    sort: Literal['newest', 'oldest', 'replies'] = 'newest',
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    user: User | None = Depends(auth.get_viewer)

):
    result = topics_service.get_all_topics(search=search, sort=sort, page=page, limit=limit, user=user)

    return result


@topics_router.get('/{topic_id}/members', response_model=list[TopicMember])
def get_topic_members(topic_id: int, user: User | None = Depends(auth.get_viewer)):
    result = topics_service.get_topic_members(topic_id, user)

    if result == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f'Topic with ID: ({topic_id}) was not found!')

    if result == errors.TOPIC_IS_PUBLIC:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail='This topic is public')

    if result == errors.LOGIN_REQUIRED:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail='Log in to view this topic')

    if result == errors.CANNOT_VIEW_TOPIC:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail='This topic is private')

    return result


@topics_router.post('/{topic_id}/members', response_model=list[TopicMember],
                    status_code=status.HTTP_201_CREATED)
def add_topic_member(topic_id: int, body: AddMemberRequest, user: User = Depends(auth.get_current_user)):
    result = topics_service.add_topic_member(topic_id, user, body.user_id)

    if result == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f'Topic with ID: ({topic_id}) was not found!')

    if result == errors.TOPIC_IS_PUBLIC:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail='Members can only be added to private topics')

    if result == errors.CANNOT_MANAGE_MEMBERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail='Only the author or an admin can add members')

    if result == errors.USER_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f'User with ID: ({body.user_id}) was not found!')

    if result == errors.AUTHOR_IS_ALREADY_A_MEMBER:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail='The author already has access to their topic')

    if result == errors.ALREADY_A_MEMBER:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail='This user is already a member of the topic')

    return result


@topics_router.delete('/{topic_id}/members/{member_id}', status_code=status.HTTP_204_NO_CONTENT)
def remove_topic_member(topic_id: int, member_id: int, user: User = Depends(auth.get_current_user)):
    result = topics_service.remove_topic_member(topic_id, user, member_id)

    if result == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f'Topic with ID: ({topic_id}) was not found!')

    if result == errors.CANNOT_MANAGE_MEMBERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail='You can only remove yourself unless you are the author or an admin')

    if result == errors.NOT_A_MEMBER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f'User with ID: ({member_id}) is not a member of this topic')


@topics_router.post('/{topic_id}/summary', status_code=status.HTTP_200_OK)
def summarize_topic_endpoint(topic_id: int, user: User = Depends(auth.get_current_user)):
    summary, error = summarize_topic(topic_id, user)

    if error == errors.AI_ACCESS_DENIED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=errors.AI_ACCESS_DENIED)

    if error == errors.TOPIC_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f'Topic with ID: ({topic_id}) was not found!')

    if error == errors.AI_PRIVATE_TOPIC:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=errors.AI_PRIVATE_TOPIC)

    if error == errors.AI_NOT_ENOUGH_REPLIES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=errors.AI_NOT_ENOUGH_REPLIES)

    if error == errors.AI_EMPTY_DISCUSSION:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=errors.AI_EMPTY_DISCUSSION)

    if error == errors.AI_DISCUSSION_TOO_LONG:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=errors.AI_DISCUSSION_TOO_LONG)

    if error == errors.AI_RATE_LIMIT_REACHED:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail=errors.AI_RATE_LIMIT_REACHED)

    if error == errors.AI_UNAVAILABLE:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=errors.AI_UNAVAILABLE)

    if error is not None or summary is None:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail=errors.AI_SUMMARY_FAILED)

    return {'summary': summary}