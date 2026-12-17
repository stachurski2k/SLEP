# Film demonstracyjny data-collection

Film pokazujący wszystkie funkcje platformy data-collection, z przybliżeniami, napisami, lektorem i muzyką, nagrywany w pełni automatycznie, bez człowieka przed kamerą. Film jest wewnętrzny (dla promotora i recenzenta), ale pokazuje twarze osób z nagrań. Dlatego nagrania, muzyka i wynik nie trafiają do publicznego repozytorium (`assets/` i `out/` są w `.gitignore`). Osoby z nagrań zgodziły się na ich użycie.

## Uruchomienie
Na hoście wystarczy Docker; wszystkie narzędzia są w obrazie `studio`.

```bash
./studio.sh npm install   # raz, przed pierwszym uruchomieniem
./demo.sh                 # wszystko: lektor, świeże środowisko, nagranie, montaż, wyłączenie środowiska
./demo.sh narrate         # sam lektor
./demo.sh record          # świeże środowisko demo, dane wejściowe i nagranie ekranu
./demo.sh render          # sam montaż
./demo.sh down            # wyłącza środowisko demo
./demo.sh publish         # publikuje film w wydaniu GitHub (tylko za zgodą osób z nagrań)
```

Na tej maszynie Docker wymaga `sg docker -c "./demo.sh ..."`. Czasy: lektor ok. 1 min, nagranie ok. 9 min, montaż ok. 5 min. Wynik to `out/demo-dc.mp4` (ok. 12 MB; kompresję ustawiają `--crf` i `--x264-preset` w kroku `render` w `demo.sh`).

Podgląd środowiska demo w czasie nagrania: https://localhost:4444 (admin@admin.pl / admin).

## Jak to działa
Cztery kroki; każdy czyta wyniki poprzedniego z `out/`.

1. **Lektor** (`narrate.py`): każde zdanie z `scenario.yaml` zamienia na `out/narration/<scena>-<n>.mp3` przez edge-tts, czyli głosy Microsoft Edge (potrzebny internet). Długości zdań trafiają do `out/narration/index.json`.
2. **Dane wejściowe** (`prepare.py`): z `assets/videos/` robi archiwum `out/demo/zwroty.zip` (jeden folder na klasę gestu) i plik wirtualnej kamery `out/demo/camera.mjpeg`.
3. **Nagranie ekranu** (`record.mjs`):
   - Przed nagraniem `demo.sh record` stawia od zera środowisko demo z `docker-compose.yml` (projekt `slep-demo-dc`). Ma ono czystą bazę i MinIO w tmpfs i jest budowane z bieżącego kodu w `src/`. Środowiska deweloperskiego `slep` nie dotyka.
   - Chromium działa w wirtualnym ekranie Xvfb: ekran 2560×1440, strona 1920×1080 w skali 4/3, dzięki czemu przybliżenia zostają ostre. Playwright klika w nim aplikację.
   - ffmpeg nagrywa każdą scenę do `out/raw/<scena>.mp4`.
   - Chromium dostaje plik `camera.mjpeg` jako kamerę, więc scena nagrywania „nagrywa” gest z pliku.
   - Kursor i kliknięcia rysuje wstrzyknięty skrypt. Kursora systemowego ffmpeg nie nagrywa (`-draw_mouse 0`), bo Playwright go nie przesuwa. Przejazd kursora trwa stały czas, więc nie zwalnia, gdy komputer liczy coś w tle.
   - Początek nagrania sceny to chwila pierwszej klatki (kodowanie bez bufora, `-tune zerolatency`); zapisane w `timeline.json` kliknięcia (`click`) pozwalają sprawdzić zgranie z obrazem.
   - W `out/raw/timeline.json` zapisują się długości scen, przybliżenia (prostokąt elementu w pikselach strony), chwile zdań lektora i przyspieszone fragmenty.
4. **Montaż** (`build-props.mjs`, `remotion/`): `build-props.mjs` łączy scenariusz, lektora i oś nagrania w `out/props.json`. Remotion (filmy w React) renderuje z tego `out/demo-dc.mp4`:
   - plansze tytułowe z przenikaniem; między scenami ekranu jest zwykłe cięcie;
   - sceny z płynnymi przybliżeniami;
   - plakietkę „przyspieszone ×8” przy czekaniu na zadania w tle;
   - etykietę kroku w lewym górnym rogu i napisy;
   - lektora oraz muzykę ściszaną pod głosem.

### Synchronizacja lektora z obrazem
W funkcji sceny w `record.mjs` każde `await say()` zaczyna w tym miejscu kolejne zdanie sceny. Działa to tak:
- `say()` czeka, aż skończy się poprzednie zdanie, więc zdania nie nachodzą na siebie.
- Po rozpoczęciu zdania `say()` czeka jeszcze `SAY_LEAD` s (ok. 3–4 słowa), żeby widz najpierw usłyszał, co się stanie. `say({ lead: 0 })` pomija tę przerwę, gdy zdanie opisuje coś, co już widać.
- `fast(...)` przed przyspieszeniem czeka na koniec bieżącego zdania, bo lektor nie gra na przyspieszonym fragmencie.
- Na końcu sceny skrypt dogrywa zdania, dla których zabrakło `say()`, i czeka na koniec lektora.

Scena trwa więc tyle, ile akcje albo lektor, zależnie od tego, co dłuższe.

### Nagrywanie gestu i klipy
Wirtualna kamera to nagranie 187 („dzień dobry”) poprzedzone 16 s zamrożonej pierwszej klatki. Skrypt:
- zapisuje chwilę włączenia kamery na stronie nagrywania;
- klika „Record” tak, żeby po 3 s odliczania nagranie ruszyło 1 s przed gestem.

Granice gestów pochodzą z wcześniejszej anotacji tego nagrania w DC: „dzień” to klatki 55–81, „dobry” 100–118. Na ich podstawie skrypt:
- przy nagrywaniu przeciąga uchwyty przycięcia na „dzień”;
- w edytorze idzie klatka po klatce (`d`) do „dobry” i zaznacza je klawiszami `q` / `e`.

Dokładność to kilka klatek: w filmie tego nie widać, ale do danych treningowych te klipy się nie nadają.

## Co gdzie się konfiguruje

| Co | Gdzie | Potem uruchom |
|---|---|---|
| Tekst lektora, tytuły scen, kolejność scen, plansze | `scenario.yaml` (`scenes`, `narration`, `title`, `subtitle`, `kind: title`) | `narrate`, `record`, `render` |
| Głos i tempo lektora | `scenario.yaml` (`voice`, np. `pl-PL-ZofiaNeural` albo `pl-PL-MarekNeural`; `rate`, np. `"+10%"`) | `narrate`, `record`, `render` |
| Akcje w aplikacji, przybliżenia, tempo, chwile zdań | funkcja sceny w `record.mjs` (obiekt `scenes`) | `record`, `render` |
| Nazwa zbioru, konto anotatora, czas nagrania gestu | `record.mjs`: `DATASET`, `ANNOTATOR`, `RECORD_SECONDS` | `record`, `render` |
| Nagranie na kamerze i granice jego gestów | `prepare.py`: `CAMERA_SOURCE`, `CAMERA_HOLD_START`; `record.mjs`: `CAMERA_HOLD` (ta sama wartość), `DZIEN`, `DOBRY` (klatki / fps) | `record`, `render` |
| Nagrania w archiwum ZIP i ich nazwy | `prepare.py`: `ARCHIVE` (folder = klasa gestu), `NAMES` | `record`, `render` |
| Kolory, czcionka, wygląd plansz, napisów i etykiety kroku | `remotion/Demo.jsx` (stałe na górze i komponenty) | `render` |
| Siła i szybkość przybliżeń, długość przenikania | `remotion/Demo.jsx`: `MAX_ZOOM`, `ZOOM_FRAMES`, `FADE_FRAMES` | `render` |
| Najkrótszy czas jednego przybliżenia | `record.mjs`: `ZOOM_MIN` | `record`, `render` |
| Głośność muzyki (normalnie / pod lektorem) | `remotion/Demo.jsx`: `MUSIC`, `MUSIC_UNDER_VOICE` | `render` |
| Przerwy na planszach tytułowych | `build-props.mjs`: `NARRATION_DELAY`, `GAP`, `TITLE_TAIL` | `render` |
| Muzyka | plik `assets/music.mp3` | `render` |
| Rozdzielczość ekranu i skala strony | `record.mjs`: `W`, `H`, `SCALE` (Remotion zakłada 1920×1080) | `record`, `render` |
| Wersje narzędzi | `studio/Dockerfile` (Playwright, edge-tts), `package.json` (Remotion, Playwright) | `docker compose --profile studio build studio`, `./studio.sh npm install` |

W funkcjach scen są do dyspozycji:
- `click`, `type`, `select` i `moveTo`: ruch kursora jak u człowieka;
- `zoom(lokator, { pad, hold })` przybliża element, gdy jego prostokąt przestanie się zmieniać, i nie wcześniej niż `ZOOM_MIN` s po poprzednim przybliżeniu; `zoom(null)` wraca do całego ekranu;
- `fast(() => czekanie, rate)` przyspiesza czekanie;
- `say()` uruchamia kolejne zdanie lektora;
- `nav('Dataset Manager')` to link w panelu bocznym.

Lokatory opierają się na angielskich napisach interfejsu, więc zmiana tekstu w aplikacji może wymagać poprawki tutaj.

## Pliki

| Plik | Rola |
|---|---|
| `demo.sh` | kroki całego procesu |
| `studio.sh` | polecenie w kontenerze studio jako bieżący użytkownik |
| `docker-compose.yml` | środowisko demo i usługa `studio` (profil `studio`) |
| `studio/Dockerfile` | obraz z Playwright, ffmpeg, Xvfb i edge-tts |
| `scenario.yaml` | scenariusz |
| `narrate.py`, `prepare.py`, `record.mjs`, `build-props.mjs` | kroki 1–4 |
| `remotion/` | kompozycja filmu (`Demo.jsx`) |
| `assets/` | nagrania źródłowe i muzyka (poza repozytorium) |
| `out/` | wszystko, co powstaje (poza repozytorium) |

Wejście, którego nie ma w repozytorium:
- `assets/videos/<id>.mp4`: nagrania z DC, pobrane z MinIO po ścieżce `filepath` z tabeli `videos`. Na kamerę idzie nagranie 187, do archiwum 189, 191, 175, 160 i 138.
- `assets/music.mp3`: obecnie Pixabay, „Presentation Technology” (Paul Yudin), licencja Pixabay bez obowiązku podawania autora.

## Publikacja w dokumentacji
Film pokazuje twarze osób z nagrań, więc publikuje się go osobnym krokiem, dopiero gdy zgodziły się na publiczną publikację. `./demo.sh publish`:
- pyta o tę zgodę i bez odpowiedzi „t” niczego nie robi;
- przepakowuje `out/demo-dc.mp4` z `faststart` (odtwarzanie rusza przed pobraniem całości) i wycina podgląd z planszy tytułowej;
- wysyła oba pliki (`demo-dc.mp4`, `demo-dc.jpg`) do wydania GitHub `demo-video` przez `gh`. Wydanie tworzy się przy pierwszej publikacji, a każda kolejna nadpisuje jego pliki.

Film nie trafia do gita, więc na GitHubie leży tylko aktualna wersja, a historia repozytorium nie rośnie. Sekcja „Film demonstracyjny” na górze `docs/site/data-collection.html` odtwarza go z adresu wydania. Dopóki wydania nie ma, sekcja się chowa. Żeby wycofać film, usuń wydanie: `gh release delete demo-video --cleanup-tag`.

Rozmiar filmu ustawia `--crf` w kroku `render` w `demo.sh` (30 to ok. 12 MB przy 1080p; mniejsza liczba to lepsza jakość i większy plik).

## Gdy coś się nie uda
- **Scena się wysypała:** `out/raw/error.png` pokazuje ekran w chwili błędu, a log podaje lokator, który nie zadziałał.
- **Ostrzeżenie `record: ustawienia trwały za długo`:** gest przesunie się w nagraniu. Skróć akcje przed kliknięciem „Record” albo wydłuż `CAMERA_HOLD` i `CAMERA_HOLD_START` (obie wartości razem).
- **Ostrzeżenie `say(): brak zdania`:** w scenie jest więcej wywołań `say()` niż zdań w `scenario.yaml`.
- **Podgląd pojedynczych klatek nagrania:** `./studio.sh ffmpeg -i out/raw/<scena>.mp4 -vf fps=1/4,scale=640:-1,tile=3x2 -frames:v 1 out/podglad.jpg`
