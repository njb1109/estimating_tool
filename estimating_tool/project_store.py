import math
import json
import sqlite3
import shutil
from pathlib import Path
from uuid import uuid4

from estimating_tool.estimates import DIMENSION_DEFINITIONS


class ProjectStore:
    def __init__(self, database_path=None, data_directory=None):
        app_dir = (
            Path(data_directory)
            if data_directory
            else Path(database_path).parent
            if database_path
            else Path.home() / ".estimating_tool"
        )
        app_dir.mkdir(parents=True, exist_ok=True)
        self.database_path = Path(database_path or app_dir / "projects.sqlite3")
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.data_directory = app_dir
        self.projects_directory = app_dir / "projects"
        self.connection = sqlite3.connect(str(self.database_path))
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS projects ("
            "id INTEGER PRIMARY KEY, name TEXT, "
            "created_at TEXT NOT NULL DEFAULT "
            "(strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')), "
            "updated_at TEXT NOT NULL DEFAULT "
            "(strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')))"
        )
        project_columns = {
            row[1] for row in self.connection.execute("PRAGMA table_info(projects)")
        }
        if "created_at" not in project_columns:
            self.connection.execute("ALTER TABLE projects ADD COLUMN created_at TEXT")
            self.connection.execute(
                "UPDATE projects SET created_at='Unknown' WHERE created_at IS NULL"
            )
        if "updated_at" not in project_columns:
            self.connection.execute("ALTER TABLE projects ADD COLUMN updated_at TEXT")
            self.connection.execute(
                "UPDATE projects SET updated_at='Unknown' WHERE updated_at IS NULL"
            )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS measurements "
            "(id INTEGER PRIMARY KEY, project_id INTEGER, name TEXT, value REAL, unit TEXT, "
            "source_page TEXT, evidence TEXT, status TEXT)"
        )
        measurement_columns = {
            row[1] for row in self.connection.execute("PRAGMA table_info(measurements)")
        }
        if "dimension_key" not in measurement_columns:
            self.connection.execute(
                "ALTER TABLE measurements ADD COLUMN dimension_key TEXT NOT NULL DEFAULT ''"
            )
        if "floor_label" not in measurement_columns:
            self.connection.execute(
                "ALTER TABLE measurements ADD COLUMN floor_label TEXT NOT NULL DEFAULT ''"
            )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS project_estimates ("
            "project_id INTEGER PRIMARY KEY, status TEXT NOT NULL, "
            "items_json TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT "
            "(strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')))"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS candidate_observations ("
            "id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, "
            "source_plan_id INTEGER NOT NULL, source_page TEXT NOT NULL, "
            "name TEXT NOT NULL, value TEXT NOT NULL, unit TEXT NOT NULL, "
            "evidence TEXT NOT NULL, uncertainty_status TEXT NOT NULL, "
            "validation_error TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'unconfirmed', "
            "created_at TEXT NOT NULL DEFAULT "
            "(strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')))"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS project_plans ("
            "id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, original_name TEXT NOT NULL, "
            "stored_path TEXT NOT NULL, file_type TEXT NOT NULL, "
            "added_at TEXT NOT NULL DEFAULT "
            "(strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')), "
            "page_count INTEGER NOT NULL DEFAULT 1, file_size_bytes INTEGER NOT NULL DEFAULT 0, "
            "notes TEXT NOT NULL DEFAULT '')"
        )
        plan_columns = {
            row[1] for row in self.connection.execute("PRAGMA table_info(project_plans)")
        }
        if "page_count" not in plan_columns:
            self.connection.execute(
                "ALTER TABLE project_plans ADD COLUMN page_count INTEGER NOT NULL DEFAULT 0"
            )
        if "file_size_bytes" not in plan_columns:
            self.connection.execute(
                "ALTER TABLE project_plans ADD COLUMN file_size_bytes INTEGER NOT NULL DEFAULT 0"
            )
        if "notes" not in plan_columns:
            self.connection.execute(
                "ALTER TABLE project_plans ADD COLUMN notes TEXT NOT NULL DEFAULT ''"
            )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS page_floor_assignments ("
            "project_id INTEGER NOT NULL, source_plan_id INTEGER NOT NULL, "
            "page_number INTEGER NOT NULL, source_page TEXT NOT NULL, "
            "suggested_floor TEXT NOT NULL DEFAULT '', "
            "evidence TEXT NOT NULL DEFAULT '', "
            "uncertainty_status TEXT NOT NULL DEFAULT 'uncertain', "
            "confirmed_floor TEXT NOT NULL DEFAULT '', "
            "PRIMARY KEY (project_id, source_plan_id, page_number))"
        )
        for (stored_path,) in list(self.connection.execute(
            "SELECT stored_path FROM project_plans WHERE file_size_bytes=0"
        )):
            try:
                file_size_bytes = Path(stored_path).stat().st_size
            except OSError:
                continue
            self.connection.execute(
                "UPDATE project_plans SET file_size_bytes=? WHERE stored_path=?",
                (file_size_bytes, stored_path),
            )
        self.connection.commit()

    def list_projects(self):
        return list(self.connection.execute(
            "SELECT id, name, created_at, updated_at FROM projects ORDER BY id"
        ))

    def create_project(self, name):
        cursor = self.connection.execute("INSERT INTO projects (name) VALUES (?)", (name,))
        self.connection.commit()
        return cursor.lastrowid

    def import_plan_file(self, project_id, source_path, page_count=1):
        source = Path(source_path)
        if not source.is_file():
            raise FileNotFoundError(f"Plan file not found: {source}")
        project_exists = self.connection.execute(
            "SELECT 1 FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if project_exists is None:
            raise ValueError(f"Project does not exist: {project_id}")

        project_directory = self.projects_directory / str(project_id) / "plans"
        project_directory.mkdir(parents=True, exist_ok=True)
        stored_path = project_directory / f"{uuid4().hex}{source.suffix.lower()}"
        try:
            shutil.copy2(source, stored_path)
        except OSError:
            if stored_path.exists():
                stored_path.unlink()
            raise
        try:
            self.connection.execute(
                "INSERT INTO project_plans "
                "(project_id, original_name, stored_path, file_type, page_count, file_size_bytes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    source.name,
                    str(stored_path),
                    source.suffix.lower(),
                    page_count,
                    stored_path.stat().st_size,
                ),
            )
            self.connection.execute(
                "UPDATE projects SET updated_at=strftime('%Y-%m-%d %H:%M:%S', "
                "'now', 'localtime') WHERE id=?",
                (project_id,),
            )
            self.connection.commit()
        except sqlite3.Error:
            self.connection.rollback()
            if stored_path.exists():
                stored_path.unlink()
            raise
        row = self.connection.execute(
            "SELECT id, original_name, stored_path, file_type, added_at, page_count, "
            "file_size_bytes, notes FROM project_plans WHERE stored_path=?",
            (str(stored_path),),
        ).fetchone()
        return {
            "id": row[0],
            "original_name": row[1],
            "stored_path": row[2],
            "file_type": row[3],
            "added_at": row[4],
            "page_count": row[5],
            "file_size_bytes": row[6],
            "notes": row[7],
        }

    def list_plan_files(self, project_id):
        rows = self.connection.execute(
            "SELECT id, original_name, stored_path, file_type, added_at, page_count, "
            "file_size_bytes, notes "
            "FROM project_plans WHERE project_id=? ORDER BY id",
            (project_id,),
        )
        return [
            {
                "id": plan_id,
                "original_name": original_name,
                "stored_path": stored_path,
                "file_type": file_type,
                "added_at": added_at,
                "page_count": page_count,
                "file_size_bytes": file_size_bytes,
                "notes": notes,
            }
            for plan_id, original_name, stored_path, file_type, added_at,
            page_count, file_size_bytes, notes in rows
        ]

    def add_plan_note(self, project_id, plan_id, note):
        note = note.strip()
        if not note:
            return None
        cursor = self.connection.execute(
            "SELECT notes FROM project_plans WHERE id=? AND project_id=?",
            (plan_id, project_id),
        )
        row = cursor.fetchone()
        if row is None:
            raise ValueError("Select an upload belonging to the active project.")
        updated_notes = "\n".join(part for part in (row[0].strip(), note) if part)
        self.connection.execute(
            "UPDATE project_plans SET notes=? WHERE id=? AND project_id=?",
            (updated_notes, plan_id, project_id),
        )
        self.connection.execute(
            "UPDATE projects SET updated_at=strftime('%Y-%m-%d %H:%M:%S', "
            "'now', 'localtime') WHERE id=?",
            (project_id,),
        )
        self.connection.commit()
        return updated_notes

    def set_plan_notes(self, project_id, plan_id, notes):
        updated_notes = "\n".join(
            note.strip() for note in notes if note.strip()
        )
        try:
            cursor = self.connection.execute(
                "UPDATE project_plans SET notes=? WHERE id=? AND project_id=?",
                (updated_notes, plan_id, project_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Select an upload belonging to the active project.")
            self.connection.execute(
                "UPDATE projects SET updated_at=strftime('%Y-%m-%d %H:%M:%S', "
                "'now', 'localtime') WHERE id=?",
                (project_id,),
            )
            self.connection.commit()
        except sqlite3.Error:
            self.connection.rollback()
            raise
        return updated_notes

    def update_plan_page_count(self, project_id, plan_id, page_count):
        try:
            cursor = self.connection.execute(
                "UPDATE project_plans SET page_count=? WHERE project_id=? AND id=?",
                (page_count, project_id, plan_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("The upload no longer belongs to the active project.")
            self.connection.commit()
        except sqlite3.Error:
            self.connection.rollback()
            raise

    def add_candidate_observations(self, project_id, observations):
        project_exists = self.connection.execute(
            "SELECT 1 FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if project_exists is None:
            raise ValueError(f"Project does not exist: {project_id}")
        for observation in observations:
            plan_exists = self.connection.execute(
                "SELECT 1 FROM project_plans WHERE id=? AND project_id=?",
                (observation["source_plan_id"], project_id),
            ).fetchone()
            if plan_exists is None:
                raise ValueError(
                    "A candidate observation references a plan outside the active project."
                )
        try:
            self.connection.executemany(
                "INSERT INTO candidate_observations "
                "(project_id, source_plan_id, source_page, name, value, unit, evidence, "
                "uncertainty_status, validation_error, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'unconfirmed')",
                [
                    (
                        project_id,
                        item["source_plan_id"],
                        item["source_page"],
                        item["name"],
                        item["value"],
                        item["unit"],
                        item["evidence"],
                        item["uncertainty_status"],
                        item.get("validation_error", ""),
                    )
                    for item in observations
                ],
            )
            self.connection.execute(
                "UPDATE projects SET updated_at=strftime('%Y-%m-%d %H:%M:%S', "
                "'now', 'localtime') WHERE id=?",
                (project_id,),
            )
            self.connection.commit()
        except sqlite3.Error:
            self.connection.rollback()
            raise

    def save_page_floor_suggestions(self, project_id, suggestions):
        for suggestion in suggestions:
            plan = self.connection.execute(
                "SELECT page_count FROM project_plans WHERE id=? AND project_id=?",
                (suggestion["source_plan_id"], project_id),
            ).fetchone()
            if plan is None:
                raise ValueError(
                    "A page floor suggestion references a plan outside the active project."
                )
            if not 1 <= int(suggestion["page_number"]) <= plan[0]:
                raise ValueError("A floor suggestion references an invalid page.")
        try:
            self.connection.executemany(
                "INSERT INTO page_floor_assignments "
                "(project_id, source_plan_id, page_number, source_page, "
                "suggested_floor, evidence, uncertainty_status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(project_id, source_plan_id, page_number) DO UPDATE SET "
                "source_page=excluded.source_page, "
                "suggested_floor=excluded.suggested_floor, "
                "evidence=excluded.evidence, "
                "uncertainty_status=excluded.uncertainty_status",
                [
                    (
                        project_id,
                        item["source_plan_id"],
                        item["page_number"],
                        item["source_page"],
                        item["floor_label"],
                        item["evidence"],
                        item["uncertainty_status"],
                    )
                    for item in suggestions
                ],
            )
            self.connection.commit()
        except sqlite3.Error:
            self.connection.rollback()
            raise

    def list_page_floor_assignments(self, project_id):
        saved = {}
        for row in self.connection.execute(
            "SELECT source_plan_id, page_number, source_page, suggested_floor, "
            "evidence, uncertainty_status, confirmed_floor "
            "FROM page_floor_assignments WHERE project_id=?",
            (project_id,),
        ):
            saved[(row[0], row[1])] = {
                "source_page": row[2],
                "suggested_floor": row[3],
                "evidence": row[4],
                "uncertainty_status": row[5],
                "confirmed_floor": row[6],
            }
        pages = []
        for plan in self.list_plan_files(project_id):
            for page_number in range(1, plan["page_count"] + 1):
                source_page = (
                    f"{plan['original_name']}, page {page_number} "
                    f"(upload {plan['id']})"
                )
                page = saved.get((plan["id"], page_number), {})
                pages.append({
                    "source_plan_id": plan["id"],
                    "page_number": page_number,
                    "source_page": page.get("source_page", source_page),
                    "suggested_floor": page.get("suggested_floor", ""),
                    "evidence": page.get("evidence", ""),
                    "uncertainty_status": page.get(
                        "uncertainty_status", "uncertain"
                    ),
                    "confirmed_floor": page.get("confirmed_floor", ""),
                })
        return pages

    def confirm_page_floors(self, project_id, assignments):
        if any(
            not isinstance(item.get("confirmed_floor"), str)
            or not item["confirmed_floor"].strip()
            for item in assignments
        ):
            raise ValueError("Confirm a floor label for every plan page.")
        expected_pages = {
            (page["source_plan_id"], page["page_number"])
            for page in self.list_page_floor_assignments(project_id)
        }
        supplied_pages = {
            (item["source_plan_id"], int(item["page_number"]))
            for item in assignments
        }
        if (
            len(assignments) != len(expected_pages)
            or supplied_pages != expected_pages
        ):
            raise ValueError("Confirm a floor label for every plan page.")
        try:
            for item in assignments:
                plan = self.connection.execute(
                    "SELECT original_name, page_count FROM project_plans "
                    "WHERE id=? AND project_id=?",
                    (item["source_plan_id"], project_id),
                ).fetchone()
                if plan is None:
                    raise ValueError(
                        "A floor assignment references a plan outside the active project."
                    )
                page_number = int(item["page_number"])
                if page_number < 1 or page_number > plan[1]:
                    raise ValueError("The floor assignment references an invalid page.")
                source_page = (
                    f"{plan[0]}, page {page_number} "
                    f"(upload {item['source_plan_id']})"
                )
                page_measurements = self.connection.execute(
                    "SELECT dimension_key, value FROM measurements "
                    "WHERE project_id=? AND source_page=?",
                    (project_id, source_page),
                ).fetchall()
                for dimension_key, value in page_measurements:
                    conflict = self.connection.execute(
                        "SELECT value FROM measurements WHERE project_id=? "
                        "AND dimension_key=? AND floor_label=? AND source_page<>?",
                        (
                            project_id,
                            dimension_key,
                            item["confirmed_floor"].strip(),
                            source_page,
                        ),
                    ).fetchone()
                    if conflict is not None and conflict[0] != value:
                        raise ValueError(
                            f"Conflicting {dimension_key.replace('_', ' ')} values "
                            f"would be assigned to {item['confirmed_floor'].strip()}."
                        )
                self.connection.execute(
                    "INSERT INTO page_floor_assignments "
                    "(project_id, source_plan_id, page_number, source_page, "
                    "confirmed_floor) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(project_id, source_plan_id, page_number) "
                    "DO UPDATE SET confirmed_floor=excluded.confirmed_floor",
                    (
                        project_id,
                        item["source_plan_id"],
                        page_number,
                        source_page,
                        item["confirmed_floor"].strip(),
                    ),
                )
                self.connection.execute(
                    "UPDATE measurements SET floor_label=? "
                    "WHERE project_id=? AND source_page=?",
                    (
                        item["confirmed_floor"].strip(),
                        project_id,
                        source_page,
                    ),
                )
            self.connection.execute(
                "UPDATE project_estimates SET status='stale' WHERE project_id=?",
                (project_id,),
            )
            self.connection.commit()
        except (sqlite3.Error, ValueError):
            self.connection.rollback()
            raise

    def floor_for_source_page(self, project_id, source_page):
        row = self.connection.execute(
            "SELECT confirmed_floor FROM page_floor_assignments "
            "WHERE project_id=? AND source_page=? AND confirmed_floor<>''",
            (project_id, source_page),
        ).fetchone()
        return row[0] if row is not None else ""

    def list_candidate_observations(self, project_id):
        rows = self.connection.execute(
            "SELECT id, source_plan_id, source_page, name, value, unit, evidence, "
            "uncertainty_status, validation_error, status, created_at "
            "FROM candidate_observations WHERE project_id=? ORDER BY id",
            (project_id,),
        )
        columns = (
            "id", "source_plan_id", "source_page", "name", "value", "unit",
            "evidence", "uncertainty_status", "validation_error", "status", "created_at",
        )
        return [dict(zip(columns, row)) for row in rows]

    def save_estimate(self, project_id, items, status="draft"):
        if status not in {"draft", "finalized", "stale"}:
            raise ValueError(f"Unsupported estimate status: {status}")
        if not isinstance(items, list) or not items:
            raise ValueError("An estimate must contain at least one line item.")
        project_exists = self.connection.execute(
            "SELECT 1 FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        if project_exists is None:
            raise ValueError(f"Project does not exist: {project_id}")
        items_json = json.dumps(items, allow_nan=False)
        try:
            self.connection.execute(
                "INSERT INTO project_estimates (project_id, status, items_json) "
                "VALUES (?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET "
                "status=excluded.status, items_json=excluded.items_json, "
                "updated_at=strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')",
                (project_id, status, items_json),
            )
            self.connection.execute(
                "UPDATE projects SET updated_at=strftime('%Y-%m-%d %H:%M:%S', "
                "'now', 'localtime') WHERE id=?",
                (project_id,),
            )
            self.connection.commit()
        except sqlite3.Error:
            self.connection.rollback()
            raise

    def get_estimate(self, project_id):
        row = self.connection.execute(
            "SELECT status, items_json FROM project_estimates WHERE project_id=?",
            (project_id,),
        ).fetchone()
        if row is None:
            return None
        return {"status": row[0], "items": json.loads(row[1])}

    def save_measurement(self, project_id, name, value, unit, source_page,
                         evidence, dimension_key, measurement_id=None,
                         candidate_id=None, floor_label=""):
        if dimension_key not in DIMENSION_DEFINITIONS:
            raise ValueError("Choose a supported calculation dimension.")
        if not all(
            isinstance(text, str) and text.strip()
            for text in (name, unit, source_page)
        ):
            raise ValueError("Measurement name, unit, and source are required.")
        if not isinstance(evidence, str):
            raise ValueError("Measurement evidence must be text.")
        if candidate_id is not None and not evidence.strip():
            raise ValueError("AI candidate measurements require evidence.")
        try:
            numeric_value = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError("Measurement value must be numeric.") from error
        if not math.isfinite(numeric_value) or numeric_value < 0:
            raise ValueError("Measurement value must be finite and nonnegative.")
        expected_unit = DIMENSION_DEFINITIONS[dimension_key][1]
        if unit.strip() != expected_unit:
            raise ValueError(
                f"Store this dimension in {expected_unit} after unit conversion."
            )
        if numeric_value == 0 and dimension_key not in {
            "roof_overhang_ft", "pitch_rise_in",
        }:
            raise ValueError("This calculation dimension must be greater than zero.")

        try:
            if self.connection.execute(
                "SELECT 1 FROM projects WHERE id=?", (project_id,)
            ).fetchone() is None:
                raise ValueError(f"Project does not exist: {project_id}")
            if candidate_id is not None:
                candidate = self.connection.execute(
                    "SELECT status FROM candidate_observations "
                    "WHERE id=? AND project_id=?",
                    (candidate_id, project_id),
                ).fetchone()
                if candidate is None or candidate[0] != "unconfirmed":
                    raise ValueError(
                        "The candidate no longer belongs to this project or is already confirmed."
                    )

            if measurement_id is None:
                self.connection.execute(
                    "DELETE FROM measurements WHERE project_id=? AND dimension_key=? "
                    "AND floor_label=?",
                    (project_id, dimension_key, floor_label),
                )
                cursor = self.connection.execute(
                    "INSERT INTO measurements "
                    "(project_id, name, value, unit, source_page, evidence, status, "
                    "dimension_key, floor_label) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'confirmed', ?, ?)",
                    (
                        project_id, name.strip(), numeric_value, unit.strip(),
                        source_page.strip(), evidence.strip(), dimension_key,
                        floor_label,
                    ),
                )
                measurement_id = cursor.lastrowid
            else:
                existing = self.connection.execute(
                    "SELECT 1 FROM measurements WHERE id=? AND project_id=?",
                    (measurement_id, project_id),
                ).fetchone()
                if existing is None:
                    raise ValueError("The measurement no longer belongs to this project.")
                self.connection.execute(
                    "DELETE FROM measurements WHERE project_id=? AND dimension_key=? "
                    "AND floor_label=? AND id<>?",
                    (project_id, dimension_key, floor_label, measurement_id),
                )
                self.connection.execute(
                    "UPDATE measurements SET name=?, value=?, unit=?, source_page=?, "
                    "evidence=?, status='confirmed', dimension_key=?, floor_label=? "
                    "WHERE id=? AND project_id=?",
                    (
                        name.strip(), numeric_value, unit.strip(), source_page.strip(),
                        evidence.strip(), dimension_key, floor_label,
                        measurement_id, project_id,
                    ),
                )
            if candidate_id is not None:
                self.connection.execute(
                    "UPDATE candidate_observations SET status='confirmed' "
                    "WHERE id=? AND project_id=?",
                    (candidate_id, project_id),
                )
            self.connection.execute(
                "UPDATE projects SET updated_at=strftime('%Y-%m-%d %H:%M:%S', "
                "'now', 'localtime') WHERE id=?",
                (project_id,),
            )
            self.connection.execute(
                "UPDATE project_estimates SET status='stale' WHERE project_id=?",
                (project_id,),
            )
            self.connection.commit()
        except (sqlite3.Error, ValueError):
            self.connection.rollback()
            raise
        return measurement_id

    def list_measurements(self, project_id):
        rows = self.connection.execute(
            "SELECT id, dimension_key, name, value, unit, source_page, evidence, "
            "status, floor_label "
            "FROM measurements WHERE project_id=? AND status='confirmed' "
            "AND dimension_key<>'' ORDER BY id",
            (project_id,),
        )
        columns = (
            "id", "dimension_key", "name", "value", "unit", "source_page",
            "evidence", "status", "floor_label",
        )
        return [dict(zip(columns, row)) for row in rows]

    def delete_measurement(self, project_id, measurement_id):
        try:
            cursor = self.connection.execute(
                "DELETE FROM measurements WHERE project_id=? AND id=?",
                (project_id, measurement_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("The measurement no longer belongs to this project.")
            self.connection.execute(
                "UPDATE projects SET updated_at=strftime('%Y-%m-%d %H:%M:%S', "
                "'now', 'localtime') WHERE id=?",
                (project_id,),
            )
            self.connection.execute(
                "UPDATE project_estimates SET status='stale' WHERE project_id=?",
                (project_id,),
            )
            self.connection.commit()
        except (sqlite3.Error, ValueError):
            self.connection.rollback()
            raise

    def delete_project(self, project_id):
        project_directory = self.projects_directory / str(project_id)
        if project_directory.exists():
            shutil.rmtree(project_directory)
        self.connection.execute(
            "DELETE FROM project_estimates WHERE project_id=?", (project_id,)
        )
        self.connection.execute(
            "DELETE FROM candidate_observations WHERE project_id=?", (project_id,)
        )
        self.connection.execute(
            "DELETE FROM page_floor_assignments WHERE project_id=?", (project_id,)
        )
        self.connection.execute("DELETE FROM project_plans WHERE project_id=?", (project_id,))
        self.connection.execute("DELETE FROM measurements WHERE project_id=?", (project_id,))
        self.connection.execute("DELETE FROM projects WHERE id=?", (project_id,))
        self.connection.commit()

    def close(self):
        self.connection.close()
