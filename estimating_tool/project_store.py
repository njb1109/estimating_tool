import sqlite3
import shutil
from pathlib import Path
from uuid import uuid4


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
            "CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY, name TEXT)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS measurements "
            "(id INTEGER PRIMARY KEY, project_id INTEGER, name TEXT, value REAL, unit TEXT, "
            "source_page TEXT, evidence TEXT, status TEXT)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS project_plans "
            "(id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, original_name TEXT NOT NULL, "
            "stored_path TEXT NOT NULL, file_type TEXT NOT NULL, added_at TEXT NOT NULL DEFAULT "
            "(strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')))"
        )
        self.connection.commit()

    def list_projects(self):
        return list(self.connection.execute("SELECT id, name FROM projects ORDER BY id"))

    def create_project(self, name):
        cursor = self.connection.execute("INSERT INTO projects (name) VALUES (?)", (name,))
        self.connection.commit()
        return cursor.lastrowid

    def import_plan_file(self, project_id, source_path):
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
                "(project_id, original_name, stored_path, file_type) VALUES (?, ?, ?, ?)",
                (project_id, source.name, str(stored_path), source.suffix.lower()),
            )
            self.connection.commit()
        except sqlite3.Error:
            self.connection.rollback()
            if stored_path.exists():
                stored_path.unlink()
            raise
        return {
            "original_name": source.name,
            "stored_path": str(stored_path),
            "file_type": source.suffix.lower(),
            "added_at": self.connection.execute(
                "SELECT added_at FROM project_plans WHERE stored_path=?", (str(stored_path),)
            ).fetchone()[0],
        }

    def list_plan_files(self, project_id):
        rows = self.connection.execute(
            "SELECT original_name, stored_path, file_type, added_at "
            "FROM project_plans WHERE project_id=? ORDER BY id",
            (project_id,),
        )
        return [
            {
                "original_name": original_name,
                "stored_path": stored_path,
                "file_type": file_type,
                "added_at": added_at,
            }
            for original_name, stored_path, file_type, added_at in rows
        ]

    def delete_project(self, project_id):
        project_directory = self.projects_directory / str(project_id)
        if project_directory.exists():
            shutil.rmtree(project_directory)
        self.connection.execute("DELETE FROM project_plans WHERE project_id=?", (project_id,))
        self.connection.execute("DELETE FROM measurements WHERE project_id=?", (project_id,))
        self.connection.execute("DELETE FROM projects WHERE id=?", (project_id,))
        self.connection.commit()

    def close(self):
        self.connection.close()
