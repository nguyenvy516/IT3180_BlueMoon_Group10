"""Small, additive migrations for existing SQLite databases."""

from sqlalchemy.engine import Connection, Engine


def _table_names(connection: Connection) -> set[str]:
    return {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }


def _table_columns(connection: Connection, table_name: str) -> set[str]:
    return {
        row[1]
        for row in connection.exec_driver_sql(f'PRAGMA table_info("{table_name}")')
    }


def migrate_legacy_sqlite_schema(engine: Engine) -> None:
    """Upgrade v1 SQLite databases with the additive columns required by v2."""
    if engine.dialect.name != "sqlite":
        return

    with engine.connect() as connection:
        tables = _table_names(connection)
        fee_type_columns = (
            _table_columns(connection, "fee_types") if "fee_types" in tables else set()
        )
        invoice_item_columns = (
            _table_columns(connection, "invoice_items")
            if "invoice_items" in tables
            else set()
        )
        if (
            ("fee_types" not in tables or "calc_method" in fee_type_columns)
            and (
                "invoice_items" not in tables
                or {
                    "quantity_snapshot",
                    "detail_note",
                }.issubset(invoice_item_columns)
            )
        ):
            return

    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        tables = _table_names(connection)
        fee_type_columns = (
            _table_columns(connection, "fee_types") if "fee_types" in tables else set()
        )
        invoice_item_columns = (
            _table_columns(connection, "invoice_items")
            if "invoice_items" in tables
            else set()
        )

        if "fee_types" in tables and "calc_method" not in fee_type_columns:
            connection.exec_driver_sql(
                "ALTER TABLE fee_types ADD COLUMN calc_method "
                "VARCHAR(20) NOT NULL DEFAULT 'PER_SQM'"
            )
            connection.exec_driver_sql(
                """
                UPDATE fee_types
                SET calc_method = CASE
                    WHEN fee_group = 'VOLUNTARY' THEN 'VOLUNTARY'
                    WHEN mandatory_subtype IN ('PARKING_MOTORBIKE', 'PARKING_CAR')
                        THEN 'PER_VEHICLE'
                    WHEN mandatory_subtype IN ('ELECTRICITY', 'WATER', 'INTERNET')
                        THEN 'UTILITY_BILL'
                    ELSE 'PER_SQM'
                END
                """
            )

        if "invoice_items" in tables:
            if "quantity_snapshot" not in invoice_item_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE invoice_items ADD COLUMN quantity_snapshot "
                    "NUMERIC(8, 2) NOT NULL DEFAULT 0"
                )
                if (
                    "fee_types" in tables
                    and "calc_method" in _table_columns(connection, "fee_types")
                ):
                    connection.exec_driver_sql(
                        """
                        UPDATE invoice_items
                        SET quantity_snapshot = CASE
                            WHEN unit_price_snapshot > 0
                                THEN CAST(amount AS REAL) / unit_price_snapshot
                            ELSE 0
                        END
                        WHERE fee_type_id IN (
                            SELECT id FROM fee_types
                            WHERE calc_method = 'PER_VEHICLE'
                        )
                        """
                    )
            if "detail_note" not in invoice_item_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE invoice_items ADD COLUMN detail_note VARCHAR(255)"
                )

        connection.commit()
