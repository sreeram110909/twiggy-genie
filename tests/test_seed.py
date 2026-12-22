import json
import shutil
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select

from evaluation.profiles import evaluation_profile
from persistence.models import Dish, Restaurant, User
from persistence.seed import seed, validate


def test_official_catalogue(db, dataset):
    with db.begin() as c:
        uid = c.scalar(
            User.__table__.insert()
            .values(account_type="evaluation", diet="jain", allergens=[], budget_paise=40000)
            .returning(User.id)
        )
    assert seed(db, dataset) == (120, 3000)
    with db.connect() as c:
        assert c.scalar(select(User.budget_paise).where(User.id == uid)) == 40000
        assert set(c.scalars(select(Restaurant.id))) == {f"R{i:03}" for i in range(1, 121)}
        assert set(c.scalars(select(Dish.id))) == {f"D{i:04}" for i in range(1, 3001)}
        assert c.scalar(select(func.count()).where(Restaurant.is_open.is_(False))) == 9
        assert c.scalar(select(func.count()).where(Dish.spice_level == 0)) == 430
        assert c.execute(
            select(Dish.id, Dish.price_paise)
            .where(Dish.id.in_(["D0003", "D0004"]))
            .order_by(Dish.id)
        ).all() == [("D0003", 34300), ("D0004", 28600)]
        assert c.scalar(select(Restaurant.raw_description).where(Restaurant.id == "R007")) == next(
            row["description"]
            for row in json.loads((dataset / "restaurants.json").read_text())
            if row["id"] == "R007"
        )
        prices = dict(c.execute(select(Dish.id, Dish.price_paise)).all())
        assert 8 * prices["D1502"] + 5 * prices["D1505"] == 199900
        assert 10 * prices["D1502"] + 5 * prices["D1511"] == 200000
        assert 5 * prices["D0001"] + prices["D0005"] == 200100


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", "D0002"),
        ("restaurant_id", "R999"),
        ("veg_type", "unknown"),
        ("spice_level", 6),
        ("price", -1),
        ("allergens", ["unknown"]),
        ("jain_friendly", "False"),
    ],
)
def test_bad_records(dataset, tmp_path, field, value):
    import csv

    shutil.copytree(dataset, tmp_path, dirs_exist_ok=True)
    file = tmp_path / "dishes.json"
    dishes = json.loads(file.read_text())
    dishes[0][field] = value
    file.write_text(json.dumps(dishes))
    # Make both source formats agree to exercise field validation, not just parity.
    csv_file = tmp_path / "dishes.csv"
    with csv_file.open() as f:
        rows = list(csv.DictReader(f))
    rows[0][field] = ";".join(value) if isinstance(value, list) else str(value)
    with csv_file.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError):
        validate(tmp_path)


def test_csv_disagreement(dataset, tmp_path):
    shutil.copytree(dataset, tmp_path, dirs_exist_ok=True)
    file = tmp_path / "dishes.csv"
    file.write_text(file.read_text().replace("D0001", "D9999", 1))
    with pytest.raises(ValueError, match="mismatch"):
        validate(tmp_path)


def test_failed_seed_rolls_back_restaurant_changes(db, dataset):
    marker = str(uuid4())
    with db.begin() as c:
        c.execute(Restaurant.__table__.update().where(Restaurant.id == "R001").values(name=marker))

    def interrupt(conn, cursor, statement, parameters, context, many):
        if statement.startswith("INSERT INTO dishes"):
            raise RuntimeError("interrupted")

    event.listen(db, "before_cursor_execute", interrupt)
    try:
        with pytest.raises(RuntimeError, match="interrupted"):
            seed(db, dataset)
        with db.connect() as c:
            assert c.scalar(select(Restaurant.name).where(Restaurant.id == "R001")) == marker
    finally:
        event.remove(db, "before_cursor_execute", interrupt)
        seed(db, dataset)


def test_evaluation_budget_only_when_absent(dataset):
    intents = json.loads((dataset / "intents.json").read_text())
    profiles = [evaluation_profile(i) for i in intents]
    assert len(profiles) == 40
    assert [p["budget"] for p in profiles].count(500) == 39
    assert profiles[4]["budget"] == 400
    assert "budget" not in intents[0]["profile"]
    for value in (0, None, False):
        assert evaluation_profile({"profile": {"budget": value}})["budget"] is value


def test_archive_checksum_failure_precedes_extraction(tmp_path, monkeypatch):
    from io import BytesIO

    from persistence import seed as importer

    monkeypatch.setattr(importer, "urlopen", lambda *args, **kwargs: BytesIO(b"unexpected content"))
    with pytest.raises(ValueError, match="checksum mismatch"):
        importer.download(tmp_path)
    assert list(tmp_path.iterdir()) == []
