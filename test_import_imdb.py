"""Проверки импорта CSV-файла с рейтингом фильмов в SQLite."""

import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from database import SQLiteDatabase
from import_imdb import CSV_HEADERS, import_csv_to_database


class ImdbCsvImportTest(unittest.TestCase):
    """Проверяет импорт записей и обработку различных типов ошибок."""

    def test_import_creates_table_and_reimport_does_not_duplicate_rows(self) -> None:
        """CSV-строки сохраняются с типами, а повторный импорт обновляет их."""
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies.csv"
            database_path = temporary_path / "nested" / "movies.sqlite3"

            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                writer.writerow(
                    [
                        1,
                        "The Shawshank Redemption",
                        1994,
                        "Drama",
                        "2h 22min",
                        "USA",
                        "Frank Darabont",
                        9.3,
                        2030817,
                        "https://www.imdb.com/title/tt0111161",
                    ]
                )

            report1 = import_csv_to_database(csv_path, database_path)
            self.assertEqual(report1.total, 1)
            self.assertEqual(report1.successful, 1)
            self.assertEqual(report1.failed, 0)
            
            report2 = import_csv_to_database(csv_path, database_path)
            self.assertEqual(report2.total, 1)
            self.assertEqual(report2.successful, 1)
            self.assertEqual(report2.failed, 0)

            with SQLiteDatabase(database_path) as database:
                self.assertEqual(database.fetch_value("SELECT COUNT(*) FROM imdb_movies"), 1)
                movie = database.fetch_one(
                    "SELECT title, year, imdb_rating FROM imdb_movies WHERE rank = ?",
                    (1,),
                )

            self.assertEqual(movie["title"], "The Shawshank Redemption")
            self.assertEqual(movie["year"], 1994)
            self.assertEqual(movie["imdb_rating"], 9.3)

    def test_partial_import_saves_valid_records_and_skips_invalid(self) -> None:
        """Из пяти записей третья содержит ошибку, а остальные четыре успешно сохраняются."""
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies_with_error.csv"
            database_path = temporary_path / "test_partial.sqlite3"

            # Создаём CSV с пятью записями, в третьей — некорректный год
            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                # Запись 1: корректная
                writer.writerow(
                    [
                        1,
                        "The Shawshank Redemption",
                        1994,
                        "Drama",
                        "2h 22min",
                        "USA",
                        "Frank Darabont",
                        9.3,
                        2030817,
                        "https://www.imdb.com/title/tt0111161",
                    ]
                )
                # Запись 2: корректная
                writer.writerow(
                    [
                        2,
                        "The Godfather",
                        1972,
                        "Drama | Crime",
                        "2h 55min",
                        "USA",
                        "Francis Ford Coppola",
                        9.2,
                        1392322,
                        "https://www.imdb.com/title/tt0068646",
                    ]
                )
                # Запись 3: некорректная — год задан как строка, которую нельзя преобразовать в int
                writer.writerow(
                    [
                        3,
                        "The Dark Knight",
                        "invalid_year",  # Ошибка: невалидное значение года
                        "Drama | Action",
                        "2h 32min",
                        "USA",
                        "Christopher Nolan",
                        9.0,
                        1998623,
                        "https://www.imdb.com/title/tt0468569",
                    ]
                )
                # Запись 4: корректная
                writer.writerow(
                    [
                        4,
                        "12 Angry Men",
                        1957,
                        "Drama",
                        "1h 36min",
                        "USA",
                        "Sidney Lumet",
                        8.9,
                        571145,
                        "https://www.imdb.com/title/tt0050083",
                    ]
                )
                # Запись 5: корректная
                writer.writerow(
                    [
                        5,
                        "Schindler's List",
                        1993,
                        "Drama | Biography",
                        "3h 15min",
                        "USA",
                        "Steven Spielberg",
                        8.9,
                        1050056,
                        "https://www.imdb.com/title/tt0108052",
                    ]
                )

            # Запускаем импорт
            report = import_csv_to_database(csv_path, database_path)

            # Проверяем отчёт: 5 обработано, 4 успешно, 1 с ошибкой
            self.assertEqual(report.total, 5)
            self.assertEqual(report.successful, 4)
            self.assertEqual(report.failed, 1)
            self.assertEqual(len(report.errors), 1)

            # Проверяем информацию об ошибке
            error = report.errors[0]
            self.assertEqual(error.line_number, 4)  # Строка 4 в CSV (с учётом заголовка, строка 3 данных)
            self.assertEqual(error.title, "The Dark Knight")
            self.assertIn("строке 4", error.reason.lower())

            # Проверяем базу данных: должно быть ровно 4 записи
            with SQLiteDatabase(database_path) as database:
                self.assertEqual(database.fetch_value("SELECT COUNT(*) FROM imdb_movies"), 4)
                
                # Проверяем, что записи 1, 2, 4, 5 сохранены
                self.assertIsNotNone(database.fetch_one("SELECT * FROM imdb_movies WHERE rank = ?", (1,)))
                self.assertIsNotNone(database.fetch_one("SELECT * FROM imdb_movies WHERE rank = ?", (2,)))
                self.assertIsNone(database.fetch_one("SELECT * FROM imdb_movies WHERE rank = ?", (3,)))
                self.assertIsNotNone(database.fetch_one("SELECT * FROM imdb_movies WHERE rank = ?", (4,)))
                self.assertIsNotNone(database.fetch_one("SELECT * FROM imdb_movies WHERE rank = ?", (5,)))

    def test_missing_title_is_skipped(self) -> None:
        """У фильма отсутствует название — запись пропускается с указанием причины."""
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies_no_title.csv"
            database_path = temporary_path / "test_no_title.sqlite3"

            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                # Запись без названия
                writer.writerow(
                    [
                        1,
                        None,  # Отсутствует название
                        1994,
                        "Drama",
                        "2h 22min",
                        "USA",
                        "Frank Darabont",
                        9.3,
                        2030817,
                        "https://www.imdb.com/title/tt0111161",
                    ]
                )

            report = import_csv_to_database(csv_path, database_path)

            self.assertEqual(report.total, 1)
            self.assertEqual(report.successful, 0)
            self.assertEqual(report.failed, 1)
            self.assertEqual(len(report.errors), 1)
            self.assertIn("название", report.errors[0].reason.lower())

    def test_empty_title_is_skipped(self) -> None:
        """Название фильма пустое — запись пропускается с указанием причины."""
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies_empty_title.csv"
            database_path = temporary_path / "test_empty_title.sqlite3"

            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                # Запись с пустым названием
                writer.writerow(
                    [
                        1,
                        "   ",  # Пустое название (только пробелы)
                        1994,
                        "Drama",
                        "2h 22min",
                        "USA",
                        "Frank Darabont",
                        9.3,
                        2030817,
                        "https://www.imdb.com/title/tt0111161",
                    ]
                )

            report = import_csv_to_database(csv_path, database_path)

            self.assertEqual(report.total, 1)
            self.assertEqual(report.successful, 0)
            self.assertEqual(report.failed, 1)
            self.assertEqual(len(report.errors), 1)
            self.assertIn("название", report.errors[0].reason.lower())

    def test_integrity_error_is_handled_as_non_critical(self) -> None:
        """Нарушение ограничения SQLite для отдельной записи не прерывает импорт."""
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies_integrity.csv"
            database_path = temporary_path / "test_integrity.sqlite3"

            # Создаём базу с таблицей, имеющей строгое ограничение
            with SQLiteDatabase(database_path) as db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS imdb_movies (
                        rank INTEGER PRIMARY KEY CHECK(rank > 0),
                        title TEXT NOT NULL,
                        year INTEGER NOT NULL,
                        genre TEXT NOT NULL,
                        duration TEXT NOT NULL,
                        origin TEXT NOT NULL,
                        director TEXT NOT NULL,
                        imdb_rating REAL NOT NULL,
                        rating_count INTEGER NOT NULL,
                        imdb_link TEXT NOT NULL
                    )
                """)

            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                # Запись 1: корректная
                writer.writerow([1, "Movie One", 1994, "Drama", "2h", "USA", "Director", 9.0, 1000, "http://link"])
                # Запись 2: нарушает CHECK constraint (rank должен быть > 0)
                writer.writerow([0, "Movie Two", 1995, "Drama", "2h", "USA", "Director", 8.0, 1000, "http://link"])
                # Запись 3: корректная
                writer.writerow([2, "Movie Three", 1996, "Drama", "2h", "USA", "Director", 7.0, 1000, "http://link"])

            report = import_csv_to_database(csv_path, database_path)

            # Проверяем: 3 обработано, 2 успешно, 1 пропущена
            self.assertEqual(report.total, 3)
            self.assertEqual(report.successful, 2)
            self.assertEqual(report.failed, 1)
            self.assertIn("ограничени", report.errors[0].reason.lower())

    def test_database_operational_error_stops_import(self) -> None:
        """Критическая ошибка базы данных прерывает импорт."""
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies.csv"
            database_path = temporary_path / "test_critical.sqlite3"

            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                writer.writerow([1, "Movie One", 1994, "Drama", "2h", "USA", "Director", 9.0, 1000, "http://link"])
                writer.writerow([2, "Movie Two", 1995, "Drama", "2h", "USA", "Director", 8.0, 1000, "http://link"])

            # Имитируем критическую ошибку базы данных при попытке выполнить транзакцию
            with patch("database.SQLiteDatabase.execute") as mock_execute:
                mock_execute.side_effect = [
                    None,  # Первый вызов (CREATE TABLE) успешен
                    sqlite3.OperationalError("database is locked"),  # Второй вызов вызывает ошибку
                ]

                with self.assertRaises(RuntimeError) as context:
                    import_csv_to_database(csv_path, database_path)

                self.assertIn("критической ошибки", str(context.exception).lower())

    def test_transaction_error_during_import_stops_process(self) -> None:
        """Ошибка транзакции (например, DatabaseError) прерывает импорт.
        
        Проверяем, что критические ошибки уровня транзакции корректно
        обрабатываются и прерывают процесс импорта с RuntimeError.
        """
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies.csv"
            database_path = temporary_path / "test_transaction_error.sqlite3"

            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                writer.writerow([1, "Movie One", 1994, "Drama", "2h", "USA", "Director", 9.0, 1000, "http://link"])
                writer.writerow([2, "Movie Two", 1995, "Drama", "2h", "USA", "Director", 8.0, 1000, "http://link"])

            # Имитируем критическую ошибку при выполнении SQL внутри транзакции
            with patch("database.SQLiteDatabase.execute") as mock_execute:
                # Первый вызов (CREATE TABLE) проходит, второй (INSERT) падает с DatabaseError
                mock_execute.side_effect = [
                    None,  # CREATE TABLE успешно
                    sqlite3.DatabaseError("database disk image is malformed"),
                ]

                with self.assertRaises(RuntimeError) as context:
                    import_csv_to_database(csv_path, database_path)

                self.assertIn("критической ошибки", str(context.exception).lower())

    def test_all_valid_records_imported_successfully(self) -> None:
        """Все записи корректны — все успешно сохраняются."""
        with tempfile.TemporaryDirectory() as directory:
            temporary_path = Path(directory)
            csv_path = temporary_path / "movies_all_valid.csv"
            database_path = temporary_path / "test_all_valid.sqlite3"

            with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(CSV_HEADERS)
                writer.writerow([1, "Movie One", 1994, "Drama", "2h", "USA", "Director", 9.0, 1000, "http://link1"])
                writer.writerow([2, "Movie Two", 1995, "Comedy", "1h 30min", "UK", "Director", 8.0, 2000, "http://link2"])
                writer.writerow([3, "Movie Three", 1996, "Action", "2h 15min", "France", "Director", 7.5, 1500, "http://link3"])

            report = import_csv_to_database(csv_path, database_path)

            self.assertEqual(report.total, 3)
            self.assertEqual(report.successful, 3)
            self.assertEqual(report.failed, 0)
            self.assertEqual(len(report.errors), 0)

            with SQLiteDatabase(database_path) as database:
                self.assertEqual(database.fetch_value("SELECT COUNT(*) FROM imdb_movies"), 3)


if __name__ == "__main__":
    unittest.main()
