# Backend data-collection

Obowiązują też zasady z głównego `AGENTS.md`. Zachowanie i API opisuje dla ludzi `docs/site/data-collection.html`; po zmianie zachowania zaktualizuj tę stronę (i diagram `docs/site/architecture/data-collection.html`, jeśli zmienia się architektura).

FastAPI do zbierania wideo języka migowego: import i nagrania trafiają do MinIO, worker Celery ujednolica wideo (H.264 MP4 z zachowanymi klatkami) i liczy dane o ruchu (MediaPipe: dłonie i sylwetka, plik `.npy` z czasami klatek obok), API obsługuje zbiory, klipy, klasy i typy gestów, eksport zbiorów do zipa oraz logowanie (konta `dc_users`, tokeny JWT).

## Struktura `app/`
- `api/v1/<obszar>/router.py`: cienkie routery (auth, users, datasets, videos, import_video_jobs, import_dataset_jobs, export_dataset_jobs, exported_datasets, gesture_classes, gesture_types, s3). Logika idzie dalej:
- `services/`: logika i integracje (`video.py`, `dataset.py`, `dataset_archive.py`, `export_dataset.py`, `video_normalization.py`, `landmark_extraction.py`, `s3.py`, `auth.py`, `task_queue.py`);
- `crud/`: zapytania SQLAlchemy async; `models/`: modele ORM; `schemas/`: schematy Pydantic;
- `workers/`: konfiguracja Celery i zadania w `tasks.py`;
- `db/`: silnik, sesje i migracje przy starcie; `core/config.py`: ustawienia; `dependencies.py`: zależności FastAPI (sesja, bieżący użytkownik, admin).

## Baza i migracje
- Aplikacja używa SQLAlchemy 2.0 async (`asyncpg`), Alembic połączenia synchronicznego (`psycopg2`, `config.db_url_sync`). Sesja z `dependencies.py` robi commit po udanym żądaniu i rollback po błędzie.
- API przy każdym starcie aplikuje brakujące migracje (`app/db/migrations.py`); nieudana migracja zatrzymuje start. Worker i Flower nie migrują.
- Baza `slep` należy tylko do data-collection (language-learning ma własną bazę `language_learning` w tym samym kontenerze). Wygenerowaną migrację i tak przejrzyj przed zatwierdzeniem.
- Model, schemat Pydantic i migrację zmieniaj razem. Sumy w SQL rzutuj na `BigInteger` (inaczej `Decimal` serializuje się jako tekst).

## Zadania Celery (`app/workers/tasks.py`)
- `process_video` (import wideo), `import_dataset_archive` (zip zbioru: klasy, zbiór i zlecenia `process_video` z klipem na całe wideo, wszystko albo nic), `recompute_landmarks` (ponowne liczenie danych o ruchu istniejącego wideo) i `export_dataset_task` (zip zbioru).
- Zadanie publikuje się dopiero po commicie zlecenia (`commit_and_enqueue`); gdy publikacja się nie uda, zlecenie dostaje status `error`, a API zwraca 503.
- Worker: `acks_late=True`, `prefetch_multiplier=1`, do 3 ponowień. Błędy chwilowe wracają do `in_queue`; `PermanentTaskError`, `IntegrityError` i brak obiektu w S3 kończą zadanie od razu statusem `error`.
- Pliki tymczasowe idą do `config.tmp_dir` (w obrazie `/tmp-dir`, poza Dockerem systemowy katalog tymczasowy).
- Czasy klatek: wiersz `i` danych o ruchu to klatka wyświetlana od `timestamps[i]` s (plik `_timestamps.npy`, `landmarks.timestamps_filepath`). Nie zakładaj stałego fps: `videos.fps` to średnia do wyświetlania, a `i / fps` tylko dla danych sprzed czasów klatek. Klatki ani przy normalizacji, ani przy dekodowaniu nie są dodawane ani usuwane.

## MinIO (S3)
- `S3Service` (boto3): wideo `videos/dataset-<id>/..._<token>.mp4` (znormalizowane; oryginał jest usuwany), dane o ruchu `<stem>_<token>_landmarks.npy` i czasy klatek `<stem>_<token>_timestamps.npy`, eksporty `exports/...zip`, zipy importu zbioru `dataset-imports/...zip` (usuwane po rozpakowaniu). Rozmiary plików zapisujemy w bazie (`size_bytes`).
- Przed operacjami zmieniającymi pliki wielu wideo zrób kopię: `./scripts/backup-s3.sh` (bucket i baza `slep`).
- Modele MediaPipe są wbudowane w obraz: `/app/models/hand_landmarker.task` i `/app/models/pose_landmarker_full.task`.

## Konfiguracja (`app/core/config.py`)
Pydantic `BaseSettings` ze zmiennych środowiska albo `.env`. Domyślne wartości wskazują usługi z `docker-compose.yml` (`postgres`, `redis`, `s3`), a nie `localhost`. `JWT_SECRET` ma domyślną wartość tylko do developmentu.

## Uruchamianie i testy
- W Dockerze (z katalogu głównego): `docker compose up -d --build data-collection-api data-collection-worker data-collection-flower`. API: http://localhost:5000, Flower: http://localhost:5555, Postgres na hoście: port 5435, MinIO: 9000 (konsola 9001).
- Lokalnie: `uv sync`, `uv run uvicorn app.main:app --port 5000 --reload`, `uv run celery -A app.workers.celery_app worker --loglevel=info` (ustaw `DB_HOST`, `REDIS_URL`, `S3_URL` na `localhost`).
- Testy: `uv run pytest`. Testy na bazie wymagają `TEST_DATABASE_URL` (bez niej są pomijane), np. z jednorazowym Postgresem:
  `docker run -d --rm --name slep-test-db -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=slep -p 5499:5432 postgres:17`, potem `DB_HOST=localhost DB_PORT=5499 uv run alembic upgrade head` i `TEST_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5499/slep uv run pytest -q`.
