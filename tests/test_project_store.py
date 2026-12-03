import sqlite3
import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

from estimating_tool.project_store import ProjectStore


class ProjectStoreTests(unittest.TestCase):
    def test_project_plans_and_measurements_persist_locally(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            source = data_dir / "plan.pdf"
            document = pymupdf.open()
            document.new_page()
            document.save(source)
            document.close()
            store = ProjectStore(data_dir / "app-data")
            project = store.create_project("Kitchen Remodel")
            project_id = str(project["id"])

            plan = store.add_plan(project_id, source)
            measurement_id = store.add_measurement(
                project_id,
                name="Slab length",
                value="20",
                unit="ft",
                source_page=None,
                source_path=None,
                evidence="Manual input",
                status="Confirmed",
            )

            reopened_store = ProjectStore(data_dir / "app-data")
            self.assertEqual(reopened_store.get_project(project_id)["name"], "Kitchen Remodel")
            self.assertTrue(Path(str(plan["path"])).is_file())
            self.assertEqual(len(reopened_store.list_plans(project_id)), 1)
            self.assertEqual(
                reopened_store.list_measurements(project_id)[0]["id"], measurement_id
            )

    def test_removing_plan_and_project_removes_local_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            source = data_dir / "plan.png"
            Image.new("RGB", (10, 10), color="white").save(source)
            store = ProjectStore(data_dir / "app-data")
            project = store.create_project("Garage")
            project_id = str(project["id"])

            plan = store.add_plan(project_id, source)
            plan_path = Path(str(plan["path"]))
            store.remove_plan(project_id, str(plan["id"]))
            self.assertFalse(plan_path.exists())
            self.assertEqual(store.list_plans(project_id), [])

            project_dir = store.project_dir(project_id)
            store.delete_project(project_id)
            self.assertFalse(project_dir.exists())
            with self.assertRaises(KeyError):
                store.get_project(project_id)

    def test_existing_model_metadata_is_migrated_without_losing_measurements(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            database_path = data_dir / "projects.sqlite3"
            connection = sqlite3.connect(database_path)
            connection.executescript(
                """
                CREATE TABLE projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    finalized INTEGER NOT NULL DEFAULT 0,
                    estimate_json TEXT NOT NULL DEFAULT '[]'
                );
                CREATE TABLE measurements (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    value TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    source_page INTEGER,
                    source_path TEXT,
                    evidence TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    status TEXT NOT NULL,
                    model_version TEXT NOT NULL
                );
                INSERT INTO projects (id, name, created_at, updated_at)
                VALUES ('project-id', 'Legacy project', 'created', 'updated');
                INSERT INTO measurements (
                    id, project_id, name, value, unit, evidence,
                    confidence, status, model_version
                ) VALUES (
                    'measurement-id', 'project-id', 'Slab length', '20', 'ft',
                    'Plan note', '90% (uncalibrated)', 'Needs confirmation', 'old-model'
                );
                """
            )
            connection.close()

            store = ProjectStore(data_dir)
            measurement = store.list_measurements("project-id")[0]
            self.assertEqual(measurement["id"], "measurement-id")
            self.assertEqual(measurement["evidence"], "Plan note")
            self.assertNotIn("confidence", measurement)
            self.assertNotIn("model_version", measurement)


if __name__ == "__main__":
    unittest.main()
