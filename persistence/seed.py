"""Validate the official v1 catalogue before touching an application table."""

import argparse
import csv
import hashlib
import json
import re
import tempfile
import zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from persistence.database import maintenance_engine
from persistence.models import ALLERGENS, CATEGORIES, CITIES, Dish, Restaurant


def read_rows(directory, name, expected_ids):
    rows = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"), parse_float=Decimal)
    if not isinstance(rows, list) or len(rows) != len(expected_ids):
        raise ValueError(f"Wrong {name} count")

    # Convert JSON to the documented CSV spelling. In particular, the string
    # 'False' must never be interpreted as a truthy boolean.
    by_id = {}
    for row in rows:
        key = row["id"]
        if key not in expected_ids or key in by_id:
            raise ValueError(f"Unexpected or duplicate {name} ID {key}")
        by_id[key] = {k: ";".join(v) if isinstance(v, list) else str(v) for k, v in row.items()}
    with (directory / f"{name}.csv").open(encoding="utf-8", newline="") as source:
        for record in csv.DictReader(source):
            key = record["id"]
            if by_id.pop(key, None) != record:
                raise ValueError(f"CSV/JSON mismatch in {name} at {key}")
    if by_id:
        raise ValueError(f"Missing CSV records in {name}")
    return rows


def number(value, low, high, places):
    return (
        type(value) in (int, Decimal)
        and low <= value <= high
        and value == round(Decimal(value), places)
    )


def validate(directory: Path):
    ids = {f"R{i:03}" for i in range(1, 121)}
    restaurants = read_rows(directory, "restaurants", ids)
    dishes = read_rows(directory, "dishes", {f"D{i:04}" for i in range(1, 3001)})
    if Counter(r["city"] for r in restaurants) != {c: 20 for c in CITIES}:
        raise ValueError("Expected 20 restaurants per city")
    if Counter(d["restaurant_id"] for d in dishes) != {r: 25 for r in ids}:
        raise ValueError("Expected 25 dishes per restaurant")

    for row in restaurants + dishes:
        if (
            not isinstance(row["name"], str)
            or not row["name"].strip()
            or not number(row["rating"], 0, 5, 1)
        ):
            raise ValueError(f"Invalid name or rating at {row['id']}")
    for r in restaurants:
        if not (
            all(
                isinstance(r[k], str) and r[k].strip()
                for k in ("description", "cuisine", "open_hours")
            )
            and re.fullmatch(
                r"(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d", r["open_hours"]
            )
            and number(r["lat"], -90, 90, 7)
            and number(r["lng"], -180, 180, 7)
            and type(r["is_open"]) is bool
            and type(r["price_band"]) is int
            and 1 <= r["price_band"] <= 4
        ):
            raise ValueError(f"Invalid restaurant {r['id']}")
        r["latitude"], r["longitude"] = r.pop("lat"), r.pop("lng")
        r["raw_description"] = r.pop("description")

    for d in dishes:
        if not (
            d["veg_type"] in CATEGORIES
            and type(d["jain_friendly"]) is bool
            and (not d["jain_friendly"] or d["veg_type"] == "veg")
            and isinstance(d["allergens"], list)
            and all(a in ALLERGENS for a in d["allergens"])
            and type(d["spice_level"]) is int
            and 0 <= d["spice_level"] <= 5
            and type(d["prep_minutes"]) is int
            and 0 <= d["prep_minutes"] <= 2**31 - 1
            and type(d["price"]) is int
            and 0 <= d["price"] <= (2**63 - 1) // 100
        ):
            raise ValueError(f"Invalid dish {d['id']}")
        d["price_paise"] = d.pop("price") * 100
    return restaurants, dishes


def seed(engine, directory: Path):
    restaurants, dishes = validate(directory)
    with engine.begin() as connection:
        for model, rows in [(Restaurant, restaurants), (Dish, dishes)]:
            stmt = insert(model)
            fields = {c.name: c for c in stmt.excluded if c.name != "id"}
            upsert = stmt.on_conflict_do_update(index_elements=["id"], set_=fields)
            # Group rows into one SQL statement per batch, even across a remote tunnel.
            for i in range(0, len(rows), 250):
                connection.execute(upsert.values(rows[i : i + 250]))
            if set(connection.scalars(select(model.id))) != {r["id"] for r in rows}:
                raise ValueError(f"Unexpected stored IDs in {model.__tablename__}")
    return len(restaurants), len(dishes)


DATASET_URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
DATASET_SHA256 = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"


def download(directory: Path):
    """Fetch one pinned public archive. Never use a working-tree download or cache."""
    archive = directory / "v1.zip"
    with urlopen(DATASET_URL, timeout=30) as source:
        content = source.read(2_000_000)
    if hashlib.sha256(content).hexdigest() != DATASET_SHA256:
        raise ValueError("Official dataset checksum mismatch")
    archive.write_bytes(content)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(directory)
    return directory / "twiggy_genie_v1"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dataset", type=Path)
    source.add_argument("--download", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary, maintenance_engine() as engine:
        restaurants, dishes = seed(engine, args.dataset or download(Path(temporary)))
    print(f"Verified {restaurants} restaurants and {dishes} dishes")
