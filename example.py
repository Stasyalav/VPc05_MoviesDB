"""Пример использования класса SQLiteDatabase."""

import logging
from pathlib import Path

from database import SQLiteDatabase


# База будет создана SQLite при первом подключении, если файла ещё нет.
DATABASE_PATH = Path(__file__).resolve().parent / "data" / "example.sqlite3"


def main() -> None:
    """Создаёт таблицу и последовательно демонстрирует CRUD-операции."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    with SQLiteDatabase(DATABASE_PATH) as db:
        # Создание таблицы выполняется только при первом запуске примера.
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE
            )
            """
        )

        # Добавление новой записи.
        user_id = db.insert(
            "INSERT INTO users (name, email) VALUES (?, ?)",
            ("Анна Иванова", "anna.ivanova@example.com"),
        )
        print(f"Добавлен пользователь с id={user_id}")

        # Чтение одной записи по идентификатору.
        user = db.fetch_one("SELECT id, name, email FROM users WHERE id = ?", (user_id,))
        if user is not None:
            print(f"Прочитана запись: id={user['id']}, имя={user['name']}, email={user['email']}")

        # Обновление добавленной записи.
        updated_rows = db.update(
            "UPDATE users SET name = ? WHERE id = ?",
            ("Анна Петрова", user_id),
        )
        print(f"Обновлено записей: {updated_rows}")

        # Чтение всех записей таблицы.
        users = db.fetch_all("SELECT id, name, email FROM users ORDER BY id")
        print("Пользователи в базе:")
        for current_user in users:
            print(f"  {current_user['id']}: {current_user['name']} ({current_user['email']})")

        # Удаление именно той записи, которая была добавлена в этом запуске.
        deleted_rows = db.delete("DELETE FROM users WHERE id = ?", (user_id,))
        print(f"Удалено записей: {deleted_rows}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    main()
