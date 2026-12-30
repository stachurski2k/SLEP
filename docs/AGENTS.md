# Dokumentacja (`docs/`)

Obowiązują też zasady z głównego `AGENTS.md`. `docs/site` to dokumentacja projektu serwowana przez usługę `docs` (http://localhost:8088, katalog zamontowany na żywo, bez przebudowy). `docs/engineering-project-latex` to praca inżynierska i nie jest częścią strony; jej zasady są w `docs/engineering-project-latex/AGENTS.md`.

## Która strona opisuje który kod
Każda nowa funkcja, endpoint, zadanie w tle, zależność, konfiguracja, komenda, zmiana schematu bazy albo zmiana zachowania aktualizuje odpowiednią stronę w tym samym commicie:
- `docker-compose*.yml`, `.env`, Dockerfile, `scripts/` → `install.html`;
- modele SQLAlchemy, migracje Alembic, wolumen Postgresa → `database.html`;
- `src/data-collection-*` → `data-collection.html`; zmiany widoczne dla anotatora także `dc-user-guide.html`;
- `src/language-learning-*` → `language-learning.html`;
- `src/model-service` → `model-service.html`;
- wspólny wygląd (`theme.css`, `classes.ts`, topbar, panel boczny, przełącznik aplikacji) → `style-guide.html`;
- uruchamianie lub struktura repozytorium → `overview.html` i `README.md`;
- nowe aplikacje, adresy i pierwsze kroki użytkownika → `index.html` (Intro, strona startowa).

Opisuj aktualny stan: sposób użycia, konfigurację, przykłady, ograniczenia i kroki migracji. Nieaktualne instrukcje usuwaj; nie dopisuj samej wzmianki „zmieniono X”. Sekcja z `class="todo"` oznacza treść do uzupełnienia.

## Budowa stron (`docs/site/*.html`)
- Strona to samodzielny HTML bez bibliotek i bez sieci. Wyjątkiem są filmy demonstracyjne na górze `data-collection.html` i `language-learning.html`, ładowane z wydania GitHub `demo-video` (film data-collection: `tools/demo-video-dc/README.md`). Zawiera tylko treść w elemencie `id="content"`; topbar, przełącznik aplikacji i panel boczny dokłada `assets/shell.js`. Style: `assets/shell.css` (szkielet i tokeny) i `assets/style.css` (treść).
- Panel boczny powstaje z `assets/pages.js`. Nową stronę dopisz tam i nadaj jej `<body data-page="ścieżka-bez-.html" data-root="">` (`data-root="../"` w podkatalogu).
- Sekcje to `<section id="...">` z `<h2>` i kotwicą `#` wewnątrz `<div class="panel">`.
- Linki do aplikacji w treści: `<a data-app="data-collection">`; adres uzupełnia `shell.js` z `assets/apps.js`.
- Po zmianie uruchom `python3 scripts/check-docs.py` (lista stron, jeden `h1`, unikalne id, linki i kotwice).

## Diagramy architektury (`docs/site/architecture/*.html`)
- Nowy diagram dopisz jako kartę w `architecture/index.html` i do `assets/pages.js`.
- Diagram ładuje wspólny szkielet (`../assets/shell.css`, `../assets/shell.js`), a jego treść jest w `<div id="content">` obok panelu bocznego. Kolory biorą się z tokenów motywu.
- Cała treść jest w jednym obiekcie `const DATA = {...}` na początku skryptu; kod rysujący pod nim nie zawiera treści. Zmieniaj tylko `DATA`. Obiekt musi pozostać poprawnym JSON-em, a w tekstach używaj „ ” zamiast `"`.
- Struktura `DATA`:
  - `nodes`: kafelki komponentów; `groups`: ramki grup.
  - `edges`: połączenia `"a>b"`. Kierunek wskazuje inicjatora wywołania, a para z oboma kierunkami rysuje się z grotami po obu stronach.
  - `flows`: funkcjonalności end-to-end, od akcji użytkownika do zapisanego wyniku, razem z pracą w tle i obsługą błędów.
  - `risks`, `unknowns`, `fixed`: zakładka „Nieznane i ryzyka”. `fixed` to problemy naprawione w otwartych PR; po merge'u usuń je stąd i z `risks`.
- Każdy krok w `flows[].steps` ma pola `phase`, `title`, `text`, `nodes`, `edges`, `conf` i `src`:
  - `edges` pokazują kierunek przepływu danych, np. odczyt z bazy to `postgres>api`; para musi istnieć w `DATA.edges`;
  - `text` pisz prostym językiem, bez nazw klas i funkcji (adresy URL mogą zostać);
  - szczegóły techniczne idą do `src` jako `plik:linia`; konwencję skrótów ścieżek opisuje `meta.intro` pliku.
- Pewność oznaczaj w `conf`: `kod` (wynika wprost z kodu), `wniosek` (interpretacja) albo `domysl` (brak dowodu).
- Po edycji sprawdź `__verify()` (w konsoli przeglądarki albo w Node z jsdom). Ma zwrócić `ok: true`: żadna linia nie przecina kafelka, każdy krok ma źródło, krawędzie kroków istnieją na diagramie.
