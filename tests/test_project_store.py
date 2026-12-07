from pathlib import Path

import pytest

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


def test_set_plan_notes_edits_and_clears_notes_for_only_the_owned_upload(tmp_path):
    source = tmp_path / "plan.pdf"
    source.write_bytes(b"plan")
    store = ProjectStore(database_path=tmp_path / "projects.sqlite3")
    first_project = store.create_project("First")
    second_project = store.create_project("Second")
    plan = store.import_plan_file(first_project, source)
    store.add_plan_note(first_project, plan["id"], "Original note")

    updated = store.set_plan_notes(
        first_project, plan["id"], ["Edited note", "Second note"]
    )
    assert updated == "Edited note\nSecond note"
    assert store.list_plan_files(first_project)[0]["notes"] == updated

    with pytest.raises(ValueError, match="belonging to the active project"):
        store.set_plan_notes(second_project, plan["id"], ["Wrong project"])

    assert store.set_plan_notes(first_project, plan["id"], []) == ""
    assert store.list_plan_files(first_project)[0]["notes"] == ""
    store.close()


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
    connection.execute(
        "CREATE TABLE measurements "
        "(id INTEGER PRIMARY KEY, project_id INTEGER, name TEXT, value REAL, unit TEXT, "
        "source_page TEXT, evidence TEXT, status TEXT)"
    )
    connection.commit()
    connection.close()

    store = ProjectStore(database_path=database_path)
    _, name, created_at, updated_at = store.list_projects()[0]
    assert name == "Legacy project"
    assert created_at == "Unknown"
    assert updated_at == "Unknown"
    assert store.list_plan_files(1) == []
    measurement_columns = {
        row[1] for row in store.connection.execute("PRAGMA table_info(measurements)")
    }
    assert "dimension_key" in measurement_columns
    store.close()


def test_candidate_observations_are_project_scoped_persistent_and_unconfirmed(tmp_path):
    database_path = tmp_path / "candidates.sqlite3"
    source = tmp_path / "foundation.png"
    source.write_bytes(b"plan image")
    store = ProjectStore(database_path=database_path)
    project_id = store.create_project("Candidate project")
    other_project_id = store.create_project("Other project")
    plan = store.import_plan_file(project_id, source)
    candidate = {
        "source_plan_id": plan["id"],
        "source_page": "foundation.png — page 1",
        "name": "Footing width",
        "value": "24",
        "unit": "in",
        "evidence": "Visible section callout.",
        "uncertainty_status": "uncertain",
        "validation_error": "",
        "status": "confirmed",
    }

    store.add_candidate_observations(project_id, [candidate])

    saved = store.list_candidate_observations(project_id)
    assert len(saved) == 1
    assert saved[0]["source_page"] == candidate["source_page"]
    assert saved[0]["uncertainty_status"] == "uncertain"
    assert saved[0]["status"] == "unconfirmed"
    assert store.list_candidate_observations(other_project_id) == []

    store.close()
    reopened = ProjectStore(database_path=database_path)
    assert reopened.list_candidate_observations(project_id)[0]["name"] == "Footing width"
    reopened.delete_project(project_id)
    assert reopened.list_candidate_observations(project_id) == []
    reopened.close()


def test_candidate_cannot_reference_plan_from_another_project(tmp_path):
    source = tmp_path / "plan.png"
    source.write_bytes(b"plan image")
    store = ProjectStore(database_path=tmp_path / "candidate-scope.sqlite3")
    first_project = store.create_project("First project")
    second_project = store.create_project("Second project")
    first_plan = store.import_plan_file(first_project, source)
    candidate = {
        "source_plan_id": first_plan["id"],
        "source_page": "plan.png — page 1",
        "name": "Wall length",
        "value": "30",
        "unit": "ft",
        "evidence": "Plan callout.",
        "uncertainty_status": "not_uncertain",
    }

    with pytest.raises(ValueError, match="outside the active project"):
        store.add_candidate_observations(second_project, [candidate])
    assert store.list_candidate_observations(first_project) == []
    store.close()


def test_manual_measurement_can_be_saved_without_evidence_but_needs_source(tmp_path):
    store = ProjectStore(database_path=tmp_path / "measurements.sqlite3")
    project_id = store.create_project("Manual measurement project")
    measurement_id = store.save_measurement(
        project_id,
        "Footprint length",
        30,
        "ft",
        "plan.pdf — page 1",
        "",
        "footprint_length_ft",
    )

    saved = store.list_measurements(project_id)[0]
    assert saved["id"] == measurement_id
    assert saved["evidence"] == ""

    with pytest.raises(ValueError, match="name, unit, and source are required"):
        store.save_measurement(
            project_id,
            "Footprint length",
            30,
            "ft",
            "",
            "",
            "footprint_length_ft",
        )
    store.close()


def test_estimate_draft_and_finalized_status_persist_per_project(tmp_path):
    database_path = tmp_path / "estimates.sqlite3"
    store = ProjectStore(database_path=database_path)
    project_id = store.create_project("Estimate project")
    items = [{
        "group": "Concrete",
        "item": "Slab",
        "base_quantity": "200 ft³ / 7.41 yd³",
        "waste_factor": "3%",
        "final_quantity": "206 ft³ / 7.63 yd³",
        "unit": "ft³, yd³",
        "source_page": "Manual input",
        "assumptions": "20 ft × 30 ft × 4 in",
        "review_status": "Draft",
    }]

    store.save_estimate(project_id, items)
    assert store.get_estimate(project_id) == {"status": "draft", "items": items}
    store.close()

    reopened = ProjectStore(database_path=database_path)
    reopened.save_estimate(project_id, items, status="finalized")
    assert reopened.get_estimate(project_id) == {
        "status": "finalized",
        "items": items,
    }
    reopened.delete_project(project_id)
    assert reopened.get_estimate(project_id) is None
    reopened.close()


def test_confirmed_measurements_do_not_invalidate_ai_generated_estimates(tmp_path):
    source = tmp_path / "measurements.png"
    source.write_bytes(b"plan image")
    store = ProjectStore(database_path=tmp_path / "measurements.sqlite3")
    project_id = store.create_project("Measurement project")
    other_project_id = store.create_project("Other project")
    plan = store.import_plan_file(project_id, source)
    store.save_estimate(project_id, [{
        "group": "Concrete",
        "item": "Slab",
        "base_quantity": "200 ft³",
        "waste_factor": "3%",
        "final_quantity": "206 ft³",
        "unit": "ft³",
        "source_page": "Manual input",
        "assumptions": "Test dimensions",
        "review_status": "Draft",
    }])
    store.add_candidate_observations(project_id, [{
        "source_plan_id": plan["id"],
        "source_page": "measurements.png — page 1",
        "name": "Footprint length",
        "value": "24",
        "unit": "in",
        "evidence": "Plan callout",
        "uncertainty_status": "not_uncertain",
    }])
    candidate_id = store.list_candidate_observations(project_id)[0]["id"]

    measurement_id = store.save_measurement(
        project_id,
        "Footprint length",
        2,
        "ft",
        "measurements.png — page 1",
        "Plan callout",
        "footprint_length_ft",
        candidate_id=candidate_id,
    )

    saved = store.list_measurements(project_id)
    assert saved[0]["id"] == measurement_id
    assert saved[0]["dimension_key"] == "footprint_length_ft"
    assert store.list_measurements(other_project_id) == []
    assert store.list_candidate_observations(project_id)[0]["status"] == "confirmed"
    assert store.get_estimate(project_id)["status"] == "draft"
    store.close()

    reopened = ProjectStore(database_path=tmp_path / "measurements.sqlite3")
    assert reopened.list_measurements(project_id)[0]["value"] == 2
    reopened.delete_measurement(project_id, measurement_id)
    assert reopened.list_measurements(project_id) == []
    assert reopened.get_estimate(project_id)["status"] == "draft"
    reopened.close()


def test_estimate_clarifications_persist_and_allow_incomplete_draft(tmp_path):
    database_path = tmp_path / "clarifications.sqlite3"
    store = ProjectStore(database_path=database_path)
    project_id = store.create_project("Clarification project")
    question = "Which footing depth is shown on the foundation page?"

    store.save_estimate(project_id, [], clarifications=[question])
    assert store.get_estimate(project_id) == {
        "status": "draft",
        "items": [],
        "clarifications": [question],
    }

    store.close()
    reopened = ProjectStore(database_path=database_path)
    assert reopened.get_estimate(project_id)["clarifications"] == [question]
    with pytest.raises(ValueError, match="line item or a clarification"):
        reopened.save_estimate(project_id, [])
    reopened.close()
