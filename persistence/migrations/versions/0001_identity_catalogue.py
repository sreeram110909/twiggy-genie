"""identity catalogue

Revision ID: 0001
Revises:
Create Date: 2026-12-22 01:37:54.555468

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(length=4), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("cuisine", sa.String(), nullable=False),
        sa.Column("raw_description", sa.String(), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("rating", sa.Numeric(precision=2, scale=1), nullable=False),
        sa.Column("open_hours", sa.String(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')"
        ),
        sa.CheckConstraint("id ~ '^R[0-9]{3}$'"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5 AND price_band BETWEEN 1 AND 4"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("restaurants_city_open", "restaurants", ["city", "is_open"], unique=False)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_type", sa.String(), nullable=False),
        sa.Column("login_identifier", sa.String(length=64), nullable=True),
        sa.Column("password_hash", sa.String(), nullable=True),
        sa.Column("diet", sa.String(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("budget_paise", sa.BigInteger(), nullable=False),
        sa.Column("profile_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(account_type='registered' AND login_identifier IS NOT NULL AND login_identifier=lower(login_identifier) AND password_hash IS NOT NULL) OR (account_type='evaluation' AND login_identifier IS NULL AND password_hash IS NULL)"
        ),
        sa.CheckConstraint(
            "allergens <@ ARRAY['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']::text[]"
        ),
        sa.CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')"),
        sa.CheckConstraint("budget_paise >= 0 AND profile_version > 0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("login_identifier"),
    )
    op.create_table(
        "addresses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("address_text", sa.String(), nullable=True),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("coordinate_source", sa.String(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "(coordinate_source='saved' AND address_text IS NOT NULL AND btrim(address_text)<>'') OR (coordinate_source='city_estimate' AND address_text IS NULL)"
        ),
        sa.CheckConstraint(
            "city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')"
        ),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_addresses_user_id"), "addresses", ["user_id"], unique=False)
    op.create_index(
        "one_default_address",
        "addresses",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.create_table(
        "auth_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("scope IN ('web', 'mcp')"),
        sa.CheckConstraint("token_digest ~ '^[0-9a-f]{64}$'"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_digest"),
    )
    op.create_index(op.f("ix_auth_tokens_user_id"), "auth_tokens", ["user_id"], unique=False)
    op.create_table(
        "dishes",
        sa.Column("id", sa.String(length=5), nullable=False),
        sa.Column("restaurant_id", sa.String(length=4), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("veg_type", sa.String(), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.Integer(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Numeric(precision=2, scale=1), nullable=False),
        sa.CheckConstraint("NOT jain_friendly OR veg_type='veg'"),
        sa.CheckConstraint(
            "allergens <@ ARRAY['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']::text[]"
        ),
        sa.CheckConstraint("id ~ '^D[0-9]{4}$'"),
        sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')"),
        sa.CheckConstraint("price_paise >= 0 AND prep_minutes >= 0"),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5 AND rating BETWEEN 0 AND 5"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_dishes_restaurant_id"), "dishes", ["restaurant_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_dishes_restaurant_id"), table_name="dishes")
    op.drop_table("dishes")
    op.drop_index(op.f("ix_auth_tokens_user_id"), table_name="auth_tokens")
    op.drop_table("auth_tokens")
    op.drop_index(
        "one_default_address", table_name="addresses", postgresql_where=sa.text("is_default")
    )
    op.drop_index(op.f("ix_addresses_user_id"), table_name="addresses")
    op.drop_table("addresses")
    op.drop_table("users")
    op.drop_index("restaurants_city_open", table_name="restaurants")
    op.drop_table("restaurants")
