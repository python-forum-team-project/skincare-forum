from pydantic import BaseModel, Field, EmailStr, StringConstraints, ConfigDict, field_validator
from typing import Literal, Annotated


class Role:
    USER = 'user'
    ADMIN = 'admin'
    MODERATOR = 'moderator'
    OWNER = 'owner'

USERNAME = Annotated[str,StringConstraints(min_length=2, max_length=16)]

class User(BaseModel):
    user_id: int
    username: USERNAME
    role_name: str
    is_blocked: bool

    def is_admin(self) -> bool:
        return self.role_name in (Role.ADMIN, Role.OWNER)

    def is_owner(self) -> bool:
        return self.role_name == Role.OWNER

    @classmethod
    def from_query_result(cls, user_id, username, role_name, is_blocked):
        return cls(
            user_id=user_id,
            username=username,
            role_name=role_name,
            is_blocked=is_blocked
        )


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(min_length=2, max_length=32)
    last_name: str = Field(min_length=2, max_length=32)
    email: EmailStr
    username: USERNAME
    password: str = Field(min_length=8, max_length=128)

    @field_validator("first_name", "last_name", "username", mode="before")
    @classmethod
    def strip_spaces(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class UserProfile(User):
    first_name: str = Field(min_length=2, max_length=32)
    last_name: str = Field(min_length=2, max_length=32)
    email: EmailStr
    is_email_verified: bool = False
    is_deleted: bool = False
    avatar_url: str | None = None

    @classmethod
    def from_query_result(cls, user_id, username, role_name, is_blocked, first_name, last_name, email, is_email_verified, avatar_url=None):
        return cls(
            user_id=user_id,
            username=username,
            role_name=role_name,
            is_blocked=is_blocked,
            first_name=first_name,
            last_name=last_name,
            email=email,
            is_email_verified=is_email_verified,
            avatar_url=avatar_url
        )


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=2, max_length=32)
    last_name: str | None = Field(default=None, min_length=2, max_length=32)
    email: EmailStr | None = None

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def strip_spaces(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

class LoginData(BaseModel):
    username: USERNAME
    password: str

    @field_validator("username", mode="before")
    @classmethod
    def strip_spaces(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class PasswordUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    current_password: str = Field(min_length=1, repr=False)
    new_password: str = Field(min_length=8, max_length=128, repr=False)
    confirm_password: str = Field(min_length=1, repr=False)


class BlockUpdate(BaseModel):
    is_blocked: bool


class RoleUpdate(BaseModel):
    role_name: Literal['user', 'admin', 'moderator', 'owner']


class EmailVerification(BaseModel):
    token: str = Field(min_length=43, max_length=43)


class EmailResend(BaseModel):
    email: EmailStr


class ForgotPassword(BaseModel):
    email: EmailStr


class ResetPassword(BaseModel):
    token: str = Field(min_length=43, max_length=43)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)