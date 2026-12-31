import sqlite3
import tempfile
import unittest
from pathlib import Path
import migrations

class OperatingExpensesMigrationTests(unittest.TestCase):
    def test_migration_runs_when_version_13_is_already_used_by_another_feature(self):
        with tempfile.TemporaryDirectory() as td:
            path = str(Path(td) / "panel.db")
            c = sqlite3.connect(path)
            c.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at INTEGER NOT NULL)")
            c.execute("INSERT INTO schema_migrations VALUES(13,'stable_insight_foundation',0)")
            c.commit(); c.close()
            self.assertEqual(migrations.run(path), [14, 15, 16, 17, 18, 19, 20, 21])
            c = sqlite3.connect(path)
            self.assertIsNotNone(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operating_expenses'").fetchone())
            self.assertEqual(c.execute("SELECT name FROM schema_migrations WHERE version=13").fetchone()[0], 'stable_insight_foundation')
            c.close()

    def test_migration_creates_table_without_data_loss(self):
        with tempfile.TemporaryDirectory() as td:
            path = str(Path(td) / "panel.db")
            c = sqlite3.connect(path)
            c.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at INTEGER NOT NULL)")
            c.execute("INSERT INTO schema_migrations VALUES(12,'sales_receivables',0)")
            c.execute("CREATE TABLE clients(id INTEGER PRIMARY KEY, email TEXT)")
            c.execute("INSERT INTO clients VALUES(1,'keep@example.com')")
            c.commit(); c.close()
            self.assertEqual(migrations.run(path), [13, 14, 15, 16, 17, 18, 19, 20, 21])
            c = sqlite3.connect(path)
            self.assertIsNotNone(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operating_expenses'").fetchone())
            self.assertEqual(c.execute("SELECT email FROM clients WHERE id=1").fetchone()[0], 'keep@example.com')
            c.close()

if __name__ == '__main__':
    unittest.main()
