from pathlib import Path

from estimating_tool.project_store import ProjectStore


def test_plan_files_are_project_scoped_persistent_and_deleted(tmp_path):
    database_path = tmp_path / "projects.sqlite3"
    source = tmp_path / "same-name.jpg"
    source.write_bytes(b"plan image")

    store = ProjectStore(database_path=database_path)
    first_project = store.create_project("First")
    second_project = store.create_project("Second")
    first_plan = store.import_plan_file(first_project, source)
    second_plan = store.import_plan_file(second_project, source)

    assert first_plan["stored_path"] != second_plan["stored_path"]
    assert store.list_plan_files(first_project)[0]["original_name"] == "same-name.jpg"
    assert store.list_plan_files(second_project)[0]["original_name"] == "same-name.jpg"
    assert store.list_plan_files(first_project)[0]["stored_path"] != (
        store.list_plan_files(second_project)[0]["stored_path"]
    )

    store.close()
    reopened = ProjectStore(database_path=database_path)
    assert len(reopened.list_plan_files(first_project)) == 1
    stored_file = reopened.list_plan_files(first_project)[0]["stored_path"]
    reopened.delete_project(first_project)
    assert reopened.list_plan_files(first_project) == []
    assert not Path(stored_file).exists()
    assert len(reopened.list_plan_files(second_project)) == 1
    reopened.close()
