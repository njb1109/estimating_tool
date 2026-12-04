import sqlite3
from pathlib import Path


class ProjectStore:
    def __init__(self, database_path=None):
        app_dir = Path.home() / ".estimating_tool"
        app_dir.mkdir(parents=True, exist_ok=True)
        self.database_path = Path(database_path or app_dir / "projects.sqlite3")
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(self.database_path))
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY, name TEXT)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS measurements "
            "(id INTEGER PRIMARY KEY, project_id INTEGER, name TEXT, value REAL, unit TEXT, "
            "source_page TEXT, evidence TEXT, status TEXT)"
        )
        self.connection.commit()

    def list_projects(self):
        return list(self.connection.execute("SELECT id, name FROM projects ORDER BY id"))

    def create_project(self, name):
        cursor = self.connection.execute("INSERT INTO projects (name) VALUES (?)", (name,))
        self.connection.commit()
        return cursor.lastrowid

    def delete_project(self, project_id):
        self.connection.execute("DELETE FROM measurements WHERE project_id=?", (project_id,))
        self.connection.execute("DELETE FROM projects WHERE id=?", (project_id,))
        self.connection.commit()

    def close(self):
        self.connection.close()
