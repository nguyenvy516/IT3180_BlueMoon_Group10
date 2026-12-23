import unittest

from sqlalchemy import create_engine, text

from app.schema_migrations import migrate_legacy_sqlite_schema


class LegacySchemaMigrationTest(unittest.TestCase):
    def test_upgrades_legacy_tables_without_changing_invoice_amounts(self):
        engine = create_engine("sqlite:///:memory:")
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        CREATE TABLE fee_types (
                            id INTEGER PRIMARY KEY,
                            fee_group VARCHAR(20) NOT NULL,
                            mandatory_subtype VARCHAR(20)
                        )
                        """
                    )
                )
                connection.execute(
                    text(
                        """
                        CREATE TABLE invoice_items (
                            id INTEGER PRIMARY KEY,
                            fee_type_id INTEGER NOT NULL,
                            unit_price_snapshot INTEGER NOT NULL,
                            area_sqm_snapshot NUMERIC(8, 2) NOT NULL,
                            amount INTEGER NOT NULL
                        )
                        """
                    )
                )
                connection.execute(
                    text(
                        """
                        INSERT INTO fee_types (id, fee_group, mandatory_subtype)
                        VALUES
                            (1, 'MANDATORY', 'PARKING_MOTORBIKE'),
                            (2, 'VOLUNTARY', NULL),
                            (3, 'MANDATORY', 'SERVICE')
                        """
                    )
                )
                connection.execute(
                    text(
                        """
                        INSERT INTO invoice_items
                            (id, fee_type_id, unit_price_snapshot, area_sqm_snapshot, amount)
                        VALUES
                            (1, 1, 70000, 0, 140000),
                            (2, 3, 5000, 70, 350000)
                        """
                    )
                )

            migrate_legacy_sqlite_schema(engine)
            migrate_legacy_sqlite_schema(engine)

            with engine.connect() as connection:
                methods = connection.execute(
                    text("SELECT id, calc_method FROM fee_types ORDER BY id")
                ).all()
                items = connection.execute(
                    text(
                        """
                        SELECT id, quantity_snapshot, detail_note, amount
                        FROM invoice_items ORDER BY id
                        """
                    )
                ).all()

            self.assertEqual(
                methods,
                [(1, "PER_VEHICLE"), (2, "VOLUNTARY"), (3, "PER_SQM")],
            )
            self.assertEqual(items[0], (1, 2, None, 140000))
            self.assertEqual(items[1], (2, 0, None, 350000))
        finally:
            engine.dispose()
