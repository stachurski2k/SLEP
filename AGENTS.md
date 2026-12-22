# SLEP

Projekt do zbierania i opisywania nagrań polskiego języka migowego, trenowania modeli rozpoznawania gestów i nauki języka migowego. Pracujemy na Linuksie i na Windowsie (PowerShell: `npm.cmd` zamiast `npm`, `;` zamiast `&&`).

Szczegółowe zasady są w plikach `AGENTS.md` bliżej kodu; czytaj je, gdy pracujesz w danym katalogu:
- `docs/AGENTS.md`: strony dokumentacji i diagramy architektury;
- `docs/engineering-project-latex/AGENTS.md`: praca inżynierska (kompilacja, diagramy TikZ, tabele, drzewa katalogów, zrzuty ekranu w jednym stylu);
- `src/data-collection-backend/AGENTS.md`: backend data-collection (warstwy, Celery, S3, testy);
- `src/data-collection-frontend/AGENTS.md`: frontend data-collection;
- `src/language-learning-backend/AGENTS.md`: backend language-learning (baza i migracje).
- `tools/demo-video-dc/AGENTS.md`: automatyczny film demonstracyjny data-collection (scenariusz, nagranie, montaż).
- `research/isolated-sign-trainer/AGENTS.md`: trening, ocena i publikacja enkodera izolowanych glos (zgodność z test_version i model-service, dane z DC).

## Części projektu
- `src/data-collection-backend`: FastAPI + SQLAlchemy async + Alembic + Celery + MinIO + MediaPipe (Python 3.12, `uv`).
- `src/data-collection-frontend`: React 19, TypeScript, Vite, React Router, Tailwind CSS (https://localhost:3444).
- `src/language-learning-backend` i `src/language-learning-frontend`: aplikacja do nauki (https://localhost:3443).
- `src/model-service`: rozpoznawanie gestów (FastAPI, PyTorch, MediaPipe, FAISS; :5001).
- `research/`: eksperymenty i trening modeli; trening i publikacja modelu przez `research/isolated-sign-trainer`.
- `tools/demo-video-dc`: automatycznie nagrywany film demo data-collection (Playwright, edge-tts, Remotion; wszystko w Dockerze).
- `docs/site`: dokumentacja projektu (http://localhost:8088); `docs/engineering-project-latex`: praca inżynierska.
- Wspólne: `docker-compose.yml` (jeden PostgreSQL z osobnymi bazami `slep` dla data-collection i `language_learning` dla language-learning, Redis, MinIO), nakładka GPU `docker-compose.gpu.yml`, `scripts/`, `Makefile`.

## Komendy
- Cała aplikacja: `make up` / `make up-gpu` / `make down` (Windows: `.\start.ps1 [-Gpu|-Down]`); lista usług jest w `Makefile` i `start.ps1`, zmieniaj obie. Sam data-collection: `make run-dev`. Pojedyncza usługa: `docker compose up -d --build <usługa>`. `s3` i `s3-dev` zajmują ten sam port, uruchamiaj tylko jedną.
- Z GPU dla `model-service`: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d` albo `COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml` w lokalnym `.env`.
- Jednorazowo na maszynach sprzed poprawki ścieżki danych Postgresa: `./scripts/migrate-postgres-volume.sh`; sprzed wydzielenia bazy language-learning: `./scripts/migrate-ll-database.sh` (opis w `docs/site/database.html`).
- Kopia bucketu MinIO i bazy `slep`: `./scripts/backup-s3.sh` (do `s3-backup-<data>/`).
- Frontend (w katalogu aplikacji): `npm run lint` i `npm run build`.
- Backend data-collection: `uv run pytest` (testy bazy wymagają `TEST_DATABASE_URL`, patrz `src/data-collection-backend/AGENTS.md`).
- Dokumentacja: `python3 scripts/check-docs.py`.

## Zasady pracy
- Nie zostawiaj uruchomionych dev serverów ani kontenerów po pracy, chyba że użytkownik wyraźnie o to prosi.
- Nie cofaj cudzych zmian w working tree. Jeśli są niezwiązane z zadaniem, ignoruj je.
- Zbieraj tylko kontekst potrzebny do zadania i trzymaj zmiany blisko dotkniętego obszaru.
- Upraszczaj kod, unikaj zbędnych abstrakcji, preferuj istniejące wzorce projektu. Bibliotekę dodaj, jeśli realnie upraszcza rozwiązanie albo ogranicza ryzyko błędów.
- Po zmianie frontendu uruchom lint i build; po zmianie backendu adekwatne testy; przy modelach bazy sprawdź migracje Alembic.
- `docker-compose.yml` musi działać bez GPU, a `docker-compose.gpu.yml` zawiera tylko ustawienia GPU. Po zmianie compose sprawdź oba warianty `config -q`.

## Dokumentacja w każdym commicie
Każda zmiana aktualizuje odpowiednią stronę w `docs/site/` w tym samym commicie; zadanie nie jest ukończone, dopóki dokumentacja nie opisuje aktualnego działania. Zmiany architektury (nowy komponent, połączenie, endpoint, zadanie Celery, miejsce zapisu stanu, obsługa błędów) aktualizują też diagramy w `docs/site/architecture/`. Która strona opisuje który kod i jak pisać strony: `docs/AGENTS.md`.

## Konwencje wspólne
- Wygląd wszystkich aplikacji i dokumentacji opisuje `docs/site/style-guide.html`; wzorem jest language-learning (`src/language-learning-frontend/src/theme.css`, `.../src/components/ui/classes.ts`). Nowy komponent, widok albo aplikacja buduje się z tych elementów. Zmiana wspólnego stylu aktualizuje przewodnik w tym samym commicie.
- Przełącznik aplikacji (kafelek w lewym górnym rogu) ma tę samą listę w trzech plikach: `src/data-collection-frontend/src/ui/AppSwitcher.tsx`, `src/language-learning-frontend/src/components/layout/AppSwitcher.tsx` i `docs/site/assets/apps.js`. Nowa aplikacja albo zmiana portu aktualizuje wszystkie trzy.
- Style frontendu pisz w Tailwind CSS; `src/index.css` zostaw jako globalne wejście Tailwinda i bazowe style dokumentu.
- Proste błędy UI pokazuj przez `toast.error` z `sonner`, bez lokalnego stanu błędu ani paneli błędów.
- Modele SQLAlchemy, schematy Pydantic i migracje Alembic aktualizuj razem. Obie aplikacje mają własną bazę i własne migracje Alembic, aplikowane automatycznie przy starcie API. Długie operacje przenoś do Celery zamiast blokować request HTTP.
