# SLEP

System do rozpoznawania **polskiego języka migowego (PJM)** z obrazu kamery i do nauki migania. Obejmuje cały cykl: od nagrania i opisania znaków, przez trening modelu, po lekcję, w której model ocenia miganie ucznia.

Projekt powstał jako praca inżynierska *„Tłumaczenie języka migowego z wykorzystaniem technik wizji komputerowej i uczenia głębokiego”* (Politechnika Śląska). Tekst pracy jest w [`docs/engineering-project-latex`](docs/engineering-project-latex).

## Idea

**Problem.** Dla PJM nie ma zbioru nagrań przygotowanego do uczenia modeli rozpoznawania. Dlatego zbiór trzeba zebrać samemu, a model musi działać przy małej liczbie przykładów i dać się rozszerzać o nowe znaki.

**Podejście.**
- **Punkty zamiast obrazu.** MediaPipe wyznacza w każdej klatce punkty charakterystyczne dłoni i sylwetki, łącznie 144 cechy na klatkę. Model uczy się ruchu, a nie wyglądu osoby, tła czy oświetlenia.
- **Słownik zamiast klasyfikatora.** Enkoder (Transformer) uczony metrycznie zamienia nagranie znaku na wektor osadzenia. Rozpoznanie to wyszukanie najbliższego nagrania wzorcowego w indeksie FAISS. Nową glosę dodaje się, dopisując jej nagrania do słownika, bez ponownego treningu.
- **Strumień kamery.** Okno przesuwne ocenia ostatnie 1,2 s ruchu, ale tylko w *fazie migania*: od uniesienia rąk do ich zatrzymania. Wynikiem jest zapis glosowy, np. `DZIEŃ DOBRY`.

**Produkt.** Cztery części, które działają razem:

| Część | Do czego służy | Katalog | Adres |
|---|---|---|---|
| data-collection | nagrywanie i import wideo, wyznaczanie punktów, anotacja klipów na osi czasu, eksport zbiorów | `src/data-collection-*` | https://localhost:3444 |
| isolated-sign-trainer | trening i ocena enkoderów, pakiet modelu dla usługi (CLI) | `research/isolated-sign-trainer` | — |
| model-service | rozpoznawanie: przesłane nagranie albo strumień klatek przez WebSocket; jeden model na język (PJM, ASL) | `src/model-service` | http://localhost:5001 |
| language-learning | lekcje i ćwiczenia z kamerą, postępy, statystyki, panel administratora | `src/language-learning-*` | https://localhost:3443 |

## Cykl danych

```mermaid
flowchart LR
    A[Nagranie znaku<br/>kamera albo plik] --> B[data-collection<br/>punkty MediaPipe,<br/>anotacja klipów]
    B -->|eksport sequences| C[isolated-sign-trainer<br/>fetch → train → publish]
    C -->|pakiet modelu| D[wydanie GitHub models<br/>albo panel admina]
    D --> E[model-service<br/>enkoder + FAISS]
    E -->|glosy| F[language-learning<br/>lekcja z kamerą]
```

1. Anotator nagrywa znaki w data-collection, a usługa wyznacza punkty w każdej klatce. Anotator zaznacza na osi czasu klipy, czyli fragmenty z jedną glosą.
2. `isolated-sign-trainer fetch` zleca eksport `sequences` (całe nagrania z klipami) i pobiera go. `train` uczy enkoder, a `publish` buduje pakiet: enkoder, słownik wzorców i manifest.
3. Pakiet trafia do model-service. Można go wgrać w panelu administratora language-learning albo przez `upload`, a `release` umieszcza go w wydaniu GitHub `models`, z którego korzystają nowe instalacje.
4. Uczeń w lekcji miga do kamery. Strona wysyła klatki do model-service, a backend sprawdza, czy rozpoznana glosa jest odpowiedzią na ćwiczenie.

## Uruchomienie

Wymagany jest Docker z Docker Compose oraz `make` (Linux). Na Windowsie zamiast `make` używa się skryptu `start.ps1`. Karta NVIDIA jest opcjonalna: bez niej wszystko działa na procesorze.

```bash
make up          # cała aplikacja (model-service na CPU)
make up-gpu      # to samo, model-service na karcie NVIDIA
make down        # zatrzymanie
```

Na Windowsie: `.\start.ps1`, `.\start.ps1 -Gpu`, `.\start.ps1 -Down`.

Po starcie:

| Aplikacja | Adres | Pierwsze logowanie |
|---|---|---|
| data-collection | https://localhost:3444 | `admin@admin.pl` / `admin` |
| language-learning | https://localhost:3443 | `admin@admin.pl` / `admin` |
| dokumentacja | http://localhost:8088 | — |
| model-service | http://localhost:5001/docs | — |

Uwagi do pierwszego uruchomienia:
- Obie aplikacje mają certyfikat self-signed, bo przeglądarka udostępnia kamerę tylko przez HTTPS. Przy pierwszej wizycie trzeba zaakceptować ostrzeżenie przeglądarki.
- Domyślne konta administratora są przeznaczone do pracy lokalnej. Przed udostępnieniem aplikacji innym osobom zmień hasła i ustaw własne sekrety JWT (`docs/site/install.html`).
- Przy pierwszym starcie model-service pobiera modele MediaPipe i modele języków z wydania GitHub `models`, więc potrzebny jest internet.
- Podmiana modeli z panelu administratora wymaga wspólnego tokenu w lokalnym pliku `.env` (ignorowanym przez git):
  ```bash
  echo "MODEL_SERVICE_ADMIN_TOKEN=$(openssl rand -hex 32)" >> .env
  ```
  Bez tokenu modele działają, ale nie da się ich podmienić.
- Nie uruchamiaj gołego `docker compose up --build`: startuje jednocześnie `s3` i `s3-dev`, które zajmują ten sam port 9000. `make up` uruchamia właściwy zestaw usług.

Wszystkie porty, zmienne środowiskowe, wariant z GPU, jednorazowe migracje i rozwiązywanie problemów opisuje [`docs/site/install.html`](docs/site/install.html), dostępny też pod http://localhost:8088/install.html.

## Pierwszy dzień w zespole

**Co przeczytać, w tej kolejności:**
1. Ten plik.
2. Dokumentację projektu (`make up`, potem http://localhost:8088): [przegląd](docs/site/overview.html), strony aplikacji i [diagramy architektury](docs/site/architecture/index.html) z przepływami od akcji użytkownika do zapisanego wyniku.
3. [`AGENTS.md`](AGENTS.md): zasady pracy w repozytorium. Pliki `AGENTS.md` bliżej kodu opisują zasady danej części.
4. README części, nad którą pracujesz, np. [`research/isolated-sign-trainer/README.md`](research/isolated-sign-trainer/README.md).

**Jak pracujemy:**
- Każda zmiana idzie na osobnej gałęzi i przez pull request do `main`.
- Zmiana kodu aktualizuje odpowiednią stronę w `docs/site/` w tym samym commicie. Która strona opisuje który kod, mówi [`docs/AGENTS.md`](docs/AGENTS.md).
- Wygląd aplikacji opiera się na wspólnym [przewodniku stylu](docs/site/style-guide.html).
- Repozytorium jest publiczne: nie commitujemy nagrań osób, danych osobowych ani sekretów. Nagrania żyją w data-collection (MinIO), a `.env` i `tmp/` są ignorowane przez git.

**Testy** (z katalogu danej części):

| Część | Polecenie |
|---|---|
| backend data-collection | `uv run pytest` (testy bazy wymagają `TEST_DATABASE_URL`, patrz `src/data-collection-backend/AGENTS.md`) |
| backend language-learning | `uv run pytest` |
| model-service | `uv run pytest` |
| isolated-sign-trainer | `uv run pytest` |
| frontendy | `npm run lint` i `npm run build` |
| language-learning z model-service | `make test-integration` (w katalogu głównym; nagrania testowe pobiera najpierw `python3 tests/integration/fetch_videos.py`) |
| dokumentacja | `python3 scripts/check-docs.py` |

## Typowe zadania

**Dodać nową glosę PJM.**
1. W data-collection dodaj klasę gestu, nagraj albo zaimportuj nagrania i zaznacz klipy (instrukcja: [`docs/site/dc-user-guide.html`](docs/site/dc-user-guide.html)).
2. W `research/isolated-sign-trainer`: `uv run isolated-sign-trainer fetch --dataset <zbiór>`.
3. Zbuduj pakiet. Wystarczy dopisać glosę do słownika istniejącym enkoderem (`publish --encoder <przebieg> --index-data <zip> --language pjm`), a ponowny trening (`train`) jest potrzebny dopiero wtedy, gdy słownik przestaje wystarczać.
4. Wgraj `pjm.zip` w panelu administratora language-learning (zakładka *Recognition models*).

**Dodać lekcję.** W language-learning, w panelu administratora: dział z językiem migowym (PJM albo ASL), lekcja, ćwiczenia z oczekiwaną glosą, publikacja lekcji.

**Sprawdzić model na żywo.** W panelu *Playground* w language-learning albo przez `isolated-sign-trainer live`, czyli test z kamerą z wiersza poleceń.

**Skompilować pracę.** Instrukcja jest w [`docs/engineering-project-latex/AGENTS.md`](docs/engineering-project-latex/AGENTS.md). TeX działa w kontenerze, więc lokalna instalacja nie jest potrzebna.

## Struktura repozytorium

| Ścieżka | Zawartość |
|---|---|
| `src/data-collection-backend`, `src/data-collection-frontend` | platforma do zbierania i anotacji nagrań |
| `src/language-learning-backend`, `src/language-learning-frontend` | platforma do nauki |
| `src/model-service` | usługa rozpoznawania |
| `research/isolated-sign-trainer` | trening, ocena i publikacja modeli |
| `research/` (pozostałe) | wcześniejsze eksperymenty i pierwotny prototyp |
| `tests/integration` | testy integracyjne language-learning ↔ model-service |
| `tools/demo-video-dc` | automatycznie nagrywany film demonstracyjny data-collection |
| `docs/site` | dokumentacja projektu (statyczny HTML) |
| `docs/engineering-project-latex` | praca inżynierska |
| `scripts/` | sprawdzanie dokumentacji, kopie zapasowe, migracje środowiska |
| `docker-compose.yml`, `docker-compose.gpu.yml`, `Makefile`, `start.ps1` | uruchamianie całości |

## Licencja

Kod jest udostępniony na licencji MIT ([`LICENSE`](LICENSE)). Licencja nie obejmuje nagrań osób migających zebranych w data-collection, które nie są częścią repozytorium.
