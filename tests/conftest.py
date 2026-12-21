"""Integration tests must be pointed explicitly at a disposable test database."""

import os
from pathlib import Path

import pytest
from sqlalchemy import make_url

from persistence.database import maintenance_engine
from persistence.seed import download, seed


@pytest.fixture(scope="session")
def dataset(tmp_path_factory):
    if directory := os.getenv("TWIGGY_DATASET"):
        return Path(directory)
    return download(tmp_path_factory.mktemp("official"))


@pytest.fixture(scope="session")
def db(dataset):
    url = os.environ["TEST_DATABASE_URL"]
    if make_url(url).database != "twiggy_test":
        raise RuntimeError("Use a disposable twiggy_test database")
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        with maintenance_engine() as engine:
            seed(engine, dataset)
            yield engine
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
