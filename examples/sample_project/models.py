"""Data models for the application.

Defines the core domain objects: User, Post, Comment.
"""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class User:
    """A registered user of the application."""
    id: int
    username: str
    email: str
    hashed_password: str
    is_active: bool = True


@dataclass
class Post:
    """A blog post created by a user."""
    id: int
    title: str
    body: str
    author_id: int
    created_at: datetime = field(default_factory=datetime.now)
    published: bool = False


@dataclass
class Comment:
    """A comment on a blog post."""
    id: int
    post_id: int
    author_id: int
    text: str
    created_at: datetime = field(default_factory=datetime.now)
