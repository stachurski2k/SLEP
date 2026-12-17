# Film demonstracyjny data-collection (`tools/demo-video-dc`)

Narzędzie nagrywa i montuje film demo DC bez udziału człowieka. Jak działa i co gdzie się konfiguruje: `README.md` (przeczytaj przed zmianą). Obowiązują też zasady z głównego `AGENTS.md`.

## Uruchamianie
- Wszystko przez `./demo.sh <krok>` (`narrate`, `record`, `render`, `down`, bez argumentu całość). Na tej maszynie Docker wymaga `sg docker -c "..."`.
- `record` trwa ok. 9 min, `render` ok. 5 min, więc uruchamiaj je w tle.
- Po zmianie uruchamiaj tylko potrzebne kroki:
  - `scenario.yaml` → `narrate`, `record`, `render`;
  - `record.mjs` i `prepare.py` → `record`, `render`;
  - `remotion/`, `build-props.mjs` i muzyka → sam `render`.
- `record` zawsze stawia świeże środowisko demo, bo skrypt rejestruje konto i importuje zbiór na pustej bazie. Nie uruchamiaj `record.mjs` drugi raz na tym samym środowisku.
- Po pracy wyłącz środowisko: `./demo.sh down`. Środowiska deweloperskiego `slep` nie ruszaj.

## Typowe prośby użytkownika

| Prośba | Co zmienić |
|---|---|
| zmiana tekstu lektora albo tytułu sceny | `scenario.yaml` |
| inny głos albo tempo | `voice` i `rate` w `scenario.yaml` |
| „za szybko / za wolno widać X” | `sleep`, `hold` w `zoom` albo miejsce `say()` w funkcji sceny w `record.mjs` |
| przybliżenie na inny element, mocniej, słabiej | `zoom(...)` w scenie; siła globalnie przez `MAX_ZOOM` w `remotion/Demo.jsx` |
| nowa scena | wpis w `scenario.yaml` (`id`, `title`, `narration`) i funkcja o tym `id` w obiekcie `scenes` w `record.mjs` |
| wygląd napisów, plansz, etykiety kroku, kolorów | `remotion/Demo.jsx` |
| głośność muzyki | `MUSIC`, `MUSIC_UNDER_VOICE` w `remotion/Demo.jsx` |
| inna muzyka | podmiana `assets/music.mp3`; licencję i ewentualne podanie autora wpisz w `README.md` |
| inne nagranie na kamerze albo w archiwum | `prepare.py` (`CAMERA_SOURCE`, `ARCHIVE`, `NAMES`) i granice gestów `DZIEN` / `DOBRY` w `record.mjs`. Granice odczytaj z tabeli `clips` dla tego nagrania; bazę tylko czytaj. |

## Zasady
- Liczba `say()` w funkcji sceny ma się zgadzać z liczbą zdań sceny w `scenario.yaml`. Stawiaj `say()` tuż przed akcją, którą zdanie opisuje; akcja ruszy po `SAY_LEAD` s. Gdy zdanie opisuje to, co już widać, użyj `say({ lead: 0 })`.
- Czekanie na zadanie w tle (import, przetwarzanie, eksport) zawsze w `fast(...)`, żeby film go nie przeciągał.
- Lokatory w `record.mjs` piszesz po angielskich napisach UI (`getByRole` z nazwą, `getByLabel`). Przed nowym lokatorem sprawdź tekst w `src/data-collection-frontend/src`.
- `CAMERA_HOLD` w `record.mjs` i `CAMERA_HOLD_START` w `prepare.py` mają tę samą wartość.
- Nagrania osób, muzyka i film zostają w `assets/` i `out/` (`.gitignore`); repozytorium jest publiczne. Nie dodawaj ich do gita i nie wysyłaj nigdzie poza rozmowę z użytkownikiem.
- Jedyna droga filmu na zewnątrz to `./demo.sh publish` (wydanie GitHub `demo-video`, opis w `README.md`). Uruchamia go tylko użytkownik albo agent na jego wyraźne polecenie w tej rozmowie; pytanie o zgodę osób z nagrań przechodzi użytkownik, nie agent.
- Po zmianie obejrzyj wynik, zanim napiszesz, że działa. Siatka klatek: `./studio.sh ffmpeg -v error -y -i out/demo-dc.mp4 -vf fps=1/8,scale=640:-1,tile=4x8 -frames:v 1 out/podglad.jpg`, potem `Read` na obrazie. Sprawdź, czy napis zgadza się z tym, co widać na ekranie, czy przybliżenie trafia w element i czy nie widać pasków przeglądarki ani dymków.
- Nowe wersje pakietów (`package.json`, `studio/Dockerfile`) przypinaj dokładnie, do wydań starszych niż dwa tygodnie.
