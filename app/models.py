from sqlalchemy import Column, DateTime, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class ScamReport(Base):
    __tablename__ = "scam_reports"

    id = Column(UUID(as_uuid=True), primary_key=True)
    description = Column(Text)
    reported_at = Column(DateTime(timezone=True))
    reported_domain = Column(Text)
    reported_address = Column(Text)
    chain = Column(Text)
    scraped_at = Column(DateTime(timezone=True), server_default=func.now())


class ScraperOffset(Base):
    __tablename__ = "scraper_offsets"

    scraper_name = Column(Text, primary_key=True)
    last_report_id = Column(UUID(as_uuid=True))
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
