"""Проверки публичного поведения класса SQLiteDatabase."""

import unittest

from database import SQLiteDatabase


class SQLiteDatabaseTest(unittest.TestCase):
    """Проверяет основные операции с временной базой SQLite в памяти."""

    def setUp(self) -> None:
        """Создаёт таблицу для каждого теста."""
        self.db = SQLiteDatabase(":memory:")
        self.db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")

    def tearDown(self) -> None:
        """Закрывает подключение после каждого теста."""
        self.db.close()

    def test_crud_operations_and_reading(self) -> None:
        """Добавление, чтение, обновление и удаление возвращают ожидаемый результат."""
        user_id = self.db.insert("INSERT INTO users (name) VALUES (?)", ("Анна",))

        self.assertEqual(self.db.fetch_one("SELECT name FROM users WHERE id = ?", (user_id,))["name"], "Анна")
        self.assertEqual(self.db.update("UPDATE users SET name = ? WHERE id = ?", ("Мария", user_id)), 1)
        self.assertEqual(self.db.fetch_value("SELECT name FROM users WHERE id = ?", (user_id,)), "Мария")
        self.assertEqual(self.db.delete("DELETE FROM users WHERE id = ?", (user_id,)), 1)
        self.assertIsNone(self.db.fetch_one("SELECT * FROM users WHERE id = ?", (user_id,)))

    def test_transaction_is_rolled_back_after_error(self) -> None:
        """Исключение внутри транзакции отменяет добавленные данные."""
        with self.assertRaises(RuntimeError):
            with self.db.transaction():
                self.db.insert("INSERT INTO users (name) VALUES (?)", ("Анна",))
                raise RuntimeError("Тестовая ошибка")

        self.assertEqual(self.db.fetch_value("SELECT COUNT(*) FROM users"), 0)

    def test_context_manager_opens_and_closes_connection(self) -> None:
        """Контекстный менеджер создаёт подключение и закрывает его после блока."""
        database = SQLiteDatabase(":memory:")

        with database as db:
            self.assertTrue(db.is_connected)
            db.execute("CREATE TABLE notes (text TEXT NOT NULL)")
            db.insert("INSERT INTO notes (text) VALUES (?)", ("Проверка",))
            self.assertEqual(db.fetch_value("SELECT text FROM notes"), "Проверка")

        self.assertFalse(database.is_connected)

    def test_database_operations_are_logged_without_parameters(self) -> None:
        """Операции пишут технические сообщения, не раскрывая параметры запроса."""
        secret_name = "секретное_имя"

        with self.assertLogs("database", level="DEBUG") as logs:
            self.db.insert("INSERT INTO users (name) VALUES (?)", (secret_name,))

        log_output = "\n".join(logs.output)
        self.assertIn("Добавляется запись в SQLite", log_output)
        self.assertIn("Запись добавлена в SQLite", log_output)
        self.assertNotIn(secret_name, log_output)


if __name__ == "__main__":
    unittest.main()
