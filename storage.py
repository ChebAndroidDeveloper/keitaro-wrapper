import os

from sqlalchemy import JSON, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

db_url = os.getenv("DATABASE_URL", "sqlite:///keitaro.db")
engine = create_engine(db_url)


class Base(DeclarativeBase):
    pass


class EditorStream(Base):
    __tablename__ = "editor_streams"

    stream_id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(index=True)
    published: Mapped[list] = mapped_column(JSON)
    draft: Mapped[list] = mapped_column(JSON)
    remote_signature: Mapped[list] = mapped_column(JSON)


class DemoTracker(Base):
    __tablename__ = "demo_tracker"

    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)
