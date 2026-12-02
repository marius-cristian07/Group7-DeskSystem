"""Read and update the enrolled desk identity."""

from .database import transaction


def upsert_desk(cursor, desk_record):
    # Use the caller's cursor so the identity and reading share one transaction.
    config = desk_record["config"]
    # ON CONFLICT updates an existing desk; EXCLUDED holds the incoming values.
    cursor.execute(
        """
        INSERT INTO desk (desk_id, name, manufacturer)
        VALUES (%s, %s, %s)
        ON CONFLICT (desk_id) DO UPDATE
        SET name = EXCLUDED.name, manufacturer = EXCLUDED.manufacturer;
        """,
        (desk_record["desk_id"], config["name"], config["manufacturer"]),
    )


def desk_exists(desk_id):
    with transaction() as cursor:
        cursor.execute("SELECT 1 FROM desk WHERE desk_id = %s", (desk_id,))
        return cursor.fetchone() is not None
