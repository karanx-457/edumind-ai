"""SQLite storage. The Streamlit app uses a separate in-memory database per session."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

DB_PATH = Path(__file__).resolve().parent / "edumind.db"


class StudyDatabase:
    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.lock = RLock()
        self.init_db()

    @contextmanager
    def get_connection(self):
        with self.lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    def close(self):
        with self.lock:
            self.conn.close()

    def init_db(self):
        with self.get_connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_name TEXT NOT NULL,
                    file_hash TEXT UNIQUE NOT NULL,
                    content TEXT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS quizzes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id),
                    questions TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    score INTEGER,
                    total INTEGER NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS flashcards (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id),
                    cards TEXT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def save_document(self, file_name, file_hash, content):
        with self.get_connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO documents (file_name, file_hash, content) VALUES (?, ?, ?)",
                (file_name, file_hash, content),
            )
            row = conn.execute(
                "SELECT id FROM documents WHERE file_hash = ?", (file_hash,)
            ).fetchone()
            return row["id"]

    def save_quiz(self, document_id, questions, difficulty):
        if not questions:
            raise ValueError("Quiz cannot be empty.")
        with self.get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO quizzes (document_id, questions, difficulty, total) VALUES (?, ?, ?, ?)",
                (document_id, json.dumps(questions, ensure_ascii=False), difficulty, len(questions)),
            )
            return cursor.lastrowid

    def update_quiz_score(self, quiz_id, score):
        with self.get_connection() as conn:
            cursor = conn.execute(
                "UPDATE quizzes SET score = ? WHERE id = ? AND ? BETWEEN 0 AND total",
                (score, quiz_id, score),
            )
            if cursor.rowcount != 1:
                raise ValueError("Invalid quiz or score.")

    def save_flashcards(self, document_id, cards):
        if not cards:
            raise ValueError("Flashcards cannot be empty.")
        with self.get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO flashcards (document_id, cards) VALUES (?, ?)",
                (document_id, json.dumps(cards, ensure_ascii=False)),
            )
            return cursor.lastrowid

    def get_documents(self):
        with self.get_connection() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT id, file_name, created_at FROM documents ORDER BY id DESC"
            ).fetchall()]

    def get_quizzes(self, document_id):
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM quizzes WHERE document_id = ? ORDER BY id DESC",
                (document_id,),
            ).fetchall()
            results = [dict(row) for row in rows]
            for item in results:
                item["questions"] = json.loads(item["questions"])
            return results

    def get_flashcards(self, document_id):
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM flashcards WHERE document_id = ? ORDER BY id DESC",
                (document_id,),
            ).fetchall()
            results = [dict(row) for row in rows]
            for item in results:
                item["cards"] = json.loads(item["cards"])
            return results


# Compatibility for the original local test_db.py. The public app never uses
# these disk-backed functions; it uses its own StudyDatabase instance.
def _local_call(method, *args):
    database = StudyDatabase(DB_PATH)
    try:
        return getattr(database, method)(*args)
    finally:
        database.close()


def init_db():
    _local_call("init_db")


def save_document(file_name, file_hash, content):
    return _local_call("save_document", file_name, file_hash, content)


def save_quiz(document_id, questions, difficulty):
    return _local_call("save_quiz", document_id, questions, difficulty)


def update_quiz_score(quiz_id, score):
    return _local_call("update_quiz_score", quiz_id, score)


def save_flashcards(document_id, cards):
    return _local_call("save_flashcards", document_id, cards)


def get_documents():
    return _local_call("get_documents")


def get_quizzes(document_id):
    return _local_call("get_quizzes", document_id)


def get_flashcards(document_id):
    return _local_call("get_flashcards", document_id)
