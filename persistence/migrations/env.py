"""Use the same verified PostgreSQL connection settings as the application."""

from alembic import context

from persistence.database import maintenance_engine
from persistence.models import Base

with maintenance_engine() as engine, engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
