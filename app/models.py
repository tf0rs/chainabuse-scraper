from sqlalchemy import Column, DateTime, ForeignKey, Integer, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class ScamReport(Base):
    __tablename__ = "scam_reports"

    id = Column(UUID(as_uuid=True), primary_key=True)
    description = Column(Text)
    reported_at = Column(DateTime(timezone=True))
    scraped_at = Column(DateTime(timezone=True), server_default=func.now())

    addresses = relationship("ScamReportAddress", back_populates="report")


class ScamReportAddress(Base):
    __tablename__ = "scam_report_addresses"
    __table_args__ = (UniqueConstraint("report_id", "address", "domain", "chain"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_id = Column(UUID(as_uuid=True), ForeignKey("scam_reports.id"), nullable=False)
    address = Column(Text, nullable=False, server_default="")
    domain = Column(Text, nullable=False, server_default="")
    chain = Column(Text, nullable=False, server_default="")

    report = relationship("ScamReport", back_populates="addresses")


class ScraperOffset(Base):
    __tablename__ = "scraper_offsets"

    scraper_name = Column(Text, primary_key=True)
    last_report_id = Column(UUID(as_uuid=True))
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
