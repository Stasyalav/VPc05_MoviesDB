from database import SQLiteDatabase
from pathlib import Path

DB_PATH = Path(__file__).parent / "base.db"

with SQLiteDatabase(DB_PATH) as db:
    db.execute("VACUUM")

print("Оптимизация базы данных завершена.")