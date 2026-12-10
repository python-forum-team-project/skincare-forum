from data.models.topics import TopicResponse, TopicCreate, Topic, TopicUpdate, TopicListItem, TopicMember, TopicReply
from data.models.user import User
from data.database import read_query, insert_query, update_query
from common import permissions, errors
from services.users_service import get_user_by_id


#GET
def get_topic_by_id(id: int, user: User | None):
    topic_model = _get_topic_model(id)
    if not topic_model:
        return errors.TOPIC_NOT_FOUND

    member_ids = _get_topic_member_ids(id)
    if not permissions.can_view_topic(user, topic_model, member_ids):
        if user is None:
            return errors.LOGIN_REQUIRED
        return errors.CANNOT_VIEW_TOPIC

    topic = read_query('''
    SELECT
        t.topic_id,
        u.username AS `author`,
        t.title,
        t.content,
        t.created_at,
        t.is_locked,
        t.is_private,
        ro.role_name,
        u.avatar_url
    FROM topics AS t
    JOIN users AS u ON t.author_id = u.user_id
    JOIN roles AS ro ON ro.role_id = u.role_id
    WHERE t.topic_id = ?
    ''', (id,))

    if not topic:
        return errors.TOPIC_NOT_FOUND

    topic_replies = read_query('''
    SELECT
        r.reply_id,
        r.topic_id,
        r.author_id,
        r.content,
        r.created_at,
        u.username,
        ro.role_name,
        u.avatar_url,
        (SELECT COUNT(*) FROM reply_votes AS v WHERE v.reply_id = r.reply_id AND v.vote = 1) AS likes,
        (SELECT COUNT(*) FROM reply_votes AS v WHERE v.reply_id = r.reply_id AND v.vote = -1) AS dislikes
    FROM replies AS r
    JOIN users AS u ON u.user_id = r.author_id
    JOIN roles AS ro ON ro.role_id = u.role_id
    WHERE r.topic_id = ?
    ORDER BY r.created_at, r.reply_id
    ''', (id,))

    all_topic_replies = [TopicReply.from_query_result(*row) for row in topic_replies]

    return TopicResponse.from_query_results(*topic[0], replies=all_topic_replies)


#POST
def create_topic(topic: TopicCreate, author: User):
    if not permissions.can_create_topic(author):
        return errors.USER_IS_BLOCKED


    new_topic_id = insert_query('''
    INSERT INTO `topics` (author_id, title, content, is_private)
    VALUES
        (?, ?, ?, ?)
    ''', (author.user_id, topic.title, topic.content, topic.is_private))

    return get_topic_by_id(new_topic_id, author)


#PUT
def update_topic(topic_id: int, updated_topic: TopicUpdate, user: User):
    topic = _get_topic_model(topic_id)

    if not topic:
        return errors.TOPIC_NOT_FOUND

    if not permissions.can_edit_topic(user, topic):
        return errors.CANNOT_EDIT_TOPIC

    update_query('''
    UPDATE topics
    SET 
        title = ?,
        content = ?
    WHERE topic_id = ?
    ''', (updated_topic.title, updated_topic.content, topic_id))

    return get_topic_by_id(topic_id, user)


#DELETE
def delete_topic(topic_id: int, user: User):
     topic = _get_topic_model(topic_id)

     if not topic:
        return errors.TOPIC_NOT_FOUND

     if not permissions.can_delete_topic(user, topic):
         return errors.CANNOT_DELETE_TOPIC

     update_query('''
     DELETE FROM `topics` WHERE topic_id = ?
     ''', (topic_id,))


# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # 


def set_topic_lock(topic_id: int, is_locked, user: User):
    topic = _get_topic_model(topic_id)
    if not topic:
        return errors.TOPIC_NOT_FOUND

    if not permissions.can_lock_topic(user):
        return errors.CANNOT_LOCK_TOPIC

    update_query('''
    UPDATE topics
    SET is_locked = ?
    WHERE topic_id = ?
    ''', (is_locked, topic_id))

    return get_topic_by_id(topic_id, user)






SORT_OPTIONS = {
    'newest':  't.created_at DESC, t.topic_id DESC',
    'oldest':  't.created_at ASC, t.topic_id ASC',
    'replies': 'reply_count DESC, t.topic_id DESC',
}


def get_all_topics(search=None, sort='newest', page=1, limit=10, user=None):

    where = []
    params = []

    if search:
        where.append('(t.title LIKE ? OR t.content LIKE ?)')
        params.extend([f'%{search}%', f'%{search}%'])

    if user is None:
        where.append('t.is_private = FALSE')
    elif not user.is_admin():
        where.append('''(t.is_private = FALSE
                         OR t.author_id = ?
                         OR t.topic_id IN (SELECT tm.topic_id
                                           FROM topic_members AS tm
                                           WHERE tm.user_id = ?))''')
        params.extend([user.user_id, user.user_id])


    where_sql = ('WHERE ' + ' AND '.join(where)) if where else ''
    order_sql = SORT_OPTIONS[sort]

    offset = (page - 1) * limit
    params.extend([limit, offset])



    all_topics = read_query(f'''
    SELECT 
        t.topic_id,
        u.username as author,
        t.title,
        t.created_at,
        t.is_locked,
        t.is_private,
        COUNT(r.reply_id) AS reply_count
    FROM topics as t
    JOIN users AS u ON u.user_id = t.author_id
    LEFT JOIN replies AS r ON r.topic_id = t.topic_id
    {where_sql}
    GROUP BY t.topic_id
    ORDER BY {order_sql}
    LIMIT ? OFFSET ?
    ''', tuple(params))

    return [TopicListItem.from_query_results(*row) for row in all_topics]


def get_user_topics(user_id: int, public_only: bool = False) -> list[TopicListItem]:
    public_filter = 'AND t.is_private = FALSE' if public_only else ''
    topics = read_query(f'''
    SELECT t.topic_id, u.username, t.title, t.created_at, t.is_locked, t.is_private,
           (SELECT COUNT(*) FROM replies AS r WHERE r.topic_id = t.topic_id) AS reply_count
    FROM topics AS t
    JOIN users AS u ON u.user_id = t.author_id
    WHERE t.author_id = ? {public_filter}
    ORDER BY t.created_at DESC, t.topic_id DESC
    ''', (user_id,))

    return [TopicListItem.from_query_results(*row) for row in topics]


def set_topic_privacy(topic_id: int, is_private, user: User):
    topic = _get_topic_model(topic_id)
    if not topic:
        return errors.TOPIC_NOT_FOUND

    if not permissions.can_change_privacy(user, topic):
        return errors.CANNOT_CHANGE_PRIVACY

    update_query('''
    UPDATE topics
    SET is_private = ?
    WHERE topic_id = ?
    ''', (is_private, topic_id))

    return get_topic_by_id(topic_id, user)


def get_topic_members(topic_id: int, user: User | None):
    topic = _get_topic_model(topic_id)
    
    if not topic:
        return errors.TOPIC_NOT_FOUND

    if not topic.is_private:
        return errors.TOPIC_IS_PUBLIC
    
    member_ids = _get_topic_member_ids(topic_id)

    if not permissions.can_view_topic(user, topic, member_ids):
        if user is None:
            return errors.LOGIN_REQUIRED
        return errors.CANNOT_VIEW_TOPIC

    return _fetch_topic_members(topic_id)



def add_topic_member(topic_id: int, user: User, new_member_id: int):
    topic = _get_topic_model(topic_id)

    if not topic:
        return errors.TOPIC_NOT_FOUND

    if not topic.is_private:
        return errors.TOPIC_IS_PUBLIC
    
    if not permissions.can_manage_members(user, topic):
        return errors.CANNOT_MANAGE_MEMBERS

    if not get_user_by_id(new_member_id): 
        return errors.USER_NOT_FOUND

    if topic.author_id == new_member_id:
        return errors.AUTHOR_IS_ALREADY_A_MEMBER

    member_ids = _get_topic_member_ids(topic_id)

    if new_member_id in member_ids:
        return errors.ALREADY_A_MEMBER

    insert_query('''
    INSERT INTO topic_members (topic_id, user_id)
    VALUES (?, ?)
    ''', (topic_id, new_member_id))

    return _fetch_topic_members(topic_id)


def remove_topic_member(topic_id: int, user: User, member_id: int):
    topic = _get_topic_model(topic_id)
    if not topic:
        return errors.TOPIC_NOT_FOUND
    
    if not permissions.can_remove_member(user, topic, member_id):
        return errors.CANNOT_MANAGE_MEMBERS

    member_ids = _get_topic_member_ids(topic_id)

    if member_id not in member_ids:
        return errors.NOT_A_MEMBER

    update_query('''
    DELETE FROM topic_members 
    WHERE topic_id = ? AND user_id = ?
    ''', (topic_id, member_id))










def get_topic_permissions(topic_id: int, user: User | None) -> dict:
    no_permissions = {'can_edit_topic': False, 'can_delete_topic': False, 'can_lock_topic': False,
                      'can_change_privacy': False, 'can_reply': False, 'can_manage_members': False,
                      'can_choose_best_reply': False, 'can_vote': False}

    topic = _get_topic_model(topic_id)
    if topic is None or user is None:
        return no_permissions

    member_ids = _get_topic_member_ids(topic_id)

    return {'can_edit_topic': permissions.can_edit_topic(user, topic),
            'can_delete_topic': permissions.can_delete_topic(user, topic),
            'can_lock_topic': permissions.can_lock_topic(user),
            'can_change_privacy': permissions.can_change_privacy(user, topic),
            'can_reply': permissions.can_reply(user, topic, member_ids),
            'can_manage_members': permissions.can_manage_members(user, topic),
            'can_choose_best_reply': permissions.can_choose_best_reply(user, topic),
            'can_vote': permissions.can_vote(user, topic, member_ids)}


def get_reply_permissions(replies: list, user: User | None) -> dict:
    # reply_id -> what this user may do with that reply. The rules are C's, from permissions.py.
    return {reply.reply_id: {'can_edit': permissions.can_edit_reply(user, reply),
                             'can_delete': permissions.can_delete_reply(user, reply)}
            for reply in replies}


def get_topics_count() -> int:
    result = read_query("SELECT COUNT(*) FROM topics")

    return result[0][0]


def _get_topic_model(topic_id: int) -> Topic | None:
    rows = read_query('''
        SELECT topic_id, author_id, title, content, is_private, is_locked
        FROM topics WHERE topic_id = ?''', (topic_id,))
    return next((Topic.from_query_result(*row) for row in rows), None)


def _get_topic_member_ids(topic_id: int) -> list[int]:
    rows = read_query('''
        SELECT user_id
        FROM topic_members
        WHERE topic_id = ?
    ''', (topic_id,))

    return [row[0] for row in rows]

def _fetch_topic_members(topic_id: int) -> list[TopicMember]:
    members = read_query('''
    SELECT 
        u.user_id,
        u.username
    FROM users as u
    JOIN topic_members as tm on tm.user_id = u.user_id
    WHERE tm.topic_id = ?
    ORDER BY u.username
    ''', (topic_id,))

    return [TopicMember.from_query_results(*row) for row in members]