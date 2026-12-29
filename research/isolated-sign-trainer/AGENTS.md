# isolated-sign-trainer (`research/isolated-sign-trainer`)

Obowiązują też zasady z głównego `AGENTS.md`. Pakiet trenuje, ocenia i publikuje enkoder rozpoznawania izolowanych glos. Kod modelu pochodzi z `research/test_version`, a pakiet trafia do `src/model-service`. Opis poleceń i plików przebiegu jest w `README.md`.

## Komendy
- Środowisko: `uv sync` (z testami `uv sync --group dev`); Python 3.12, torch z CUDA 12.6.
- Wejście: `uv run python -m isolated_sign_trainer <polecenie>`. Dostępne polecenia: `fetch`, `extract`, `check`, `train`, `evaluate`, `report`, `compare`, `thesis-figures`, `publish`, `upload`, `release`, `live`, `continuous-eval`.
- Testy: `uv run python -m pytest -q tests`.

## Zgodność z test_version i model-service
- `preprocessing.py`, `augmentation.py`, `sampler.py`, `distances.py` i `models/*.py` są kopiami plików z `test_version` bajt w bajt; pilnuje tego `tests/test_parity.py`. Zmiana w nich jest zmianą modelu. Zrób ją świadomie i razem z `src/model-service/app/landmarks.py` i `model.py`, bo inaczej usługa liczy inne cechy niż trening, bez żadnego błędu.
- Pętla w `train.py` ma działać jak w `test_version/TrainModel/train.py`. Po zmianie w niej, w `data.py` albo w `embeddings.py` porównaj krótki trening z oryginałem: ten sam zbiór, ziarno i liczba epok mają dać identyczne `training_logs.npz`. Opis porównania jest w README („Zgodność…”).
- Domyślne wartości `TrainConfig` to stałe z oryginału. Nowe parametry dodawaj z wartością domyślną, która nie zmienia wyniku.
- Klucze `best_encoder.pt` (`model_state`, `config`, `label_map`) i `*_embeddings.npz` (`embeddings`, `labels`, `id_to_label`) czyta model-service; nie zmieniaj ich nazw. `publish` przyjmuje tylko Transformer, bo tylko taki enkoder buduje usługa. Zip pakietu ma dokładnie trzy pliki (`manifest.json`, `encoder/best_encoder.pt`, `embeddings/train_embeddings.npz`), a `manifest.json` pole `language`; tak sprawdza go `src/model-service/app/registry.py`. `release` publikuje w publicznym repozytorium: uruchamiaj tylko na polecenie użytkownika.
- Świadome różnice względem `test_version` wpisuj do README, z uzasadnieniem.

## Dane i wyniki
- Dane wejściowe (`data/`) i wyniki przebiegów (`runs/`) są lokalne i w `.gitignore`; logi i wykresy zapisuj tam, nie w katalogu pakietu. Repozytorium jest publiczne: nie dodawaj nagrań, punktów osób ani wyników z danymi osobowymi.
- Dane z data-collection pobiera `fetch`, który za każdym razem tworzy nowy eksport `sequences` (całe nagrania z `clips.json`; klipy do treningu wycina `sequences.py` tak samo jak dawny eksport `training`, nie zmieniaj tego bez porównania klipów). E-mail i hasło podaje użytkownik (`DC_EMAIL`/`DC_PASSWORD` albo pytanie w terminalu). Nie zapisuj ich w plikach, skryptach ani logach, i nie proś o nie w rozmowie; uruchom `fetch` w terminalu użytkownika.
- Każdy przebieg ma własny katalog; `train` nie nadpisuje wyników bez `--overwrite`.
- Wynik walidacji jest górnym oszacowaniem: ten sam zbiór służy do wyboru epoki i do raportu, a podział jest losowy w obrębie glosy (te same osoby i klipy z jednego nagrania mogą być po obu stronach). Tak go opisuj, także w pracy.

## Praca z GPU i usługami
- Długie treningi uruchamiaj w tle i z logiem w `runs/`. Przed treningiem sprawdź, czy GPU nie jest zajęte innym przebiegiem.
- `live` (FastAPI + `live_page.html`) i inne serwery zatrzymaj po teście. Dostęp z laptopa daje tunel `ssh -L <port>:localhost:<port>`; nie wystawiaj serwera na `0.0.0.0`.

## Dokumentacja
- Zmiana poleceń, formatu przebiegu albo pakietu aktualizuje `README.md` w tym samym commicie.
- Zmiana tego, co trafia do model-service (format pakietu, sposób publikacji), aktualizuje też `docs/site/model-service.html`. Zmiana roli katalogu w repozytorium aktualizuje `docs/site/overview.html`.
- Okno przesuwne strumienia w `src/model-service/app/streaming.py` ma tę samą logikę co `PhaseGatedWindowRecognizer` (okno w fazie migania), a domyślne parametry w sekundach (`MODEL_SERVICE_STREAM_*`) pochodzą z `continuous-eval`. Zmiana logiki okna albo nowe parametry z oceny zmieniają też usługę.
- `continuous-eval` (`continuous.py`) odtwarza nagrania ciągłe przez te same klasy rozpoznawania co `live`; nie zmieniaj ich logiki pod ocenę. Parametry w sekundach są w `GRIDS`, a wyniki do pracy to wariant `dobrane` z walidacji krzyżowej (nie ustawienie najlepsze na wszystkich danych).
