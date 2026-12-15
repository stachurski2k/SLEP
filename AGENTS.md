# SLEP

Projekt do tłumaczenia języka migowego oraz zbierania i opisywania danych wideo.
Środowisko robocze: Windows 11, PowerShell.

## Stack
- Frontend: React 19, TypeScript, Vite, React Router, Tailwind CSS, ESLint.
- Backend: Python 3.12, FastAPI, Pydantic, SQLAlchemy async, Alembic, PostgreSQL, Redis, Celery, MinIO/S3, MediaPipe.
- Infrastruktura lokalna: Docker Compose, `uv` dla backendu, `npm.cmd` dla frontendu na PowerShellu.

## Najważniejsze ścieżki
- Frontend: `src/data-collection-frontend`
- Główna aplikacja frontendu: `src/data-collection-frontend/src/App.tsx`
- Routing frontendu: `src/data-collection-frontend/src/routes.ts`
- Backend: `src/data-collection-backend`
- API FastAPI: `src/data-collection-backend/app/main.py`
- Routery backendu: `src/data-collection-backend/app/api/v1`
- Konfiguracja backendu: `src/data-collection-backend/app/core/config.py`
- Docker Compose: `docker-compose.yml`; nakładka GPU dla `model-service`: `docker-compose.gpu.yml`
- Dokumentacja architektury: `docs/architecture/` (`index.html`, `data-collection.html`, `language-learning.html`); po `docker compose up architecture-docs -d` dostępna pod `http://localhost:8088/`

## Komendy
- Uruchomienie środowiska dev: `docker compose up s3-dev data-collection-api data-collection-worker data-collection-flower postgres redis -d`
- Zatrzymanie środowiska: `docker compose down`
- Jednorazowo na maszynach sprzed poprawki ścieżki danych Postgresa: `./scripts/migrate-postgres-volume.sh` (przenosi dane z wolumenu anonimowego do `slep_postgres-data`, robi kopię `pg_dumpall`, starego wolumenu nie usuwa).
- Uruchomienie z GPU (karta NVIDIA + `nvidia-container-toolkit`): `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d`. Na stałe: `COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml` w lokalnym `.env`. Bez nakładki `model-service` liczy na CPU.
- Frontend lint: `cd src/data-collection-frontend; npm.cmd run lint`
- Frontend build: `cd src/data-collection-frontend; npm.cmd run build`
- Backend testy: `cd src/data-collection-backend; uv run pytest`
- Backend migracje: `data-collection-api` aplikuje brakujące migracje przy każdym starcie (także lokalny `uvicorn`). Ręcznie: `cd src/data-collection-backend; uv run alembic upgrade head`
- Backend rebuild: `docker compose up --build --force-recreate data-collection-api -d`

## Zasady dla agenta
- Nie zostawiaj uruchomionych dev serverów ani kontenerów po pracy, chyba że użytkownik wyraźnie o to prosi.
- Nie cofaj cudzych zmian w working tree. Jeśli są niezwiązane z zadaniem, ignoruj je.
- Zbieraj tylko kontekst potrzebny do zadania i trzymaj zmiany blisko dotkniętego obszaru.
- Upraszczaj kod, unikaj zbędnych abstrakcji, preferuj istniejące wzorce projektu.
- Możesz dodać bibliotekę, jeśli realnie upraszcza rozwiązanie albo ogranicza ryzyko błędów.
- Utrzymuj oba pliki compose: `docker-compose.yml` musi działać bez GPU, a `docker-compose.gpu.yml` zawiera tylko ustawienia GPU. Przy zmianie usługi `model-service` (nazwa, struktura) albo konfiguracji GPU zaktualizuj oba pliki i sprawdź oba warianty: `docker compose config -q` oraz `docker compose -f docker-compose.yml -f docker-compose.gpu.yml config -q`.
- Przy zmianach frontendu uruchom `npm.cmd run lint` i `npm.cmd run build`, jeśli jest to wykonalne.
- Przy zmianach backendu uruchom adekwatne testy przez `uv run pytest`; przy modelach bazy sprawdź migracje Alembic.
- Jeśli zmiana dotyczy architektury, zaktualizuj w tym samym PR pliki w `docs/architecture/`. Za zmianę architektury uznaj:
  - nowy lub usunięty komponent, usługę albo kontener;
  - nowe połączenie między komponentami (HTTP, kolejka, baza, S3);
  - zmianę miejsca, w którym zapisywany jest stan;
  - nowy lub zmieniony endpoint;
  - zmianę zadania Celery albo przebiegu funkcjonalności end-to-end;
  - zmianę obsługi błędów i ponowień.

## Dokumentacja architektury (`docs/architecture/*.html`)
- Nowy plik dopisz jako kartę w `docs/architecture/index.html`. Serwis `architecture-docs` montuje cały katalog, więc nie trzeba nic przebudowywać.
- Każdy plik to samodzielny HTML, bez bibliotek i bez sieci. Cała treść jest w jednym obiekcie `const DATA = {...}` na początku skryptu, a kod rysujący pod nim nie zawiera treści. Zmieniaj tylko `DATA`. Obiekt musi pozostać poprawnym JSON-em, a w tekstach używaj „ ” zamiast `"`.
- Struktura `DATA`:
  - `nodes`: kafelki komponentów.
  - `groups`: ramki grup.
  - `edges`: połączenia `"a>b"`. Kierunek wskazuje inicjatora wywołania, a para z oboma kierunkami rysuje się z grotami po obu stronach.
  - `flows`: funkcjonalności end-to-end, czyli od akcji użytkownika do zapisanego wyniku, razem z pracą w tle i obsługą błędów.
  - `risks`, `unknowns`, `fixed`: zakładka „Nieznane i ryzyka”. `fixed` to problemy naprawione w otwartych PR; po merge'u usuń je stąd i z `risks`.
- Każdy krok w `flows[].steps` ma pola `phase`, `title`, `text`, `nodes`, `edges`, `conf` i `src`.
  - `edges` w kroku pokazują kierunek przepływu danych, np. odczyt z bazy to `postgres>api`. Para węzłów musi istnieć w `DATA.edges`.
  - `text` pisz prostym językiem, bez nazw klas i funkcji. Adresy URL mogą zostać.
  - Szczegóły techniczne idą do `src` jako `plik:linia`. Ścieżki są skrócone, a konwencję skrótów każdego pliku opisuje jego `meta.intro`.
- Pewność oznaczaj w `conf`: `kod` (wynika wprost z kodu), `wniosek` (interpretacja) albo `domysl` (brak dowodu).
- Po edycji sprawdź w konsoli przeglądarki `__verify()`. Ma zwrócić `ok: true`, co oznacza:
  - żadna linia nie przecina kafelka;
  - każdy krok ma źródło;
  - krawędzie kroków istnieją na diagramie.

## Konwencje
- Frontend ma spójny ciemny motyw i użytkowy, profesjonalny charakter.
- Style frontendu pisz w Tailwind CSS. `src/index.css` zostaw jako globalne wejście Tailwinda i bazowe style dokumentu.
- Wspólne klasy UI trzymaj w `src/data-collection-frontend/src/ui/classes.ts`, jeśli powtarzają się w kilku komponentach.
- Proste błędy UI pokazuj przez `toast.error` z `sonner`; nie dodawaj lokalnego stanu błędu ani paneli błędów, jeśli wystarczy growl.
- Nawigację frontendu opieraj o React Router; definicje ścieżek trzymaj w `src/data-collection-frontend/src/routes.ts`.
- Typy i funkcje API frontendu trzymaj w `src/data-collection-frontend/src/actions.ts`, dopóki projekt nie potrzebuje osobnej warstwy klienta API.
- W backendzie dodawaj endpointy w `app/api/v1/<obszar>/router.py`, CRUD w `app/crud`, logikę integracyjną w `app/services`.
- Modele SQLAlchemy, schematy Pydantic i migracje Alembic aktualizuj razem.
- Długie operacje przetwarzania wideo przenoś do Celery zamiast blokować request HTTP.
