from types import TracebackType

from sqlalchemy.orm import Session, sessionmaker

from DeskSystemPROJECT.Data.repositories.claim_repository import SqlClaimRepository
from DeskSystemPROJECT.Data.repositories.desk_repository import SqlDeskRepository
from DeskSystemPROJECT.Data.repositories.movement_repository import SqlMovementRepository
from DeskSystemPROJECT.Data.repositories.user_repository import SqlUserRepository


class SqlUnitOfWork:
    """One SQLAlchemy session per unit: commit on a normal exit, roll back on an exception."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def __enter__(self) -> "SqlUnitOfWork":
        self._session = self._session_factory()
        self.desks = SqlDeskRepository(self._session)
        self.users = SqlUserRepository(self._session)
        self.claims = SqlClaimRepository(self._session)
        self.movements = SqlMovementRepository(self._session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            if exc_type is None:
                self._session.commit()
            else:
                self._session.rollback()
        finally:
            self._session.close()
