# Plan: rozdział o platformie do anotacji (DC)

Aktualizacja `chapters/03_annotation_platform_pl.tex` (w PDF rozdział 4) do obecnego stanu kodu DC.
Gałąź `docs/thesis-dc`, PR [#83](https://github.com/stachurski2k/SLEP/pull/83).
Gotowe punkty są skreślone.

## Ustalenia
- Typy gestów pomijamy (zostaną usunięte z aplikacji); po ich usunięciu baza ma 12 tabel.
- Ograniczenia obu platform trafiają do Wniosków (rozdział 8), nie do rozdziału DC.
- Diagramy rysujemy w LaTeX-u (TikZ, `dirtree`), bez zewnętrznych narzędzi do diagramów.
- Zrzuty ekranu zrobił Claude na laptopie (`figures/annotation-platform/dc-*.png`, lista ujęć: `screenshots-brief.md`).
- Po każdym etapie: kompilacja, PDF do przejrzenia, commit dopiero po akceptacji.

## Etap 0: przygotowanie
- ~~Klikalny spis treści, odnośniki i zakładki PDF (hyperref)~~

## Etap 1: przetwarzanie w tle (sekcja „Asynchroniczne przetwarzanie wideo i format danych”)
- ~~Wstęp: cztery zadania Celery i ich zlecenia w bazie~~
- ~~Kolejkowanie zadań i obsługa błędów (ponowienia, błędy trwałe i chwilowe, `acks_late`)~~
- ~~Import i normalizacja nagrań (H.264, 720 px, zachowane czasy klatek)~~
- ~~Ekstrakcja punktów i format `.npy` (Hand + Pose, 225 kolumn, NaN, plik czasów klatek, nowa tabela wektora)~~
- ~~Ponowne wyznaczanie punktów charakterystycznych~~
- ~~Import zbioru z archiwum ZIP~~
- ~~Eksport: formaty `raw` i `training` (tabela formatów)~~
- Rysunek metodyki anotacji: sprawdzić, czy pokazuje zera zamiast braków (NaN); ewentualnie przerysować w TikZ
- (opcjonalnie) Rysunek potoku: upload → normalizacja → MediaPipe → `.npy` → klipy → eksport

## Etap 2: baza danych
- ~~Wstęp: 12 tabel w trzech grupach~~
- ~~Tabela tabel i tabela relacji~~
- ~~„Wybrane rozwiązania w schemacie bazy”~~
- ~~Diagram ERD w TikZ (`figures/annotation-platform/database-erd.tex`, styl `figures/erd-style.tex`)~~

## Etap 3: logowanie i API
- ~~Nowa sekcja „Uwierzytelnianie i role użytkowników”~~
- ~~Osobna sekcja „Zestawienie API” z aktualną tabelą endpointów~~

## Etap 4: początek rozdziału
- ~~Cele projektowe: nowe funkcje (konta, normalizacja, import ZIP, przeliczanie punktów, eksport treningowy); bez „Holistic”~~
- ~~Poprawić dwa przepełnione wiersze (okazały się w tabelach diagramu ERD)~~
- ~~Architektura systemu: nginx przekazuje `/slep-bucket/` do MinIO, migracje przy starcie API~~
- ~~Tabela stosu technologicznego: MediaPipe Tasks (Hand, Pose), PyAV, ffmpeg, JWT, bcrypt, testy na Postgresie~~
- ~~Rysunek architektury systemu przerysowany w TikZ (`figures/annotation-platform/system-architecture.tex`)~~
- ~~Architektura warstwowa backendu: nowe serwisy, cztery zadania Celery~~
- ~~Drzewo katalogów backendu w `dirtree` zamiast PNG~~

## Etap 5: interfejs użytkownika
- Przejrzeć raport Claude'a od zrzutów i same pliki `dc-*.png`
- Rozmyć adresy e-mail na zrzutach (strona Users, kolumna autora)
- Podsekcje według ścieżek użytkownika:
  - struktura aplikacji i nawigacja (panel boczny, przełącznik aplikacji, logowanie jako bramka); drzewo katalogów frontendu w `dirtree`
  - logowanie i rejestracja
  - zbiory danych: lista, statystyki, import ZIP i tabela importów
  - nagrania zbioru: import pliku, nagrywanie z kamery i przegląd nagrania, nagrania bez zbioru
  - edytor wideo: oś czasu, klipy, nakładka punktów, krok o klatkę
  - słownik klas gestów i eksporty
  - zarządzanie użytkownikami (administrator)
- Zrzuty w parach (`subfigure`) i znaczniki ①②③ w TikZ na kluczowych widokach
- Usunąć stare zrzuty (`dataset-manager-page.png`, `dataset-videos-page.png`, `gesture-*-page.png`, `video-editor-*.png`, `frontend-structure.png`)

## Etap 6: zakończenie
- Przenieść ograniczenia DC do Wniosków (rozdział 8) i usunąć sekcję z rozdziału DC
- Usunąć nieużywane rysunki (`swagger-ui.png` używa tylko stara wersja angielska `03_annotation_platform.tex`)
- Pełna kompilacja bez nowych ostrzeżeń, przejrzenie całego rozdziału
- Zdecydować, co z `screenshots-brief.md` i tym plikiem (zostawić w repo czy usunąć)

## Poza rozdziałem DC (zauważone przy okazji, nie ruszamy bez decyzji)
- Rozdział 4: zduplikowane etykiety `fig:class_no_aug`, `fig:training-ema-comparison`; literówka „Porówniane”
- Rozdział 4: opis i rysunek MediaPipe Holistic (z twarzą), a ekstrakcja używa teraz modeli Hand i Pose
- Rozdział 7: przepełniona strona (Overfull vbox)
- ERD platformy edukacyjnej i inne rysunki z zewnętrznych narzędzi: przerysować później
