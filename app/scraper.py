import os
from datetime import datetime

import requests
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from models import Base, ScamReport

DATABASE_URL = os.environ["DATABASE_URL"]

PAGE_SIZE = 50  # server-enforced cap regardless of requested "first"
MAX_PAGES = 20  # safety cap: bounds first-ever run (empty table) to 1000 rows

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


def parse_created_at(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main():
    engine = create_engine(DATABASE_URL)
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        last_seen = session.execute(select(func.max(ScamReport.reported_at))).scalar()

        cursor = None
        total_fetched = 0
        total_inserted = 0

        for _ in range(MAX_PAGES):
            edges, page_info = fetch_page(after=cursor)
            if not edges:
                break

            caught_up = False
            for edge in edges:
                node = edge["node"]
                created_at = parse_created_at(node["createdAt"])
                if last_seen is not None and created_at <= last_seen:
                    caught_up = True
                    break

                total_fetched += 1
                addr = node["addresses"][0] if node["addresses"] else {}
                stmt = (
                    insert(ScamReport)
                    .values(
                        id=node["id"],
                        description=node["description"],
                        reported_at=node["createdAt"],
                        reported_domain=addr.get("domain"),
                        reported_address=addr.get("address"),
                        chain=addr.get("chain"),
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )
                result = session.execute(stmt)
                total_inserted += result.rowcount

            if caught_up or not page_info["hasNextPage"]:
                break
            cursor = page_info["endCursor"]

        session.commit()

    print(f"fetched {total_fetched}, inserted {total_inserted} new")


if __name__ == "__main__":
    main()
