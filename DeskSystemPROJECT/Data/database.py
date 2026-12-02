import logging

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 2


class Database:
    def __init__(self, url: str) -> None:
        # Creating the engine does not connect; the first query does.
        self.engine = create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
        )
        self.session_factory: sessionmaker[Session] = sessionmaker(self.engine, expire_on_commit=False)

    def ping(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except Exception as error:
            # Only the type: the message can contain the host and user.
            logger.warning("Database health check failed: %s", type(error).__name__)
            return False
