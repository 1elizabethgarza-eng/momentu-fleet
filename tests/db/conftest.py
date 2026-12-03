from datetime import UTC, datetime

import pytest

from momentum_fleet.db.connection import Database
from momentum_fleet.db.repos import Repos

GUILD = 1000
NOW = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)  # Sunday 2027-01-03, 09:00 Chicago


@pytest.fixture
async def db(tmp_path):
    database = await Database.open(tmp_path / "test.sqlite3")
    yield database
    await database.close()


@pytest.fixture
def repos(db):
    return Repos.of(db)
