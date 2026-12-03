"""Local SQLite storage for estimator projects, plans, and measurements."""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from estimating_tool.plan_validation import validate_plan_file


class ProjectStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.projects_dir = data_dir / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.database_path = data_dir / "projects.sqlite3"
        self._initialize()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(self.database_path)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    finalized INTEGER NOT NULL DEFAULT 0,
                    estimate_json TEXT NOT NULL DEFAULT '[]'
                );
                CREATE TABLE IF NOT EXISTS plans (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    path TEXT NOT NULL,
                    position INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS measurements (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    value TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    source_page INTEGER,
                    source_path TEXT,
                    evidence TEXT NOT NULL,
                    status TEXT NOT NULL
                );
                """
            )
            columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(measurements)")
            }
            if {"confidence", "model_version"} & columns:
                connection.execute(
                    """
                    CREATE TABLE measurements_without_model_metadata (
                        id TEXT PRIMARY KEY,
                        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                        name TEXT NOT NULL,
                        value TEXT NOT NULL,
                        unit TEXT NOT NULL,
                        source_page INTEGER,
                        source_path TEXT,
                        evidence TEXT NOT NULL,
                        status TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO measurements_without_model_metadata (
                        id, project_id, name, value, unit, source_page,
                        source_path, evidence, status
                    )
                    SELECT id, project_id, name, value, unit, source_page,
                           source_path, evidence, status
                    FROM measurements
                    """
                )
                connection.execute("DROP TABLE measurements")
                connection.execute(
                    """
                    ALTER TABLE measurements_without_model_metadata
                    RENAME TO measurements
                    """
                )

    @staticmethod
    def _now() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")

    def create_project(self, name: str) -> dict[str, object]:
        project_id = uuid4().hex
        now = self._now()
        project_dir = self.project_dir(project_id)
        project_dir.mkdir()
        try:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO projects (id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (project_id, name.strip(), now, now),
                )
        except (OSError, sqlite3.Error):
            project_dir.rmdir()
            raise
        return self.get_project(project_id)

    def list_projects(self) -> list[dict[str, object]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM projects ORDER BY updated_at DESC, name"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_project(self, project_id: str) -> dict[str, object]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"Project not found: {project_id}")
        return dict(row)

    def project_dir(self, project_id: str) -> Path:
        return self.projects_dir / project_id

    def selected_pages_dir(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "selected_pages_for_claude"

    def add_plan(self, project_id: str, source: Path) -> dict[str, object]:
        if not source.is_file():
            raise FileNotFoundError(f"Plan file does not exist: {source}")
        validate_plan_file(source)
        plan_id = uuid4().hex
        plan_dir = self.project_dir(project_id) / "plans"
        plan_dir.mkdir(parents=True, exist_ok=True)
        destination = plan_dir / f"{plan_id}_{source.name}"
        shutil.copy2(source, destination)
        try:
            with self._connect() as connection:
                position = connection.execute(
                    "SELECT COALESCE(MAX(position), -1) + 1 FROM plans WHERE project_id = ?",
                    (project_id,),
                ).fetchone()[0]
                connection.execute(
                    "INSERT INTO plans (id, project_id, path, position) VALUES (?, ?, ?, ?)",
                    (plan_id, project_id, str(destination), position),
                )
                connection.execute(
                    "UPDATE projects SET updated_at = ?, finalized = 0 WHERE id = ?",
                    (self._now(), project_id),
                )
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return {"id": plan_id, "path": str(destination), "position": position}

    def list_plans(self, project_id: str) -> list[dict[str, object]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM plans WHERE project_id = ? ORDER BY position",
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def reorder_plans(self, project_id: str, plan_ids: list[str]) -> None:
        with self._connect() as connection:
            for position, plan_id in enumerate(plan_ids):
                connection.execute(
                    "UPDATE plans SET position = ? WHERE project_id = ? AND id = ?",
                    (position, project_id, plan_id),
                )
            connection.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (self._now(), project_id),
            )

    def remove_plan(self, project_id: str, plan_id: str) -> None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT path FROM plans WHERE project_id = ? AND id = ?",
                (project_id, plan_id),
            ).fetchone()
            if row is None:
                return
            path = Path(row["path"])
            self._ensure_project_path(project_id, path)
            connection.execute(
                "DELETE FROM plans WHERE project_id = ? AND id = ?",
                (project_id, plan_id),
            )
            connection.execute(
                "UPDATE projects SET updated_at = ?, finalized = 0 WHERE id = ?",
                (self._now(), project_id),
            )
        path.unlink(missing_ok=True)

    def add_measurement(
        self,
        project_id: str,
        *,
        name: str,
        value: str,
        unit: str,
        source_page: int | None,
        source_path: str | None,
        evidence: str,
        status: str,
    ) -> str:
        measurement_id = uuid4().hex
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO measurements (
                    id, project_id, name, value, unit, source_page, source_path,
                    evidence, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    measurement_id,
                    project_id,
                    name,
                    value,
                    unit,
                    source_page,
                    source_path,
                    evidence,
                    status,
                ),
            )
            connection.execute(
                "UPDATE projects SET updated_at = ?, finalized = 0 WHERE id = ?",
                (self._now(), project_id),
            )
        return measurement_id

    def list_measurements(self, project_id: str) -> list[dict[str, object]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM measurements WHERE project_id = ? ORDER BY rowid",
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_measurement(self, measurement_id: str, **fields: object) -> None:
        allowed = {
            "name", "value", "unit", "source_page", "source_path",
            "evidence", "status",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT project_id FROM measurements WHERE id = ?", (measurement_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Measurement not found: {measurement_id}")
            connection.execute(
                f"UPDATE measurements SET {assignments} WHERE id = ?",
                (*updates.values(), measurement_id),
            )
            connection.execute(
                "UPDATE projects SET updated_at = ?, finalized = 0 WHERE id = ?",
                (self._now(), row["project_id"]),
            )

    def save_estimate(
        self, project_id: str, lines: list[dict[str, object]], finalized: bool = False
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE projects
                SET estimate_json = ?, finalized = ?, updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(lines), int(finalized), self._now(), project_id),
            )

    def set_finalized(self, project_id: str, finalized: bool) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE projects SET finalized = ?, updated_at = ? WHERE id = ?",
                (int(finalized), self._now(), project_id),
            )

    def delete_project(self, project_id: str) -> None:
        project_dir = self.project_dir(project_id)
        if project_dir.parent != self.projects_dir:
            raise ValueError("Project directory is outside the local projects folder.")
        with self._connect() as connection:
            connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        if project_dir.exists():
            shutil.rmtree(project_dir)

    def _ensure_project_path(self, project_id: str, path: Path) -> None:
        try:
            path.resolve().relative_to(self.project_dir(project_id).resolve())
        except ValueError as error:
            raise ValueError("Stored plan path is outside its project directory.") from error
