import os

import requests
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from models import Base, ScamReport

DATABASE_URL = os.environ["DATABASE_URL"]

QUERY = """
query GetReports($first: Float) {
  reports(first: $first) {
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


def fetch_reports(n=100):
    resp = requests.post(
        "https://chainabuse.com/api/graphql-proxy",
        json={"operationName": "GetReports", "variables": {"first": n}, "query": QUERY},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["data"]["reports"]["edges"]


def main():
    engine = create_engine(DATABASE_URL)
    Base.metadata.create_all(engine)

    edges = fetch_reports()
    inserted = 0
    with Session(engine) as session:
        for edge in edges:
            node = edge["node"]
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
            inserted += result.rowcount
        session.commit()

    print(f"fetched {len(edges)}, inserted {inserted} new")


if __name__ == "__main__":
    main()
