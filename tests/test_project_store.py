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
    assert first_plan["file_size_bytes"] == len(b"plan image")
    assert first_plan["page_count"] == 1
    assert store.list_plan_files(first_project)[0]["original_name"] == "same-name.jpg"
    assert store.list_plan_files(second_project)[0]["original_name"] == "same-name.jpg"
    assert store.list_plan_files(first_project)[0]["stored_path"] != (
        store.list_plan_files(second_project)[0]["stored_path"]
    )

    store.close()
    reopened = ProjectStore(database_path=database_path)
    assert len(reopened.list_plan_files(first_project)) == 1
    stored_file = reopened.list_plan_files(first_project)[0]["stored_path"]
    plan_id = reopened.list_plan_files(first_project)[0]["id"]
    reopened.add_plan_note(first_project, plan_id, "Check dimensions on sheet A2.")
    reopened.add_plan_note(first_project, plan_id, "Confirm foundation depth.")
    assert reopened.list_plan_files(first_project)[0]["notes"] == (
        "Check dimensions on sheet A2.\nConfirm foundation depth."
    )
    reopened.delete_project(first_project)
    assert reopened.list_plan_files(first_project) == []
    assert not Path(stored_file).exists()
    assert len(reopened.list_plan_files(second_project)) == 1
    reopened.close()


def test_existing_project_database_migrates_metadata_columns(tmp_path):
    import sqlite3

    database_path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(database_path)
    connection.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT)")
    connection.execute("INSERT INTO projects (name) VALUES ('Legacy project')")
    connection.execute(
        "CREATE TABLE project_plans "
        "(id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, original_name TEXT NOT NULL, "
        "stored_path TEXT NOT NULL, file_type TEXT NOT NULL, added_at TEXT NOT NULL)"
    )
    connection.commit()
    connection.close()

    store = ProjectStore(database_path=database_path)
    _, name, created_at, updated_at = store.list_projects()[0]
    assert name == "Legacy project"
    assert created_at == "Unknown"
    assert updated_at == "Unknown"
    assert store.list_plan_files(1) == []
    store.close()
