"""Импортирует рейтинг фильмов из CSV-файла в базу данных SQLite."""

import argparse
import csv
import logging
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from database import SQLiteDatabase


LOGGER = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_CSV_PATH = PROJECT_DIR / "imdb_top_250.csv"
DEFAULT_DATABASE_PATH = PROJECT_DIR / "base.db"

CSV_HEADERS = [
    "",
    "Title",
    "Year",
    "Genre",
    "Duration",
    "Origin",
    "Director",
    "IMDB rating",
    "Rating count",
    "IMDB link",
]

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS imdb_movies (
    rank INTEGER PRIMARY KEY,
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
"""

INSERT_MOVIE_SQL = """
INSERT OR REPLACE INTO imdb_movies (
    rank, title, year, genre, duration, origin, director,
    imdb_rating, rating_count, imdb_link
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


@dataclass
class ImportError:
    """Описание ошибки при импорте конкретной записи.
    
    Attributes:
        line_number: Номер строки в CSV-файле (включая заголовок).
        title: Название фильма, если удалось прочитать, иначе None.
        reason: Краткое описание причины ошибки.
    """
    line_number: int
    title: str | None
    reason: str


@dataclass
class ImportReport:
    """Итоговый отчёт об импорте данных из CSV в базу данных.
    
    Attributes:
        total: Общее количество обработанных записей из CSV.
        successful: Количество успешно сохранённых записей.
        failed: Количество пропущенных записей из-за ошибок.
        errors: Список всех ошибок при обработке отдельных записей.
    """
    total: int = 0
    successful: int = 0
    failed: int = 0
    errors: list[ImportError] = field(default_factory=list)


def parse_movie_row(row: dict[str, str], line_number: int) -> tuple[Any, ...]:
    """Преобразует одну строку CSV в кортеж значений для вставки в таблицу.
    
    Args:
        row: Словарь со значениями из одной строки CSV.
        line_number: Номер строки для диагностики ошибок.
    
    Returns:
        Кортеж значений в порядке столбцов таблицы ``imdb_movies``.
    
    Raises:
        ValueError: Если данные невозможно преобразовать к нужным типам.
    """
    # Проверяем, что все обязательные столбцы присутствуют
    if None in row or any(row.get(header) is None for header in CSV_HEADERS):
        raise ValueError(f"В строке {line_number} неверное число столбцов")

    # Безопасно извлекаем и проверяем название фильма
    title_value = row.get("Title")
    if title_value is None or not str(title_value).strip():
        raise ValueError(f"В строке {line_number} отсутствует или пусто название фильма")
    
    # Преобразуем значения к типам, ожидаемым в базе данных
    try:
        movie = (
            int(row[""]),
            str(title_value).strip(),
            int(row["Year"]),
            row["Genre"].strip(),
            row["Duration"].strip(),
            row["Origin"].strip(),
            row["Director"].strip(),
            float(row["IMDB rating"]),
            int(row["Rating count"]),
            row["IMDB link"].strip(),
        )
    except (TypeError, ValueError, AttributeError) as error:
        raise ValueError(f"Не удалось разобрать данные в строке {line_number}") from error

    return movie


def import_csv_to_database(csv_path: Path, database_path: Path) -> ImportReport:
    """Импортирует фильмы из CSV в SQLite, обрабатывая ошибки отдельных записей.

    Каждая запись сохраняется в отдельной транзакции. Если запись корректна,
    она добавляется в базу. Если при чтении, преобразовании или записи возникает
    ошибка, эта запись пропускается, но обработка остальных продолжается.

    Повторный запуск обновляет записи с совпадающим местом в рейтинге и
    не создаёт дубликатов.

    Args:
        csv_path: Путь к исходному CSV-файлу.
        database_path: Путь к файлу базы данных SQLite.

    Returns:
        Отчёт с количеством обработанных, успешных и пропущенных записей.
    
    Raises:
        OSError: Если CSV-файл не найден или недоступен.
        ValueError: Если структура CSV-файла не соответствует ожидаемой.
    """
    report = ImportReport()

    # Открываем CSV-файл и проверяем заголовки
    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)

        # Удаляем лишние пробелы из заголовков
        reader.fieldnames = [
            header.strip() for header in (reader.fieldnames or [])
        ]
        
        # Проверяем структуру CSV — если заголовки неверные, прерываем импорт
        if reader.fieldnames != CSV_HEADERS:
            raise ValueError(
                "Неожиданные заголовки CSV. Ожидались столбцы: "
                + ", ".join(CSV_HEADERS[1:])
            )

        # Подключаемся к базе данных и создаём таблицу (критическая операция)
        with SQLiteDatabase(database_path) as database:
            database.execute(CREATE_TABLE_SQL)

            # Обрабатываем каждую запись отдельно
            for line_number, row in enumerate(reader, start=2):
                report.total += 1
                title = None

                try:
                    # Безопасно извлекаем название фильма для отчёта об ошибках
                    title_value = row.get("Title")
                    if title_value is not None and str(title_value).strip():
                        title = str(title_value).strip()
                    
                    # Преобразуем строку CSV в кортеж значений
                    movie = parse_movie_row(row, line_number)
                    
                    # Сохраняем запись в отдельной транзакции
                    with database.transaction():
                        database.execute(INSERT_MOVIE_SQL, movie)
                    
                    report.successful += 1
                    LOGGER.debug("Строка %d: фильм '%s' успешно сохранён", line_number, title)

                except (ValueError, TypeError, AttributeError) as error:
                    # Ошибка преобразования или валидации данных конкретной записи
                    report.failed += 1
                    reason = str(error)
                    report.errors.append(ImportError(line_number, title, reason))
                    LOGGER.warning(
                        "Строка %d: не удалось импортировать фильм '%s' — %s",
                        line_number,
                        title or "(название недоступно)",
                        reason,
                    )

                except sqlite3.IntegrityError as error:
                    # Нарушение ограничений SQLite для конкретной записи
                    report.failed += 1
                    reason = f"Нарушение ограничения базы данных: {error}"
                    report.errors.append(ImportError(line_number, title, reason))
                    LOGGER.warning(
                        "Строка %d: не удалось импортировать фильм '%s' — %s",
                        line_number,
                        title or "(название недоступно)",
                        reason,
                    )

                except (sqlite3.OperationalError, sqlite3.DatabaseError, OSError) as error:
                    # Критические ошибки базы данных: блокировка, недоступность, нехватка места
                    LOGGER.error(
                        "Критическая ошибка базы данных при импорте строки %d (фильм '%s'): %s",
                        line_number,
                        title or "(название недоступно)",
                        error,
                    )
                    LOGGER.error("Импорт прерван. Успешно сохранено записей: %d", report.successful)
                    raise RuntimeError(
                        f"Импорт прерван из-за критической ошибки базы данных: {error}"
                    ) from error

    # Если CSV пустой, сообщаем об этом
    if report.total == 0:
        raise ValueError(f"CSV-файл не содержит записей: {csv_path}")

    return report


def main() -> None:
    """Разбирает аргументы командной строки и запускает импорт CSV."""
    parser = argparse.ArgumentParser(
        description="Импортирует imdb_top_250.csv в базу данных SQLite."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV_PATH,
        help=f"путь к CSV-файлу (по умолчанию: {DEFAULT_CSV_PATH})",
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=DEFAULT_DATABASE_PATH,
        help=f"путь к файлу SQLite (по умолчанию: {DEFAULT_DATABASE_PATH})",
    )
    arguments = parser.parse_args()

    # Запускаем импорт и обрабатываем критические ошибки
    try:
        report = import_csv_to_database(arguments.csv, arguments.database)
    except (OSError, ValueError, RuntimeError):
        LOGGER.exception("Импорт CSV завершился критической ошибкой")
        raise

    # Выводим итоговый отчёт об импорте
    LOGGER.info("=" * 60)
    LOGGER.info("ИТОГОВЫЙ ОТЧЁТ ОБ ИМПОРТЕ")
    LOGGER.info("=" * 60)
    LOGGER.info("CSV-файл: %s", arguments.csv)
    LOGGER.info("База данных: %s", arguments.database)
    LOGGER.info("-" * 60)
    LOGGER.info("Обработано записей: %d", report.total)
    LOGGER.info("Успешно сохранено: %d", report.successful)
    LOGGER.info("Пропущено из-за ошибок: %d", report.failed)
    LOGGER.info("-" * 60)

    # Если были ошибки, выводим их список
    if report.errors:
        LOGGER.warning("ОБНАРУЖЕНЫ ОШИБКИ ПРИ ИМПОРТЕ:")
        for error in report.errors:
            LOGGER.warning(
                "  Строка %d | Фильм: %s | Причина: %s",
                error.line_number,
                error.title or "(название недоступно)",
                error.reason,
            )
        LOGGER.info("-" * 60)
    
    LOGGER.info("Импорт завершён.")
    LOGGER.info("=" * 60)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    main()
