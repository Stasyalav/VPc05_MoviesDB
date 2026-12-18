"""Синхронная обёртка над SQLite с безопасной передачей параметров запросов."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, Mapping, Sequence


Parameters = Sequence[Any] | Mapping[str, Any]
LOGGER = logging.getLogger(__name__)


class SQLiteDatabase:
    """Управляет подключением к SQLite и типовыми операциями с данными.

    Экземпляр можно использовать как контекстный менеджер. В этом случае
    подключение открывается при входе в блок ``with`` и гарантированно
    закрывается при выходе из него.
    """

    def __init__(
        self,
        database: str | Path,
        *,
        timeout: float = 5.0,
        detect_types: int = 0,
    ) -> None:
        """Сохраняет настройки подключения, но не открывает его.

        Args:
            database: Путь к файлу базы данных или ``":memory:"``.
            timeout: Время ожидания освобождения заблокированной базы в секундах.
            detect_types: Флаги преобразования типов из модуля ``sqlite3``.
        """
        self.database = str(database)
        self.timeout = timeout
        self.detect_types = detect_types
        self._connection: sqlite3.Connection | None = None
        self._transaction_depth = 0
        LOGGER.debug("Создан объект SQLiteDatabase для базы %s", self.database)

    def connect(self) -> "SQLiteDatabase":
        """Открывает подключение к базе данных и возвращает текущий экземпляр.

        Повторный вызов при уже открытом подключении безопасен и не создаёт
        новое соединение.
        """
        if self._connection is None:
            LOGGER.info("Открывается подключение к SQLite: %s", self.database)
            try:
                self._connection = sqlite3.connect(
                    self.database,
                    timeout=self.timeout,
                    detect_types=self.detect_types,
                )
            except sqlite3.Error:
                LOGGER.exception("Не удалось подключиться к SQLite: %s", self.database)
                raise
            self._connection.row_factory = sqlite3.Row
            LOGGER.info("Подключение к SQLite открыто: %s", self.database)
        else:
            LOGGER.debug("Подключение к SQLite уже открыто: %s", self.database)
        return self

    def close(self) -> None:
        """Закрывает подключение к базе данных.

        Незавершённая транзакция перед закрытием откатывается, чтобы не
        сохранить частично выполненные изменения.
        """
        if self._connection is not None:
            if self._connection.in_transaction:
                LOGGER.warning("Незавершённая транзакция откатывается при закрытии базы")
                self._connection.rollback()
            self._connection.close()
            self._connection = None
            self._transaction_depth = 0
            LOGGER.info("Подключение к SQLite закрыто: %s", self.database)
        else:
            LOGGER.debug("Закрытие пропущено: подключение к SQLite уже закрыто")

    def __enter__(self) -> "SQLiteDatabase":
        """Открывает подключение для использования в блоке ``with``."""
        LOGGER.debug("Вход в контекстный менеджер SQLiteDatabase")
        return self.connect()

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        """Откатывает изменения при ошибке и закрывает подключение."""
        if exc_type is not None:
            LOGGER.warning("Контекст SQLiteDatabase завершён с ошибкой; изменения отменяются")
            self.rollback()
        else:
            LOGGER.debug("Контекст SQLiteDatabase завершён успешно")
        self.close()

    @property
    def connection(self) -> sqlite3.Connection:
        """Возвращает активное подключение или открывает его при необходимости."""
        LOGGER.debug("Запрошено активное подключение к SQLite")
        return self.connect()._connection  # type: ignore[return-value]

    @property
    def is_connected(self) -> bool:
        """Сообщает, открыто ли в данный момент подключение к базе данных."""
        connected = self._connection is not None
        LOGGER.debug("Проверено состояние подключения к SQLite: %s", connected)
        return connected

    @contextmanager
    def cursor(self) -> Generator[sqlite3.Cursor, None, None]:
        """Предоставляет курсор и закрывает его после завершения блока ``with``."""
        LOGGER.debug("Создаётся курсор SQLite")
        cursor = self.connection.cursor()
        try:
            yield cursor
        finally:
            cursor.close()
            LOGGER.debug("Курсор SQLite закрыт")

    @contextmanager
    def transaction(self) -> Generator[None, None, None]:
        """Выполняет операции как единую транзакцию.

        При исключении все изменения из блока отменяются. Вложенные блоки
        поддерживаются: фактическое подтверждение выполняется при выходе из
        внешнего блока.
        """
        if self._transaction_depth == 0:
            LOGGER.info("Начата транзакция SQLite")
            self.connection.execute("BEGIN")
        else:
            LOGGER.debug("Начат вложенный блок транзакции SQLite")
        self._transaction_depth += 1
        try:
            yield
        except Exception:
            self._transaction_depth = 0
            self.connection.rollback()
            LOGGER.exception("Транзакция SQLite отменена из-за ошибки")
            raise
        else:
            self._transaction_depth -= 1
            if self._transaction_depth == 0:
                self.connection.commit()
                LOGGER.info("Транзакция SQLite подтверждена")
            else:
                LOGGER.debug("Завершён вложенный блок транзакции SQLite")

    def commit(self) -> None:
        """Явно подтверждает текущую транзакцию."""
        LOGGER.info("Транзакция SQLite подтверждается явно")
        self.connection.commit()
        self._transaction_depth = 0

    def rollback(self) -> None:
        """Явно отменяет все неподтверждённые изменения."""
        LOGGER.info("Транзакция SQLite отменяется явно")
        self.connection.rollback()
        self._transaction_depth = 0

    def execute(self, sql: str, parameters: Parameters = ()) -> int:
        """Выполняет изменяющий SQL-запрос и возвращает число затронутых строк.

        Используйте ``?`` или именованные параметры SQLite вместо подстановки
        значений в строку SQL.
        """
        LOGGER.debug("Выполняется изменяющий SQL-запрос")
        try:
            with self.cursor() as cursor:
                cursor.execute(sql, parameters)
                rowcount = cursor.rowcount
        except sqlite3.Error:
            LOGGER.exception("Не удалось выполнить изменяющий SQL-запрос")
            raise
        self._commit_if_needed()
        LOGGER.debug("Изменяющий SQL-запрос выполнен, затронуто строк: %s", rowcount)
        return rowcount

    def executemany(self, sql: str, parameters: Sequence[Parameters]) -> int:
        """Выполняет один изменяющий запрос для нескольких наборов параметров."""
        LOGGER.debug("Выполняется пакет изменяющих SQL-запросов")
        try:
            with self.cursor() as cursor:
                cursor.executemany(sql, parameters)
                rowcount = cursor.rowcount
        except sqlite3.Error:
            LOGGER.exception("Не удалось выполнить пакет изменяющих SQL-запросов")
            raise
        self._commit_if_needed()
        LOGGER.debug("Пакет SQL-запросов выполнен, затронуто строк: %s", rowcount)
        return rowcount

    def execute_script(self, script: str) -> None:
        """Выполняет SQL-скрипт, например набор команд создания таблиц.

        Скрипт не принимает параметры, поэтому не формируйте его из
        непроверенных пользовательских данных.
        """
        LOGGER.debug("Выполняется SQL-скрипт")
        try:
            self.connection.executescript(script)
        except sqlite3.Error:
            LOGGER.exception("Не удалось выполнить SQL-скрипт")
            raise
        self._commit_if_needed()
        LOGGER.debug("SQL-скрипт выполнен")

    def fetch_one(self, sql: str, parameters: Parameters = ()) -> sqlite3.Row | None:
        """Возвращает первую строку результата ``SELECT`` либо ``None``."""
        LOGGER.debug("Читается одна строка из SQLite")
        try:
            with self.cursor() as cursor:
                cursor.execute(sql, parameters)
                row = cursor.fetchone()
        except sqlite3.Error:
            LOGGER.exception("Не удалось прочитать строку из SQLite")
            raise
        LOGGER.debug("Чтение одной строки завершено; строка найдена: %s", row is not None)
        return row

    def fetch_all(self, sql: str, parameters: Parameters = ()) -> list[sqlite3.Row]:
        """Возвращает все строки результата ``SELECT``."""
        LOGGER.debug("Читаются все строки из SQLite")
        try:
            with self.cursor() as cursor:
                cursor.execute(sql, parameters)
                rows = cursor.fetchall()
        except sqlite3.Error:
            LOGGER.exception("Не удалось прочитать строки из SQLite")
            raise
        LOGGER.debug("Чтение всех строк завершено; получено строк: %s", len(rows))
        return rows

    def fetch_value(self, sql: str, parameters: Parameters = ()) -> Any | None:
        """Возвращает первый столбец первой строки или ``None`` при пустом результате."""
        LOGGER.debug("Читается одно значение из SQLite")
        row = self.fetch_one(sql, parameters)
        value = None if row is None else row[0]
        LOGGER.debug("Чтение одного значения завершено; значение найдено: %s", value is not None)
        return value

    def insert(self, sql: str, parameters: Parameters = ()) -> int:
        """Добавляет запись и возвращает её идентификатор ``lastrowid``."""
        LOGGER.debug("Добавляется запись в SQLite")
        try:
            with self.cursor() as cursor:
                cursor.execute(sql, parameters)
                identifier = cursor.lastrowid
        except sqlite3.Error:
            LOGGER.exception("Не удалось добавить запись в SQLite")
            raise
        self._commit_if_needed()
        LOGGER.debug("Запись добавлена в SQLite; идентификатор: %s", identifier)
        return identifier

    def update(self, sql: str, parameters: Parameters = ()) -> int:
        """Обновляет записи и возвращает число изменённых строк."""
        LOGGER.debug("Запрошено обновление записей в SQLite")
        return self.execute(sql, parameters)

    def delete(self, sql: str, parameters: Parameters = ()) -> int:
        """Удаляет записи и возвращает число удалённых строк."""
        LOGGER.debug("Запрошено удаление записей из SQLite")
        return self.execute(sql, parameters)

    def table_exists(self, table_name: str) -> bool:
        """Проверяет существование таблицы с указанным именем."""
        LOGGER.debug("Проверяется существование таблицы SQLite")
        exists = self.fetch_value(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ) is not None
        LOGGER.debug("Проверка существования таблицы завершена: %s", exists)
        return exists

    def list_tables(self) -> list[str]:
        """Возвращает имена пользовательских таблиц в базе данных."""
        LOGGER.debug("Запрашивается список таблиц SQLite")
        rows = self.fetch_all(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        tables = [row["name"] for row in rows]
        LOGGER.debug("Список таблиц SQLite получен; таблиц: %s", len(tables))
        return tables

    def _commit_if_needed(self) -> None:
        """Подтверждает изменение, если оно выполнено вне блока транзакции."""
        if self._transaction_depth == 0:
            LOGGER.debug("Изменения SQLite подтверждаются автоматически")
            self.connection.commit()
        else:
            LOGGER.debug("Автоматическое подтверждение отложено до завершения транзакции")
