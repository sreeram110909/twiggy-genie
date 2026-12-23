"""Optional private ranking hints. Existing users begin with no hints."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"


def upgrade():
    op.add_column("users", sa.Column("taste", JSONB, nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("users", "taste")
