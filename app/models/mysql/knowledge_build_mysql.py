from sqlalchemy import SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.mysql.base import Base


class KnowledgeBuildMySQL(Base):
    __tablename__ = "knowledge_build"
    __table_args__ = {"mysql_engine": "InnoDB"}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    es_index: Mapped[str] = mapped_column(String(255))
    column_collection: Mapped[str] = mapped_column(String(255))
    metric_collection: Mapped[str] = mapped_column(String(255))
