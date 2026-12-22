import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError

from persistence.database import maintenance_engine


def test_migrated_tables_and_tls(db):
    assert set(inspect(db).get_table_names()) == {
        "users",
        "addresses",
        "auth_tokens",
        "restaurants",
        "dishes",
        "carts",
        "cart_items",
        "confirmations",
        "orders",
        "order_items",
        "conversations",
        "inference_usage",
        "alembic_version",
    }
    with db.connect() as c:
        assert c.scalar(text("SELECT version_num FROM alembic_version")) == "0004"
        assert c.scalar(text("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()"))
        assert c.scalar(text("SHOW server_version")).startswith("18.")


def test_bad_certificate_hostname(db, monkeypatch):
    monkeypatch.setenv("PGHOSTADDR", "127.0.0.1")
    monkeypatch.setenv(
        "DATABASE_URL", db.url.set(host="wrong.invalid").render_as_string(hide_password=False)
    )
    with pytest.raises(OperationalError, match="does not match|certificate"):
        with maintenance_engine() as invalid, invalid.connect():
            pass


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE dishes SET price_paise=-1 WHERE id='D0001'",
        "UPDATE dishes SET restaurant_id='R999' WHERE id='D0001'",
        "UPDATE restaurants SET latitude=91 WHERE id='R001'",
        "UPDATE dishes SET allergens=ARRAY['unknown'] WHERE id='D0001'",
        "UPDATE dishes SET spice_level=6 WHERE id='D0001'",
        "INSERT INTO users(id,account_type,diet,allergens,budget_paise) VALUES (gen_random_uuid(),'registered','veg','{}',50000)",
    ],
)
def test_database_rejects_invalid_data(db, sql):
    with pytest.raises(IntegrityError), db.begin() as c:
        c.execute(text(sql))
