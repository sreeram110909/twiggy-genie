"""Pin the extracted v1 files and compare every persisted field without changing any row."""
import hashlib
import json
import zipfile
from pathlib import Path

from sqlalchemy import select

from persistence.database import maintenance_engine
from persistence.models import Dish, Restaurant
from persistence.seed import DATASET_SHA256, validate

FILES = {
    "dishes.csv": "ed8fe10bc0f576be5444e81fe093d5c9e68ee53c09640669550bb54640b92f95",
    "dishes.json": "c83e1dea36bc499cc46e5b01205694a7c3315d16720ab6caea08b3ed15b15c23",
    "intents.json": "9135aee90a94cc974c912253203610d96d07e3c94f9afa4b1b42bd012df0a2bc",
    "restaurants.csv": "49dd90a100c5cab710b88e5e828d7276fa050f7d9f3ebf842f0caca1d6814dd8",
    "restaurants.json": "4b5456c2fc5d90e8f641a93bf0ed376503597e3eab25f3b7b5b1142235eaed08",
}


def load(source: Path):
    if source.is_dir():
        data = {name: (source / name).read_bytes() for name in FILES}
    else:
        if hashlib.sha256(source.read_bytes()).hexdigest() != DATASET_SHA256:
            raise ValueError("Wrong dataset archive")
        with zipfile.ZipFile(source) as archive:
            data = {name: archive.read("twiggy_genie_v1/" + name) for name in FILES}
    for name, expected in FILES.items():
        if hashlib.sha256(data[name]).hexdigest() != expected:
            raise ValueError(f"Wrong v1 file: {name}")
    restaurants = {r["id"]: r for r in json.loads(data["restaurants.json"])}
    return json.loads(data["intents.json"]), {
        d["id"]: (d, restaurants[d["restaurant_id"]]) for d in json.loads(data["dishes.json"])
    }


def verify(directory):
    load(directory)
    with maintenance_engine() as engine, engine.connect() as db:
        db.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        for model, expected in zip((Restaurant, Dish), validate(directory)):
            actual = db.execute(select(model).order_by(model.id)).mappings().all()
            if actual != sorted(expected, key=lambda row: row["id"]):
                raise ValueError(f"Stored {model.__tablename__} differ from v1")
