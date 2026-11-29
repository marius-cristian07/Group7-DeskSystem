from contextlib import closing

import psycopg2
import pytest

from database.migrate import DIRECTORY, migrate
from DeskSystemPROJECT.Data import desk_repository
from DeskSystemPROJECT.Tests.fixtures import sample_desk


@pytest.mark.parametrize("legacy_versions", range(6))
def test_install_or_upgrade_with_history(isolated_schema_url, monkeypatch, legacy_versions):
    scripts = sorted(DIRECTORY.glob("[0-9][0-9][0-9]_*.sql"))
    with closing(psycopg2.connect(isolated_schema_url)) as conn, conn, conn.cursor() as cursor:
        for script in scripts[:legacy_versions]:
            cursor.execute(script.read_text(encoding="utf-8"))
        if legacy_versions:
            cursor.execute("INSERT INTO desk VALUES ('old', 'Legacy desk', 'test')")
            cursor.execute("INSERT INTO desk_commands (desk_id, target_position_mm, status) VALUES ('old', 900, 'legacy')")
    assert len(migrate(isolated_schema_url)) == len(scripts)
    assert migrate(isolated_schema_url) == []
    monkeypatch.setenv("DATABASE_URL", isolated_schema_url)
    assert desk_repository.save_desk(sample_desk()) == 1
    if legacy_versions:
        with closing(psycopg2.connect(isolated_schema_url)) as conn, conn.cursor() as cursor:
            cursor.execute("SELECT status FROM desk_commands WHERE desk_id = 'old'")
            assert cursor.fetchall() == [("legacy",)]
