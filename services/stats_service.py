from services.users_service import get_all_users_count, get_active_users_count
from services.topics_service import get_topics_count
from services.replies_service import get_replies_count
from data.database import read_query
from services.sessions_service import get_online_users_count


def get_home_stats() -> dict:
    return {
        'users': get_all_users_count(),
        'active_users': get_active_users_count(),
        'topics': get_topics_count(),
        'replies': get_replies_count(),
        'online_users': get_online_users_count()
    }


def get_recent_topics():
    sql = '''
    SELECT t.topic_id, t.title, u.username AS author, t.created_at
    FROM topics t
    JOIN users u on u.user_id = t.author_id
    WHERE t.is_private = FALSE
    ORDER BY t.created_at DESC
    LIMIT 10
    '''
    data = read_query(sql)
    return [
        {
            'topic_id' : topic_id,
            'title': title,
            'author': author,
            'created_at': created_at
        }
        for topic_id, title, author, created_at in data
    ]
    
    
def get_topics_by_replies():
    sql = '''
    SELECT t.topic_id, t.title, u.username AS author, t.created_at, COUNT(r.reply_id) AS replies_count
    FROM topics t
    JOIN users u ON t.author_id = u.user_id
    LEFT JOIN replies r ON r.topic_id = t.topic_id
    WHERE t.is_private = FALSE
    GROUP BY t.topic_id, t.title, u.username, t.created_at
    ORDER BY replies_count DESC
    LIMIT 10
    '''
    data = read_query(sql)
    return [
        {
            'topic_id': topic_id,
            'title': title,
            'author': username,
            'created_at': created_at,
            'replies_count': replies_count
        } for topic_id, title, username, created_at, replies_count in data
    ]


def get_top_users():
    sql = '''
    SELECT u.user_id, u.username, SUM(v.vote =1) AS likes, SUM(v.vote = -1) AS dislikes, SUM(v.vote =1 ) / COUNT(v.vote) AS likes_ratio, u.avatar_url
    FROM users u
    JOIN replies r ON r.author_id = u.user_id
    JOIN topics t ON t.topic_id = r.topic_id
    JOIN reply_votes v on v.reply_id = r.reply_id
    WHERE t.is_private = FALSE
    GROUP BY u.username, u.user_id, u.avatar_url
    ORDER BY likes_ratio DESC, likes DESC
    LIMIT 10
    '''
    
    data = read_query(sql)
    return [
        {
            'user_id' : user_id,
            'username' : username,
            'likes' : int(likes),
            'dislikes' : int(dislikes),
            'likes_ratio' : round(float(likes_ratio), 2),
            'avatar_url' : avatar_url
        }
        for user_id, username, likes, dislikes, likes_ratio, avatar_url in data
    ]
    