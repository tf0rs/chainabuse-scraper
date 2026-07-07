import os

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


def main():
    engine = create_engine(DATABASE_URL)

    if MIGRATE:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS scam_report_addresses"))

    Base.metadata.create_all(engine)

    with Session(engine) as session:
        if RESET_OFFSET:
            session.execute(delete(ScraperOffset).where(ScraperOffset.scraper_name == SCRAPER_NAME))
            last_report_id = None
        else:
            last_report_id = session.execute(
                select(ScraperOffset.last_report_id).where(ScraperOffset.scraper_name == SCRAPER_NAME)
            ).scalar()
            # column is UUID(as_uuid=True); node["id"] from the API is a plain string
            if last_report_id is not None:
                last_report_id = str(last_report_id)

        cursor = None
        newest_id = None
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

            caught_up = False
            report_rows = []
            address_rows = []
            domain_rows = []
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
                        address_rows.append(
                            {
                                "report_id": node["id"],
                                "address": addr["address"],
                                "chain": addr.get("chain"),
                            }
                        )
                    if addr.get("domain"):
                        domain_rows.append({"report_id": node["id"], "domain": addr["domain"]})

            total_fetched += len(report_rows)

            if report_rows:
                stmt = insert(ScamReport).values(report_rows).on_conflict_do_nothing(index_elements=["id"])
                result = session.execute(stmt)
                total_reports_inserted += result.rowcount

            if address_rows:
                addr_stmt = (
                    insert(ScamReportAddress)
                    .values(address_rows)
                    .on_conflict_do_nothing(index_elements=["report_id", "address"])
                )
                result = session.execute(addr_stmt)
                total_addresses_inserted += result.rowcount

            if domain_rows:
                domain_stmt = (
                    insert(ScamReportDomain)
                    .values(domain_rows)
                    .on_conflict_do_nothing(index_elements=["report_id", "domain"])
                )
                result = session.execute(domain_stmt)
                total_domains_inserted += result.rowcount

            if caught_up or not page_info["hasNextPage"]:
                break
            cursor = page_info["endCursor"]

        if newest_id is not None:
            stmt = (
                insert(ScraperOffset)
                .values(scraper_name=SCRAPER_NAME, last_report_id=newest_id)
                .on_conflict_do_update(
                    index_elements=["scraper_name"],
                    set_={"last_report_id": newest_id},
                )
            )
            session.execute(stmt)

        session.commit()

    print(
        f"fetched {total_fetched} reports, "
        f"inserted {total_reports_inserted} new reports, "
        f"{total_addresses_inserted} new addresses, "
        f"{total_domains_inserted} new domains"
    )


if __name__ == "__main__":
    main()
