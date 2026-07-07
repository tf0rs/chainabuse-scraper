from sqlalchemy import Column, DateTime, ForeignKey, Text, func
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
    domains = relationship("ScamReportDomain", back_populates="report")


class ScamReportAddress(Base):
    __tablename__ = "scam_report_addresses"

    report_id = Column(UUID(as_uuid=True), ForeignKey("scam_reports.id"), primary_key=True)
    address = Column(Text, primary_key=True)
    chain = Column(Text)

    report = relationship("ScamReport", back_populates="addresses")


class ScamReportDomain(Base):
    __tablename__ = "scam_report_domains"

    report_id = Column(UUID(as_uuid=True), ForeignKey("scam_reports.id"), primary_key=True)
    domain = Column(Text, primary_key=True)

    report = relationship("ScamReport", back_populates="domains")


class ScraperOffset(Base):
    __tablename__ = "scraper_offsets"

    scraper_name = Column(Text, primary_key=True)
    last_report_id = Column(UUID(as_uuid=True))
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
