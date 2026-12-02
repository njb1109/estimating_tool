import tempfile
import unittest
from pathlib import Path

from estimating_tool.project_store import ProjectStore


class ProjectStoreTests(unittest.TestCase):
    def test_project_plans_and_measurements_persist_locally(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            source = data_dir / "plan.pdf"
            source.write_bytes(b"local plan data")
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
                confidence="Manual",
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
            source.write_bytes(b"image data")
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


if __name__ == "__main__":
    unittest.main()
