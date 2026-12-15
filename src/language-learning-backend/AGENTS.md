# Backend language-learning

Obowiązują też zasady z głównego `AGENTS.md`. Aplikację, API i bazę opisują dla ludzi `docs/site/language-learning.html` i `docs/site/database.html`; po zmianie zachowania zaktualizuj te strony (i diagram `docs/site/architecture/language-learning.html`, jeśli zmienia się architektura).

## Baza i migracje
- Baza `language_learning` w kontenerze `postgres` (w Compose `DATABASE_URL=postgresql+asyncpg://postgres:postgres@postgres:5432/language_learning`, lokalnie domyślnie `localhost:5435/language_learning`, patrz `shared/database.py`). Baza `slep` należy do data-collection.
- Schemat tworzą migracje Alembic (`alembic/versions/`). `shared/migrations.py` aplikuje je przy każdym starcie API (`lifespan` w `main.py`); nieudana migracja zatrzymuje start. Nie używaj `create_all` ani ręcznych `ALTER TABLE` w kodzie aplikacji.
- `alembic/env.py` bierze adres z `DATABASE_URL` (zamienia asyncpg na psycopg2) i importuje modele wszystkich modułów. Nowy moduł z modelami dopisz do tych importów.
- Nowa kolumna albo tabela: zmień model w `modules/<moduł>/infrastructure/models.py`, potem w tym katalogu `uv run alembic revision --autogenerate -m "opis"`, przejrzyj plik i `uv run alembic upgrade head` (albo restart API).
- Po migracjach `modules/auth/infrastructure/seed.py` zakłada konto administratora (`DEFAULT_ADMIN_EMAIL`, `DEFAULT_ADMIN_PASSWORD`).

## Uruchamianie i testy
- W Dockerze (z katalogu głównego): `docker compose up -d --build language-learning-api`. Lokalnie: `uv sync`, `uv run uvicorn main:app --reload --port 8000`.
- Zależności są w `pyproject.toml` (z `uv.lock`) i w `requirements.txt` (z niego instaluje obraz Dockera); zmieniaj oba.
- Testy: `uv run pytest`. Nie potrzebują bazy: `tests/conftest.py` wyłącza start aplikacji (migracje, admin), a serwisy są podmieniane przez `dependency_overrides`.
