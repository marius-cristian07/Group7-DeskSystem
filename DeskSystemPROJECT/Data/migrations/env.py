from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from DeskSystemPROJECT.config import Settings
from DeskSystemPROJECT.Data.tables import metadata

config = context.config

# The test fixture passes its own URL and runs in-process; only the CLI configures logging,
# so the fixture does not replace pytest's log capture.
database_url = config.attributes.get("database_url")
if database_url is None:
    if config.config_file_name is not None:
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    database_url = Settings().database_url.get_secret_value()

engine = create_engine(database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
