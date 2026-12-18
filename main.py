
from database import SQLiteDatabase
from pprint import pprint
from pathlib import Path
import sqlite3


# Путь к существующей базе данных
DB_PATH = Path(__file__).parent / "base.db"


# Вывод результатов поиска
def show_results(results):
    if results:
        pprint([dict(row) for row in results])
    else:
        print("Фильмы не найдены.")


# 1. Поиск фильмов по жанру
def search_by_genre():
    genre = input("Введите жанр: ").strip()

    with SQLiteDatabase(DB_PATH) as db:
        results = db.fetch_all(
            "SELECT * FROM imdb_movies WHERE genre LIKE ?",
            (f"%{genre}%",)
        )

    show_results(results)


# 2. Удаление фильмов старше указанного года
def delete_old_movies():
    year = int(input("Фильмы старше какого года удалить? "))

    confirm = input(
        f"Удалить все фильмы, выпущенные до {year} года? (да/нет): "
    )

    if confirm.strip().lower() == "да":
        with SQLiteDatabase(DB_PATH) as db:
            deleted_count = db.delete(
                "DELETE FROM imdb_movies WHERE year < ?",
                (year,)
            )

        print(f"Удалено фильмов: {deleted_count}")
    else:
        print("Удаление отменено.")


# 3. Добавление нового фильма
def add_movie():
    title = input("Название фильма: ")
    year = int(input("Год выпуска: "))
    genre = input("Жанр: ")
    duration = input("Продолжительность: ")
    origin = input("Страна: ")
    director = input("Режиссёр: ")
    imdb_rating = float(input("Рейтинг IMDb: "))
    rating_count = int(input("Количество оценок: "))
    imdb_link = input("Ссылка на IMDb: ")

    if not 0 <= imdb_rating <= 10:
        print("Рейтинг должен быть от 0 до 10.")
        return

    if rating_count < 0:
        print("Количество оценок не может быть отрицательным.")
        return

    with SQLiteDatabase(DB_PATH) as db:
        db.insert(
            """
            INSERT INTO imdb_movies (
                rank, title, year, genre, duration,
                origin, director, imdb_rating,
                rating_count, imdb_link
            )
            VALUES (
                (SELECT COALESCE(MAX(rank), 0) + 1 FROM imdb_movies),
                ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                title, year, genre, duration,
                origin, director, imdb_rating,
                rating_count, imdb_link
            )
        )

    print("Фильм успешно добавлен.")


# 4. Количество фильмов в базе
def count_movies():
    with SQLiteDatabase(DB_PATH) as db:
        total = db.fetch_value(
            "SELECT COUNT(*) FROM imdb_movies"
        )

    print(f"Количество фильмов в базе: {total}")


# 5. Топ-5 фильмов по рейтингу
def top_movies():
    with SQLiteDatabase(DB_PATH) as db:
        results = db.fetch_all(
            """
            SELECT title, year, imdb_rating
            FROM imdb_movies
            ORDER BY imdb_rating DESC
            LIMIT 5
            """
        )

    show_results(results)


# 6. Поиск фильма по слову в названии
def search_by_title():
    word = input("Введите слово из названия фильма: ").strip()

    with SQLiteDatabase(DB_PATH) as db:
        results = db.fetch_all(
            "SELECT * FROM imdb_movies WHERE title LIKE ?",
            (f"%{word}%",)
        )

    show_results(results)


# 7. Топ-10 фильмов после 2015 года по рейтингу
def top_recent_movies():
    with SQLiteDatabase(DB_PATH) as db:
        results = db.fetch_all(
            """
            SELECT title, year, imdb_rating
            FROM imdb_movies
            WHERE year > 2015
            ORDER BY imdb_rating DESC
            LIMIT 10
            """
        )

    show_results(results)


# Главное меню
def main():
    if not DB_PATH.is_file():
        print(f"Файл базы данных не найден: {DB_PATH}")
        return

    while True:
        print("\n========== МЕНЮ ==========")
        print("1. Поиск фильмов по жанру")
        print("2. Удали фильмы старше .... года")
        print("3. Добавить новый фильм")
        print("4. Показать количество фильмов в базе")
        print("5. Топ-5 фильмов по рейтингу")
        print("6. Поиск фильма по слову в названии")
        print("7. Топ-10 фильмов после 2015 года по рейтингу")
        print("0. Выход")
        print("==========================")

        choice = input("Выберите действие: ").strip()

        try:
            if choice == "1":
                search_by_genre()

            elif choice == "2":
                delete_old_movies()

            elif choice == "3":
                add_movie()

            elif choice == "4":
                count_movies()

            elif choice == "5":
                top_movies()

            elif choice == "6":
                search_by_title()

            elif choice == "7":
                top_recent_movies()
            
            elif choice == "0":
                print("До свидания!")
                break

            else:
                print("Неверный пункт меню.")

        except ValueError:
            print("Ошибка: введите корректное числовое значение.")

        except sqlite3.Error as error:
            print(f"Ошибка базы данных: {error}")


if __name__ == "__main__":
    main()
