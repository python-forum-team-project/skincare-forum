from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from data.models.reply import Reply


class Topic(BaseModel):
    topic_id: int
    author_id: int
    title: str
    content: str
    is_private: bool
    is_locked: bool

    @classmethod
    def from_query_result(cls, topic_id, author_id, title, content, is_private, is_locked):
        return cls(
            topic_id=topic_id,
            author_id=author_id,
            title=title,
            content=content,
            is_private=is_private,
            is_locked=is_locked
        )



class TopicUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=16, max_length=128)
    content: str = Field(min_length=32, max_length=8192)


class TopicCreate(TopicUpdate):
    is_private: bool = False



class TopicReply(Reply):
    author: str
    author_role: str = 'user'
    author_avatar_url: str | None = None
    likes: int = 0
    dislikes: int = 0

    @classmethod
    def from_query_result(cls, reply_id, topic_id, author_id, content, created_at, author,
                          author_role='user', author_avatar_url=None, likes=0, dislikes=0):
        return cls(
            reply_id=reply_id,
            topic_id=topic_id,
            author_id=author_id,
            content=content,
            created_at=created_at,
            author=author,
            author_role=author_role,
            author_avatar_url=author_avatar_url,
            likes=likes,
            dislikes=dislikes)



class TopicResponse(BaseModel):
    id: int
    author: str
    title: str
    content: str
    created_at: datetime
    is_locked: bool
    is_private: bool
    author_role: str = 'user'
    author_avatar_url: str | None = None
    replies: list[TopicReply] = []

    @classmethod
    def from_query_results(cls, id, author, title, content, created_at, is_locked, is_private,
                           author_role='user', author_avatar_url=None, replies=()):
        return cls(id=id,
                   author=author,
                   title=title,
                   content=content,
                   created_at=created_at,
                   is_locked=is_locked,
                   is_private=is_private,
                   author_role=author_role,
                   author_avatar_url=author_avatar_url,
                   replies=list(replies)
                   )



class TopicLock(BaseModel):
    is_locked: bool

class TopicPrivacy(BaseModel):
    is_private: bool

class TopicListItem(BaseModel):
    id: int
    author: str
    title: str
    created_at: datetime
    is_locked: bool
    is_private: bool
    reply_count: int

    @classmethod
    def from_query_results(cls, id, author, title, created_at,is_locked, is_private, reply_count):
        return cls(id=id,
                   author=author,
                   title=title,
                   created_at=created_at,
                   is_locked=is_locked,
                   is_private=is_private,
                   reply_count=reply_count
        )


class TopicMember(BaseModel):
    user_id: int
    username: str

    @classmethod
    def from_query_results(cls, user_id, username):
        return cls(
            user_id=user_id,
            username=username
        )


class AddMemberRequest(BaseModel):
    user_id: int