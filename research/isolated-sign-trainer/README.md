# isolated-sign-trainer

Trening, ocena i publikacja enkodera rozpoznawania **izolowanych** glos: punkty MediaPipe (144 wartości na
klatkę), enkoder czasowy uczony stratą Multi-Similarity z rekonstrukcją, rozpoznawanie 1-NN w indeksie FAISS.
Model i przetwarzanie są przeniesione bez zmian z `research/test_version` (szczegóły i sposób sprawdzenia
niżej), a całość działa ze skryptów, bez notatników.

## Instalacja

```bash
cd research/isolated-sign-trainer
uv sync                 # torch z CUDA 12.6, mediapipe 0.10.35, faiss-cpu (te same wersje co test_version)
uv sync --group dev     # + pytest
```

Modele MediaPipe (`hand_landmarker.task`, `pose_landmarker_full.task`) są brane z `data/mediapipe/`, a gdy ich
tam nie ma, z `../test_version/MediapipeModels/`. Potrzebne tylko do `extract` i `live`.

## Dane

Wszystkie polecenia przyjmują zbiór w jednej z postaci:

- katalog `<glosa>/*.npy` z surowymi punktami `[klatki × 144]` (NaN, gdy brak detekcji);
- katalog z podkatalogiem `Features/` (np. `../test_version`);
- **archiwum eksportu data-collection w formacie `training`** (`Features/<glosa>/<wideo>_<klip>.npy`); jest
  rozpakowywane do `data/cache/`. Format `raw` (225 kolumn) jest odrzucany.

Filmy `<glosa>/*.mp4` trzeba najpierw zamienić na punkty poleceniem `extract`.

### Pobranie zbioru z data-collection (`fetch`)

```bash
uv run python -m isolated_sign_trainer fetch --dataset PL            # nazwa albo id zbioru
# -> data/dc/PL-<data>-export<id>_training.zip
```

`fetch` loguje się do API data-collection, **zawsze zleca nowy eksport** `training`, czeka na jego koniec
(`in_queue` → `processing` → `done`), pobiera zip z podpisanego adresu MinIO i sprawdza jego format; na końcu
wylogowuje sesję. Adres to `--url` albo `DC_URL` (domyślnie `https://localhost:3444`, frontend z nginx, który
przekazuje `/api` i `/slep-bucket`); dla `localhost` certyfikat self-signed nie jest sprawdzany (`--insecure`
wymusza to dla innych adresów). Dane logowania: `DC_EMAIL` i `DC_PASSWORD` albo pytanie w terminalu; nie są
nigdzie zapisywane. Każdy eksport zostaje też na liście eksportów w data-collection (można go tam usunąć).

## Polecenia

```bash
uv run python -m isolated_sign_trainer extract --videos ../test_version/Dataset --out data/asl
uv run python -m isolated_sign_trainer check data/asl                    # klatki bez dłoni, znaki jednoręczne
uv run python -m isolated_sign_trainer check data/asl/BEE/x.npy --dump x.txt

# trening: 80/20 w obrębie glosy (jak test_version); kilka modeli lub ziaren -> <out>/<model>/seed<n>
uv run python -m isolated_sign_trainer train --data data/asl --out runs/asl --model all --seeds 1 2 3

# walidacja krzyżowa (mały zbiór) i dostrajanie z wag innego przebiegu
uv run python -m isolated_sign_trainer train --data pjm_training.zip --out runs/pjm-scratch --folds 5
uv run python -m isolated_sign_trainer train --data pjm_training.zip --out runs/pjm-finetune --folds 5 \
    --init runs/asl/transformer/seed1 --lr 3e-5 --epochs 60

# ocena enkodera na innym zbiorze bez treningu: słownik (wzorce) z ocenianego zbioru, 1-NN, k podziałów
uv run python -m isolated_sign_trainer evaluate --encoder runs/asl/transformer/seed1 --data pjm_training.zip \
    --out runs/eval/asl-to-pjm --folds 5

#   --shots 1 2 3 5 10 --repeats 20: dodatkowo accuracy przy k losowych wzorcach na glosę (shots.json)

uv run python -m isolated_sign_trainer report runs/asl/transformer/seed1 runs/eval/asl-to-pjm
uv run python -m isolated_sign_trainer compare runs/asl/*/* --out runs/compare/asl   # table.md/.csv/.tex + wykres

# rysunki do rozdziału 5 pracy (porównanie enkoderów + analiza Transformera), PDF i PNG
uv run python -m isolated_sign_trainer thesis-figures runs/asl/*/seed42 --out runs/figures
uv run python -m isolated_sign_trainer thesis-figures --eval runs/eval/asl-to-pjm --out runs/figures   # pjm-*

# pakiet dla model-service: enkoder z jednego przebiegu, słownik z dowolnego zbioru
uv run python -m isolated_sign_trainer publish --encoder runs/asl/transformer/seed1 \
    --index-data pjm_training.zip --to ../../src/model-service/storage

# test z kamerą w przeglądarce (kamera laptopa, obliczenia na serwerze)
uv run python -m isolated_sign_trainer live --package runs/asl/transformer/seed1 --port 7860   # --thresholds auto|base|custom
#   na laptopie: ssh -L 7860:localhost:7860 <serwer>, potem http://localhost:7860
uv run python -m isolated_sign_trainer report runs/live/live-<data>.csv
```

Domyślne parametry treningu to stałe z `test_version/TrainModel/train.py` (`TrainConfig` w `train.py`).
`--epochs`, `--lr`, `--rec-weight` (waga straty rekonstrukcji, domyślnie 0,25) i `--no-augment` zmieniają je
dla ablacji. Przy zbiorze mniejszym niż 20 glos sampler bierze wszystkie glosy w partii (P = liczba glos).
Istniejącego katalogu przebiegu `train` nie nadpisuje bez `--overwrite`. `--variant` nadaje nazwę wiersza w
tabelach `compare` (domyślnie model, z dopiskiem „dostrajanie” przy `--init`); `compare` grupuje po tej nazwie
i nie łączy przebiegów treningu z ocenami.

Enkoder i rodzaj modelu (Transformer, LSTM, BiLSTM, GRU, BiGRU) są rozpoznawane z checkpointu, także ze starych
checkpointów `test_version`. `--encoder` i `--package` przyjmują katalog przebiegu, pakiet z `publish` albo plik
`best_encoder.pt`. `publish` przyjmuje tylko Transformer, bo tylko taki enkoder buduje model-service.

## Co zapisuje przebieg

```
runs/<...>/
├─ config.json            parametry, źródło danych z odciskiem zawartości, commit, urządzenie
├─ split.json             które pliki są w treningu, a które w walidacji
├─ best_encoder.pt        wagi najlepszej epoki (EMA); format jak w test_version i model-service
├─ training_logs.npz      historia epok (klucze jak w test_version)
├─ train_embeddings.npz   osadzenia, etykiety i ścieżki (słownik dla model-service)
├─ val_embeddings.npz
├─ metrics.json           wynik najlepszej epoki (czyta go `compare`)
└─ figures/               po `report`: krzywe, odległości, lr, macierz pomyłek, czułość, t-SNE (PNG i PDF)
```

`report` daje robocze wykresy jednego przebiegu. `thesis-figures` rysuje wersje do pracy w jednym stylu
(szerokość tekstu 15 cm, paleta z `figures/thesis-style.tex`, podpisy po polsku, przecinek dziesiętny, nazwy
metryk *Accuracy* i *Recall*): `encoders-accuracy`, `encoders-loss`, `encoders-distances` z przebiegów
wszystkich enkoderów oraz `confusion-matrix`, `recall-per-class`, `tsne`, `pos-neg-distances` i
`lr-schedule` dla enkodera z `--main` (domyślnie Transformer).

Ocena (`evaluate`) zapisuje `metrics.json` (dokładność w każdym podziale, średnia ± odchylenie) i
`embeddings.npz` z predykcjami. Test z kamerą zapisuje każdą próbę do `runs/live/live-<data>.csv`, razem z
czasem MediaPipe na klatkę i czasem decyzji rozpoznawania; `report` liczy z niego średnią, medianę i p95.

Walidacja służy też do wyboru najlepszej epoki i do raportowania wyniku, a podział jest losowy w obrębie glosy,
więc te same osoby mogą być w obu zbiorach. Wyniki są przez to górnym oszacowaniem skuteczności dla nowych osób.
Dotyczy to też walidacji krzyżowej (`--folds`): wynik podziału to dokładność najlepszej epoki wybranej na tym
samym podziale. W eksporcie z data-collection jedno nagranie może mieć kilka klipów tej samej glosy, a podział
jest po klipach, więc klipy z jednego nagrania mogą trafić do obu części; to również zawyża wynik.
`evaluate` ostrzega, gdy enkoder był trenowany na ocenianym zbiorze (ten sam odcisk danych w `config.json`).

**Test z kamerą.** Parametry segmentacji i okna przesuwnego są w klatkach, jak w `test_version`, gdzie kamera
cv2 dawała ok. 30 kl./s przy 1280×720. Przeglądarka prosi o ten sam format, ale rzeczywiste tempo zależy od
łącza i czasu MediaPipe; zapisuje się je w CSV (`client_fps`) i trzeba je podać przy porównaniu wyników.
Progi okna przesuwnego zależą od słownika: osadzenia treningowe przebiegu to baza podstawowa (`min_score`
0,75), a słownik z `publish --index-data` to baza własna (`custom_min_score` 0,1), jak `*_db_base` i
`*_db_custom` w `test_version`. „Pomiń próbę” zeruje stan rozpoznawania.

## Zgodność z test_version i model-service

- `preprocessing.py`, `augmentation.py`, `sampler.py`, `distances.py` i `models/*.py` są kopiami plików z
  `test_version`; `tests/test_parity.py` sprawdza, że się nie rozjechały, oraz że przetwarzanie wstępne daje
  te same liczby co `src/model-service/app/landmarks.py`.
- Pętla treningowa w `train.py`, podział `build_splits`, `GestureDataset` i ocena 1-NN są przeniesione bez zmian
  w działaniu. Sprawdzone 22.12.2026: 35 epok Transformera starym i nowym kodem na tych samych danych daje
  identyczne logi (różnica 0 w stracie, dokładności, lr i odległościach), a stare checkpointy pięciu
  enkoderów ocenione nowym kodem dają identyczne osadzenia i te same dokładności co w ich logach.
- Opublikowany pakiet wczytuje kod `model-service` (`load_encoder`, `build_faiss_index`). Słownik z
  `--index-data` pomija sekwencje krótsze niż 8 klatek, jak dawny `build_index_from_videos`.

Świadome różnice względem `test_version`:
- `extract` tworzy świeżą parę landmarkerów MediaPipe dla każdego filmu. W `collector.py` para była używana dla
  kolejnych filmów w procesie, a w trybie VIDEO stan śledzenia przechodził z poprzedniego filmu, więc wynik
  zależał od kolejności i liczby procesów (różnice do 0,7 we współrzędnych). Punkty z `extract` różnią się
  więc nieco od dawnych `test_version/Features`.
- `check` uznaje za brak klatkę bez żadnej dłoni; dawny skrypt liczył gorszą dłoń, przez co każdy znak
  jednoręczny wychodził jako „bad”.
- Pliki krótsze niż 1 klatka są pomijane przed utworzeniem zbioru, żeby ścieżki w `*_embeddings.npz` zgadzały
  się z osadzeniami (w `test_version` pusty plik przesuwał ścieżki).

## Integracja z data-collection (planowana)

Jedynym wejściem treningu jest `train(TrainConfig)` z `isolated_sign_trainer.train`, a danymi archiwum eksportu
`training`, które data-collection już tworzy. Zadanie treningu w DC może więc wywołać tę funkcję na eksporcie,
a wynik przekazać do `publish` (enkoder + słownik) dla model-service.
