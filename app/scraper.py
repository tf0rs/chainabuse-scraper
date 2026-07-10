import os
from typing import NamedTuple

import requests
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from models import Base, ScamReport, ScamReportAddress, ScamReportDomain, ScraperOffset

DATABASE_URL = os.environ["DATABASE_URL"]
RESET_OFFSET = os.environ.get("RESET_OFFSET", "").lower() == "true"
MIGRATE = os.environ.get("MIGRATE", "").lower() == "true"

SCRAPER_NAME = "chainabuse"
PAGE_SIZE = 50  # server-enforced cap regardless of requested "first"
MAX_PAGES = 20  # safety cap: bounds first-ever run (empty offset) to 1000 rows

QUERY = """
query GetReports($first: Float, $after: String) {
  reports(first: $first, after: $after) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        createdAt
        description
        addresses {
          address
          chain
          domain
        }
      }
    }
  }
}
"""


class FetchResult(NamedTuple):
    newest_id: str | None
    newest_reported_at: str | None
    total_fetched: int
    total_reports_inserted: int
    total_addresses_inserted: int
    total_domains_inserted: int


def fetch_page(after=None):
    resp = requests.post(
        "https://chainabuse.com/api/graphql-proxy",
        json={
            "operationName": "GetReports",
            "variables": {"first": PAGE_SIZE, "after": after},
            "query": QUERY,
        },
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    resp.raise_for_status()
    reports = resp.json()["data"]["reports"]
    return reports["edges"], reports["pageInfo"]


def get_last_report_id(session, reset_offset):
    if reset_offset:
        session.execute(delete(ScraperOffset).where(ScraperOffset.scraper_name == SCRAPER_NAME))
        return None
    last_report_id = session.execute(
        select(ScraperOffset.last_report_id).where(ScraperOffset.scraper_name == SCRAPER_NAME)
    ).scalar()
    # column is UUID(as_uuid=True); node["id"] from the API is a plain string
    return str(last_report_id) if last_report_id is not None else None


def split_page(edges, last_report_id):
    """Split a page's edges into rows to insert, stopping at last_report_id."""
    report_rows = []
    address_rows = []
    domain_rows = []
    caught_up = False
    for edge in edges:
        node = edge["node"]
        if node["id"] == last_report_id:
            caught_up = True
            break

        report_rows.append(
            {
                "id": node["id"],
                "description": node["description"],
                "reported_at": node["createdAt"],
            }
        )
        for addr in node["addresses"]:
            if addr.get("address"):
                address_rows.append({"report_id": node["id"], "address": addr["address"], "chain": addr.get("chain")})
            if addr.get("domain"):
                domain_rows.append({"report_id": node["id"], "domain": addr["domain"]})

    return report_rows, address_rows, domain_rows, caught_up


def insert_page(session, report_rows, address_rows, domain_rows):
    reports_inserted = addresses_inserted = domains_inserted = 0

    if report_rows:
        stmt = insert(ScamReport).values(report_rows).on_conflict_do_nothing(index_elements=["id"])
        reports_inserted = session.execute(stmt).rowcount

    if address_rows:
        addr_stmt = (
            insert(ScamReportAddress)
            .values(address_rows)
            .on_conflict_do_nothing(index_elements=["report_id", "address"])
        )
        addresses_inserted = session.execute(addr_stmt).rowcount

    if domain_rows:
        domain_stmt = (
            insert(ScamReportDomain)
            .values(domain_rows)
            .on_conflict_do_nothing(index_elements=["report_id", "domain"])
        )
        domains_inserted = session.execute(domain_stmt).rowcount

    return reports_inserted, addresses_inserted, domains_inserted


def fetch_new_reports(session, last_report_id):
    cursor = None
    newest_id = None
    newest_reported_at = None
    total_fetched = 0
    total_reports_inserted = 0
    total_addresses_inserted = 0
    total_domains_inserted = 0

    for _ in range(MAX_PAGES):
        edges, page_info = fetch_page(after=cursor)
        if not edges:
            break

        if newest_id is None:
            newest_id = edges[0]["node"]["id"]
            newest_reported_at = edges[0]["node"]["createdAt"]

        report_rows, address_rows, domain_rows, caught_up = split_page(edges, last_report_id)
        total_fetched += len(report_rows)

        reports_inserted, addresses_inserted, domains_inserted = insert_page(
            session, report_rows, address_rows, domain_rows
        )
        total_reports_inserted += reports_inserted
        total_addresses_inserted += addresses_inserted
        total_domains_inserted += domains_inserted

        if caught_up or not page_info["hasNextPage"]:
            break
        cursor = page_info["endCursor"]

    return FetchResult(
        newest_id=newest_id,
        newest_reported_at=newest_reported_at,
        total_fetched=total_fetched,
        total_reports_inserted=total_reports_inserted,
        total_addresses_inserted=total_addresses_inserted,
        total_domains_inserted=total_domains_inserted,
    )


def update_offset(session, newest_id, newest_reported_at):
    if newest_id is None:
        return
    stmt = (
        insert(ScraperOffset)
        .values(scraper_name=SCRAPER_NAME, last_report_id=newest_id, updated_at=newest_reported_at)
        .on_conflict_do_update(
            index_elements=["scraper_name"],
            set_={"last_report_id": newest_id, "updated_at": newest_reported_at},
        )
    )
    session.execute(stmt)


def main():
    engine = create_engine(DATABASE_URL)

    if MIGRATE:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS scam_report_addresses"))

    Base.metadata.create_all(engine)

    with Session(engine) as session:
        last_report_id = get_last_report_id(session, RESET_OFFSET)
        result = fetch_new_reports(session, last_report_id)
        update_offset(session, result.newest_id, result.newest_reported_at)
        session.commit()

    print(
        f"fetched {result.total_fetched} reports, "
        f"inserted {result.total_reports_inserted} new reports, "
        f"{result.total_addresses_inserted} new addresses, "
        f"{result.total_domains_inserted} new domains"
    )


if __name__ == "__main__":
    main()
