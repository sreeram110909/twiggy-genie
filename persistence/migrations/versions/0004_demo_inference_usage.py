"""demo_inference_usage

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-23 03:00:53.043729

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "inference_usage",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('reserved','ok','timeout','rate_limit','temporary','rejected','cancelled')"
        ),
        sa.CheckConstraint("provider IN ('gemini','groq')"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "event_id", "provider"),
    )
    op.create_index(
        "usage_provider_time",
        "inference_usage",
        ["provider", "started_at"],
        unique=False,
    )
    op.create_index(
        "usage_user_time", "inference_usage", ["user_id", "started_at"], unique=False
    )
    op.add_column(
        "auth_tokens",
        sa.Column("demo_inference_until", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("auth_tokens", "demo_inference_until")
    op.drop_index("usage_user_time", table_name="inference_usage")
    op.drop_index("usage_provider_time", table_name="inference_usage")
    op.drop_table("inference_usage")
