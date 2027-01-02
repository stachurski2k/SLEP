# isolated-sign-trainer

Trening, ocena i publikacja enkodera rozpoznawania **izolowanych** glos. Wejściem są punkty MediaPipe
(144 wartości na klatkę), enkoder czasowy uczy się metryki (Multi-Similarity + rekonstrukcja), a rozpoznawanie
to 1-NN w indeksie FAISS. Model i przetwarzanie są przeniesione bez zmian z `research/test_version`
([zgodność](#zgodność-z-test_version-i-model-service)); wszystko działa z wiersza poleceń, bez notatników.

```
data-collection ──fetch──► data/dc/*.zip ──check──► (czy dane są w porządku)
                                 │
                                 ├──train──► runs/<przebieg>/ ──report / compare / thesis-figures──► wykresy, tabele
                                 │                 │
                                 │                 ├──evaluate──► runs/<ocena>/      (enkoder na innym zbiorze)
                                 │                 │
                                 └──(słownik)──────┴──publish──► pakiet ──upload──► model-service (podmiana modelu języka)
                                                                     ├──release──► wydanie GitHub `models` (nowe instalacje)
                                                                     └──live──► test z kamerą (runs/live/)
```

## Gdzie i jak uruchamiać

- **Wszystkie polecenia uruchamiasz na serwerze z GPU, w katalogu `research/isolated-sign-trainer`.** Ścieżki
  w poleceniach i w zapisanych plikach są względne do tego katalogu.
- Wyjątki: `fetch` potrzebuje działającego data-collection (domyślnie `https://localhost:3444` na tym samym
  serwerze), a `live` otwiera się w przeglądarce na laptopie przez tunel SSH.
- Postać polecenia: `uv run isolated-sign-trainer <polecenie> …` (to samo co
  `uv run python -m isolated_sign_trainer <polecenie> …`). `--help` przy każdym poleceniu pokazuje opcje.

```bash
cd research/isolated-sign-trainer
uv sync                 # torch z CUDA 12.6, mediapipe 0.10.35, faiss-cpu (te same wersje co test_version)
uv sync --group dev     # + pytest; testy: uv run pytest
```

Dwa katalogi robocze, oba poza gitem:

| Katalog | Co w nim jest |
|---|---|
| `data/dc/` | archiwa eksportów z data-collection (`fetch`) |
| `data/cache/` | rozpakowane archiwa; tworzone same przy pierwszym użyciu zipa, można usuwać |
| `data/mediapipe/` | opcjonalnie modele MediaPipe; bez nich brane są z `../test_version/MediapipeModels/` |
| `runs/` | wszystkie wyniki: przebiegi, oceny, tabele, rysunki, pakiety, testy z kamerą |

## Polecenia w skrócie

| Polecenie | Co robi | Wejście | Zapisuje |
|---|---|---|---|
| `fetch` | nowy eksport `sequences` w DC i pobranie zipa | nazwa albo id zbioru w DC | `data/dc/<zbiór>-<data>-export<id>_sequences.zip` |
| `extract` | punkty MediaPipe z filmów | katalog `<glosa>/*.mp4` | `--out/<glosa>/*.npy` |
| `check` | klatki bez dłoni, znaki jednoręczne | [zbiór](#dane-wejściowe) albo plik `.npy` | nic (wynik w terminalu); `--dump` zapisuje współrzędne do pliku tekstowego |
| `train` | trening enkodera (80/20 albo k podziałów) | zbiór | [katalog przebiegu](#przebieg-treningu-train) w `--out` |
| `evaluate` | ocena gotowego enkodera na innym zbiorze, bez treningu | przebieg + zbiór | [katalog oceny](#ocena-evaluate) w `--out` |
| `report` | robocze wykresy | przebieg, ocena albo CSV z `live` | `<przebieg>/figures/`, `<ocena>/figures/`, `runs/live/live-<sesja>/` |
| `compare` | tabela średnia ± odchylenie | wiele przebiegów i ocen | [`--out`](#tabela-compare): `table.md/.csv/.tex`, `accuracy.pdf/.png` |
| `thesis-figures` | rysunki do rozdziałów 5 i 6 pracy | przebiegi (po jednym na enkoder), ocena (`--eval`), CSV z `live` (`--live`) albo wynik `continuous-eval` (`--continuous`) | `--out/*.pdf` i `*.png` |
| `publish` | pakiet dla model-service | przebieg (Transformer), język + opcjonalnie zbiór na słownik | [pakiet](#pakiet-publish) i `<język>.zip` w `--to` |
| `upload` | podmiana modelu języka w działającym model-service | pakiet albo `<język>.zip`, token w `MODEL_SERVICE_ADMIN_TOKEN` | nic lokalnie; nowy model w usłudze |
| `release` | zip do wydania GitHub `models` (pobiera je model-service przy pierwszym starcie) | pakiet albo `<język>.zip` | zasób `<język>.zip` w wydaniu |
| `live` | test z kamerą w przeglądarce (strona + FastAPI) | przebieg albo pakiet | [CSV](#test-z-kamerą-live) w `runs/live/` |
| `continuous-eval` | ocena rozpoznawania ciągłego: segmentacja po pauzie, segmentacja po ruchu, okno przesuwne | pakiet + zipy `sequences` z nagraniami kilku glos pod rząd | [wyniki](#ocena-ciągła-continuous-eval) w `--out` |
| `baseline` | metody bazowe bez uczenia: 1-NN na przetworzonych sekwencjach | zbiór (ten sam podział 80/20 co `train`) | `--out/metrics.json` |
| `new-glosses` | dopisywanie glos spoza treningu do słownika bez treningu: accuracy starych i nowych glos | przebiegi enkoderów + ich zbiór treningowy + zbiór z nowymi glosami | `--out/new-glosses.json`, `asl-new-glosses.pdf` |
| `external-eval` | walidacja na osobie spoza treningu: klipy izolowane i nagrania ciągłe, bez doboru na nich; nagrania bez migania (fałszywe decyzje) | przebieg albo pakiet + zipy nowej osoby + `best_params.json` z `continuous-eval` | [wyniki](#walidacja-na-osobie-spoza-treningu-external-eval) w `--out` |

## Scenariusze

### Wyniki do rozdziału 5: pięć enkoderów na zbiorze ASL

Tak powstały wyniki w pracy (zbiór 9 w data-collection, ziarno 42).

```bash
uv run isolated-sign-trainer fetch --dataset 9
#   -> data/dc/ASL-CUSTOM32-<data>-export<id>_sequences.zip
uv run isolated-sign-trainer train --data data/dc/ASL-CUSTOM32-*.zip --out runs/asl-dc9 --model all --seeds 42
#   -> runs/asl-dc9/{transformer,lstm,bilstm,gru,bigru}/seed42/   (ok. 2–3 min na enkoder na RTX A5000)
uv run isolated-sign-trainer compare runs/asl-dc9/*/* --out runs/compare/asl-dc9
uv run isolated-sign-trainer thesis-figures runs/asl-dc9/*/seed42 --out runs/figures
#   -> encoders-accuracy, encoders-loss, encoders-distances (porównanie)
#      confusion-matrix, recall-per-class, tsne, pos-neg-distances, lr-schedule (Transformer, --main)
```

Kilka ziaren daje w `compare` średnią ± odchylenie dla każdego enkodera. Z `--split-seed 42` podział 80/20 jest
ten sam dla wszystkich ziaren, więc rozrzut pochodzi tylko z losowości treningu (bez tego ziarno zmienia też
podział):

```bash
uv run isolated-sign-trainer train --data data/dc/ASL-CUSTOM32-*.zip --out runs/asl-dc9 --model all \
    --seeds 43 44 --split-seed 42
uv run isolated-sign-trainer compare runs/asl-dc9/*/seed* --out runs/compare/asl-dc9-seeds
```

Ablacja (Transformer, jeden element naraz, te same ziarna i podział) i metody bazowe bez uczenia:

```bash
ASL=data/dc/ASL-CUSTOM32-*.zip; A="--data $ASL --seeds 42 43 44 --split-seed 42"
uv run isolated-sign-trainer train $A --out runs/ablation/no-rec --rec-weight 0 --variant "bez rekonstrukcji"
uv run isolated-sign-trainer train $A --out runs/ablation/no-augment --no-augment --variant "bez augmentacji"
uv run isolated-sign-trainer train $A --out runs/ablation/softmax --loss softmax --variant "softmax"
uv run isolated-sign-trainer train $A --out runs/ablation/no-norm --skip-preprocess normalization \
    --variant "bez normalizacji"
uv run isolated-sign-trainer train $A --out runs/ablation/no-filter --skip-preprocess temporal_filter \
    --variant "bez filtracji czasowej"
uv run isolated-sign-trainer baseline --data $ASL --out runs/ablation/baseline --split-seed 42
uv run isolated-sign-trainer compare runs/asl-dc9/transformer/seed* runs/ablation/*/transformer/seed* \
    --out runs/compare/ablation
```

Dopisywanie glos spoza treningu (rysunek „asl-new-glosses” w rozdziale 5): glosy zbioru `--new` obecne
w treningu są pomijane, a pozostałe dopisywane do słownika części treningowej po jednej, w 10 losowych
kolejnościach na fałd (5 fałdów nagrań nowych glos: wzorce i zapytania) i enkoder.

```bash
uv run isolated-sign-trainer new-glosses --encoders runs/asl-dc9/transformer/seed* --data $ASL \
    --new data/dc/ASL-TOP32-<data>-export<id>_sequences.zip --out runs/new-glosses
```

W wariancie `softmax` `val_accuracy` to nadal 1-NN na osadzeniach (jak w pozostałych), a accuracy samego
klasyfikatora jest w `metrics.json` jako `val_softmax_accuracy`.

### Wyniki do rozdziału 5: PJM i transfer z ASL

Zbiór 2 (PJM), 5-krotna walidacja krzyżowa, trzy warianty. `--variant` to nazwa wiersza w tabeli `compare`.

```bash
uv run isolated-sign-trainer fetch --dataset 2          # -> data/dc/PL-<data>-export<id>_sequences.zip
PJM=data/dc/PL-<data>-export<id>_sequences.zip         # wstaw nazwę swojego pliku

# (a) enkoder ASL bez douczania, słownik z PJM; --shots: accuracy przy k wzorcach na glosę
uv run isolated-sign-trainer evaluate --encoder runs/asl-dc9/transformer/seed42 --data $PJM \
    --out runs/pjm/a-asl-frozen --folds 5 --variant "ASL bez douczania" --shots 1 2 3 5 10 15 20 25

# (b) trening tylko na PJM
uv run isolated-sign-trainer train --data $PJM --out runs/pjm/b-scratch --folds 5 --variant "tylko PJM"

# (c) enkoder ASL douczony na PJM
uv run isolated-sign-trainer train --data $PJM --out runs/pjm/c-finetune --folds 5 \
    --init runs/asl-dc9/transformer/seed42 --lr 3e-5 --epochs 100 --variant "ASL douczony na PJM"

# tabela dla (b) i (c); wynik (a) jest w runs/pjm/a-asl-frozen/metrics.json (accuracy_mean, accuracy_std),
# bo compare nie łączy przebiegów treningu z ocenami
uv run isolated-sign-trainer compare runs/pjm/b-scratch/fold* runs/pjm/c-finetune/fold* --out runs/compare/pjm
uv run isolated-sign-trainer thesis-figures --eval runs/pjm/a-asl-frozen --out runs/figures
#   -> pjm-confusion-matrix, pjm-tsne, pjm-shots
```

Kolejne ziarna przy tych samych fałdach: `--seeds 43 44 --split-seed 42` (wyniki w `<out>/transformer/seed<n>/fold<i>/`).

Rysunki do pracy kopiuje się ręcznie z `runs/figures/*.pdf` do
`docs/engineering-project-latex/figures/train-results/`.

### Walidacja na osobie spoza treningu (rozdziały 5 i 6)

Klipy izolowane i nagrania ciągłe osoby, której nie ma w zbiorze treningowym. Model i parametry są gotowe:
nic nie jest dobierane na tych nagraniach.

```bash
# słownik = osadzenia treningowe przebiegu (jak model-service); parametry ciągłe all_data z continuous-eval
uv run isolated-sign-trainer external-eval --package runs/pjm/b-scratch/fold1 \
    --isolated data/dc/<klipy>_sequences.zip --continuous data/dc/<ciągłe>_sequences.zip \
    --params runs/continuous/pjm/best_params.json --out runs/external/b-scratch/fold1 --variant "tylko PJM"
# enkoder ASL bez douczania: najpierw pakiet ze słownikiem z klipów PJM
uv run isolated-sign-trainer publish --encoder runs/asl-dc9/transformer/seed42 --to runs/packages/asl-pjm \
    --language pjm --index-data $PJM
uv run isolated-sign-trainer external-eval --package runs/packages/asl-pjm --isolated data/dc/<klipy>.zip \
    --out runs/external/a-asl-frozen/seed42 --variant "ASL bez douczania"
# średnia ± odchylenie po przebiegach (część izolowana)
uv run isolated-sign-trainer compare $(find runs/external -name metrics.json -printf "%h ") --out runs/compare/external
```

Osoby z zespołu jedna po drugiej poza treningiem (leave-one-signer-out): `--groups` z plikiem JSON, który
przypisuje zakresy id nagrań w DC (pierwsza liczba w nazwie klipu `<wideo>_<klip>.npy`) do osób. Plik trzymaj
w `data/` (poza repozytorium) i oznaczaj osoby literami, bez imion.

```bash
# data/pjm-signers.json: {"A": [[16, 54]], "B": [[55, 59], [133, 136]], ...}
uv run isolated-sign-trainer evaluate --encoder runs/asl-dc9/transformer/seed42 --data $PJM \
    --out runs/loso/a-asl-frozen-seed42 --groups data/pjm-signers.json --variant "ASL bez douczania (LOSO)"
uv run isolated-sign-trainer train --data $PJM --out runs/loso/b-scratch-seed42 --groups data/pjm-signers.json \
    --seeds 42 --variant "tylko PJM (LOSO)"
#   -> runs/loso/b-scratch-seed42/fold<i>/ (metrics.json: tag_group = osoba w walidacji)
```

### Publikacja i test z kamerą

```bash
# enkoder z ASL, słownik z PJM (bez --index-data słownikiem jest zbiór treningowy przebiegu)
uv run isolated-sign-trainer publish --encoder runs/asl-dc9/transformer/seed42 --index-data $PJM \
    --language pjm --to runs/packages/asl-dc9-transformer__pjm

# podmiana modelu PJM w działającym model-service (token jak w .env w katalogu głównym repozytorium)
export MODEL_SERVICE_ADMIN_TOKEN=...
uv run isolated-sign-trainer upload --package runs/packages/asl-dc9-transformer__pjm --url http://localhost:5001

# model dla nowych instalacji: zastępuje pjm.zip w wydaniu GitHub `models` (wymaga `gh auth login`)
uv run isolated-sign-trainer release --package runs/packages/asl-dc9-transformer__pjm

uv run isolated-sign-trainer live --package runs/packages/asl-dc9-transformer__pjm --port 7860
#   na laptopie: ssh -L 7860:localhost:7860 <serwer>, potem http://localhost:7860
#   po teście:   uv run isolated-sign-trainer report runs/live/live-<sesja>.csv
```

### Wyniki do rozdziału 6: test z kamerą

Tak powstały rysunki 6.4: model `runs/pjm/b-scratch/fold1` (wariant (b), trening tylko na PJM), po dwie sesje
po 21 prób w każdym trybie.

```bash
uv run isolated-sign-trainer live --package runs/pjm/b-scratch/fold1 --port 7860
uv run isolated-sign-trainer thesis-figures --live runs/live/live-<sesja1>.csv runs/live/live-<sesja2>.csv … \
    --out runs/figures-ch6
#   -> live-accuracy, live-confusion-matrices, live-score-margin, live-trial-length
```

Tryb każdej próby jest zapisany w CSV, więc pliki obu trybów podaje się razem.

### Własne filmy zamiast eksportu z DC

```bash
uv run isolated-sign-trainer extract --videos ../test_version/Dataset --out data/asl   # <glosa>/*.mp4 -> *.npy
uv run isolated-sign-trainer check data/asl
uv run isolated-sign-trainer train --data data/asl --out runs/asl
```

## Opcje poleceń

**`fetch`**
- `--dataset` nazwa albo id zbioru; `--out` katalog (domyślnie `data/dc`).
- `--url` adres data-collection (albo `DC_URL`; domyślnie `https://localhost:3444`, nginx przekazuje `/api` i
  `/slep-bucket`). Dla `localhost` certyfikat self-signed nie jest sprawdzany; `--insecure` wymusza to dla
  innych adresów.
- Logowanie: `DC_EMAIL` i `DC_PASSWORD` albo pytanie w terminalu. Dane logowania nie są nigdzie zapisywane.
- **Zawsze zleca nowy eksport**, czeka na koniec (`in_queue` → `processing` → `done`), pobiera zip, sprawdza
  format i wylogowuje sesję. Eksport zostaje na liście eksportów w data-collection.

**`train`**
- `--data`, `--out` (wymagane).
- `--model transformer|lstm|bilstm|gru|bigru|all` (można kilka) i `--seeds` (domyślnie 42). Przy więcej niż
  jednym modelu albo ziarnie wyniki trafiają do `<out>/<model>/seed<n>/`, przy jednym prosto do `<out>/`.
- `--folds k`: k-krotna walidacja krzyżowa (podział warstwowy po glosach) zamiast 80/20; każdy podział w
  `<out>/fold<i>/`.
- `--groups <plik.json>`: walidacja leave-one-group-out zamiast `--folds` (np. jedna osoba migająca poza
  treningiem w każdym fałdzie); plik `{"grupa": [[od, do], ...]}` z zakresami id nagrań, fałdy w kolejności
  nazw grup. Nagranie bez grupy albo w dwóch grupach to błąd.
- `--loss softmax` (ablacja): warstwa liniowa i entropia krzyżowa na osadzeniu zamiast straty Multi-Similarity;
  wybór epoki i `val_accuracy` nadal przez 1-NN, accuracy klasyfikatora w `val_softmax_accuracy`.
- `--skip-preprocess normalization temporal_filter` (ablacja): pomija przesunięcie i skalowanie względem barków
  albo usuwanie statycznych klatek z filtrem Savitzky-Golay (`preprocess_ablation` w `data.py`; `preprocessing.py`
  zostaje kopią z `test_version`). Takiego enkodera `publish` nie przyjmie.
- `--split-seed n`: ziarno podziału (80/20 albo fałdów), domyślnie równe ziarnu treningu. Stałe przy kilku
  `--seeds` daje te same dane walidacyjne we wszystkich przebiegach.
- `--init <przebieg>`: dostrajanie z wag innego przebiegu.
- `--epochs`, `--lr`, `--rec-weight` (domyślnie 0,25), `--no-augment`: zmiany względem stałych z
  `test_version/TrainModel/train.py` (`TrainConfig` w `train.py`).
- `--variant` nazwa w tabelach `compare` (domyślnie model, z dopiskiem „dostrajanie” przy `--init`).
- `--overwrite`: bez tego istniejący katalog przebiegu nie jest nadpisywany.
- Przy mniej niż 20 glosach sampler bierze wszystkie glosy w partii.

**`evaluate`**
- `--encoder` (przebieg, pakiet albo `best_encoder.pt`), `--data`, `--out` (wymagane).
- `--folds` (domyślnie 5), `--seed` (42), `--groups` (jak w `train`, zamiast `--folds`), `--variant`.
- W każdym podziale słownik to część zbioru, a reszta jest rozpoznawana 1-NN. Ostrzega, gdy enkoder był
  trenowany na ocenianym zbiorze.
- `--shots 1 2 5 …` i `--repeats` (domyślnie 20): accuracy przy k losowych wzorcach na glosę.

**`compare`**: lista przebiegów i ocen, `--out`. Grupuje po `variant` z `metrics.json` (`--group-by` zmienia
pole) i nie łączy przebiegów treningu z ocenami.

**`thesis-figures`**: przebiegi po jednym na enkoder, `--out`, `--main` (enkoder do analizy, domyślnie
Transformer); z `--eval` katalogi ocen, z `--live` pliki CSV z testów z kamerą (accuracy dla każdej glosy,
macierze pomyłek, `score` i margines, liczba klatek do decyzji; obie wersje trybów na jednym rysunku). Styl pracy: szerokość 15 cm, paleta z `figures/thesis-style.tex`,
podpisy po polsku, przecinek dziesiętny, nazwy metryk *Accuracy* i *Recall*.

**`publish`**: `--encoder`, `--to`, `--language` (`pjm` albo `asl`, język modelu w model-service), `--index-data`
(zbiór na słownik). Tylko Transformer, bo tylko taki enkoder buduje model-service. Słownik z `--index-data`
pomija sekwencje krótsze niż 8 klatek.

**`upload`**: `--package` (katalog z `publish` albo `<język>.zip`), `--url` (`http://localhost:5001`). Token
z `MODEL_SERVICE_ADMIN_TOKEN`; model-service sprawdza pakiet, wczytuje go i dopiero wtedy zastępuje
poprzedni model tego języka.

**`release`**: `--package`, `--repo` (domyślnie repozytorium z bieżącego katalogu). Wgrywa `<język>.zip` do wydania
`models` z `--clobber`; zakłada wydanie, jeśli go nie ma. To publikacja w publicznym repozytorium.

**`live`**: `--package` (przebieg albo pakiet), `--port` (7860), `--out` (`runs/live`), `--thresholds`
(`auto` / `base` / `custom`, [niżej](#test-z-kamerą-live)).

**`continuous-eval`**: `--package`, `--data P1=<zip> P2=<zip>` (nazwa protokołu i eksport `sequences`), `--out`,
`--fps` (tempo strumienia, 12,5 jak w teście z kamerą), `--compare-fps` (domyślnie 30), `--methods`.

**`baseline`**: `--data`, `--out`, `--split-seed` (42). 1-NN (odległość euklidesowa) na sekwencjach po pełnym
przetwarzaniu wstępnym: cała sekwencja 60 × 144 spłaszczona do wektora (`val_accuracy_sequence`) i średnia po czasie
(`val_accuracy_time_mean`).

**`external-eval`**: `--package` (przebieg albo pakiet), `--out`, co najmniej jedno z `--isolated <zip>` i
`--continuous <zip>` i `--rest <zip>`; przy `--continuous` i `--rest` też `--params` (`best_params.json` z `continuous-eval`, bierze ustawienia
`all_data` dla każdej metody i tempa). `--rest`: nagrania bez migania (spoczynek, drobne ruchy); DC eksportuje
tylko nagrania z klipem, więc każde ma jeden klip na całą długość, a jego glosa jest pomijana. `--fps`,
`--compare-fps`, `--methods` jak w `continuous-eval`, `--variant`. `--params-fps 12.5`: przy każdym tempie
parametry dobrane dla 12,5 kl./s (jedno ustawienie jak w model-service); z `--compare-fps 2 3 5 7.5 10 20 30` daje
zależność wyniku od tempa strumienia (rozdział 6, minimalne tempo).

**`new-glosses`**: `--encoders` (przebiegi), `--data` (ich zbiór treningowy), `--new`, `--out`, `--split-seed` (42),
`--folds` (5), `--orders` (10).

**`extract`**: `--videos`, `--out`, `--mediapipe` (katalog z `hand_landmarker.task` i
`pose_landmarker_full.task`), `--workers`.

## Dane wejściowe

`--data` i `--index-data` przyjmują zbiór w jednej z postaci:
- **archiwum eksportu z data-collection (`sequences`)**: całe nagrania `sequences/<wideo>/landmarks.npy`
  [klatki × 225] z `clips.json` (glosa i granice klipów). Przy rozpakowaniu do `data/cache/` klipy są wycinane
  do `Features/<glosa>/<wideo>_<klip>.npy` (`sequences.py`) tak samo jak w dawnym eksporcie `training`, więc
  podziały i wyniki się nie zmieniają. Całe nagrania czyta `sequences.load_sequences` (ocena ciągła);
- dawne archiwum eksportu `training` (`Features/<glosa>/<wideo>_<klip>.npy`); dawny `raw` jest odrzucany;
- katalog `<glosa>/*.npy`;
- katalog z podkatalogiem `Features/` (np. `../test_version`).

Każdy plik `.npy` to tablica `[klatki × 144]`: punkty 11–16 pozy (18 wartości), lewa dłoń (63), prawa dłoń
(63); NaN, gdy brak detekcji.

## Co zapisują polecenia

### Przebieg treningu (`train`)

```
runs/<przebieg>/                (przy --folds: runs/<przebieg>/fold<i>/, ten sam układ w każdym)
├─ config.json            wszystkie parametry, źródło danych z odciskiem zawartości, commit, urządzenie
├─ split.json             label_map oraz listy plików train i val
├─ metrics.json           wynik najlepszej epoki (czyta go compare)
├─ best_encoder.pt        wagi najlepszej epoki (EMA); format jak w test_version i model-service
├─ training_logs.npz      historia epok: straty, val_acc, lr, odległości, predykcje najlepszej epoki
├─ train_embeddings.npz   osadzenia, etykiety i ścieżki zbioru treningowego (słownik)
├─ val_embeddings.npz     to samo dla walidacji
└─ figures/               po report: curves, distances, lr-schedule, confusion-matrix,
                          recall-per-class, tsne-train, tsne-val (PNG i PDF)
```

Klucze `metrics.json`: `kind` (`train`), `variant`, `model`, `seed`, `best_epoch`, `epochs_run`,
`val_accuracy`, `val_loss`, `train_loss`, `train_d_pos`, `train_d_neg`, `val_d_pos`, `val_d_neg`, `val_margin`,
`train_size`, `val_size`, `classes`, `seconds` (oraz `fold` i `folds` przy walidacji krzyżowej). Odległości
`d_pos` i `d_neg` to średnie odległości do osadzeń tej samej i innych glos.

Postęp treningu idzie tylko na terminal. Żeby go zachować, przekieruj wyjście do pliku w katalogu przebiegu,
np. `… > runs/asl-dc9/train.log 2>&1`.

### Ocena (`evaluate`)

```
runs/<ocena>/
├─ metrics.json      kind=evaluate, fold_accuracy, accuracy_mean, accuracy_std, accuracy_pooled,
│                    odległości, trained_on_same_data, źródła enkodera i danych
├─ embeddings.npz    osadzenia, etykiety, predykcje, numer podziału i ścieżka każdej próbki
├─ shots.json        przy --shots: accuracy (średnia, odchylenie) dla każdego k
└─ figures/          po report: confusion-matrix, recall-per-class, tsne
```

### Tabela (`compare`)

`table.md` (wypisywana też w terminalu), `table.csv`, `table.tex` (przecinek dziesiętny, gotowa do pracy) i
wykres `accuracy.pdf/.png`. Wiersz to wariant: średnia ± odchylenie po ziarnach albo podziałach.

### Pakiet (`publish`)

Ten sam układ co `src/model-service/storage/models/<język>/`:

```
<pakiet>/
├─ encoder/best_encoder.pt              wagi z label_map słownika
├─ embeddings/train_embeddings.npz      słownik: embeddings, labels, id_to_label, paths, label_names
├─ manifest.json                        język, skąd enkoder, skąd słownik (index.kind: base albo custom), lista glos
└─ <język>.zip                          trzy pliki wyżej; to wgrywają `upload` i `release`
```

### Test z kamerą (`live`)

`live` uruchamia serwer FastAPI (tylko `127.0.0.1`) z jedną stroną (`live_page.html`). Strona bierze obraz z kamery
laptopa, wysyła klatki jako JPEG przez WebSocket i rysuje nad podglądem punkty MediaPipe, które odsyła serwer:
dłonie w kolorze według `handedness` (Left/Right) i ramiona (punkty 11–16 pozy). Pokazuje też glosę do
pokazania, stan rozpoznawania, tabelę prób i pomiary na żywo: RTT (od wysłania klatki do odpowiedzi), liczbę
wysyłanych klatek na sekundę, rozdzielczość klatki na serwerze, liczbę wykrytych dłoni i to, czy wykryto pozę.
Rozdzielczość wysyłanych klatek (1280/960/640 px) i jakość JPEG wybiera się na stronie; „Lustrzany podgląd”
odwraca tylko wyświetlanie, a do serwera zawsze idzie obraz nieodbity, jak z kamery cv2 w `test_version`.

Przepływ klatek jest zbudowany tak, żeby opóźnienie nie rosło:
- strona wysyła kolejną klatkę dopiero po odpowiedzi na poprzednią (najwyżej ok. 30 na sekundę), więc bufory
  sieci i tunelu się nie zapychają;
- serwer odpowiada zaraz po odebraniu klatki; analizę robi osobny wątek, który bierze zawsze najnowszą klatkę i
  pomija starsze (`frames_skipped` w CSV);
- dłonie i poza są wykrywane równolegle (przy 1280×720 ok. 25 ms zamiast 45 ms na klatkę).

Wcześniejsza wersja na Gradio wysyłała każdą klatkę jako PNG w pełnej rozdzielczości (ok. 800 kB przy 1280×720
zamiast ok. 70 kB w JPEG) i kolejkowała klatki, więc przez tunel SSH opóźnienie rosło do kilku sekund.

Każda próba to wiersz w `runs/live/live-<sesja>.csv`: `trial`, `signer`, `mode`, `true_label`,
`predicted_label`, `correct`, `score`, `margin`, `decision_ms`, `mediapipe_ms_mean`, `frames_in_trial`,
`trial_seconds`, `client_fps` (klatki przeanalizowane na sekundę), `frames_skipped` (klatki pominięte, bo
przyszła nowsza, zanim serwer skończył poprzednią), `rtt_ms_mean` (średni RTT w próbie). `report` na tym pliku
tworzy katalog `runs/live/live-<sesja>/` z macierzą pomyłek, wykresem `score-margin` i `summary.json` (accuracy
oraz średnia, mediana i p95 czasów i kl./s).

Parametry segmentacji i okna przesuwnego są w klatkach, jak w `test_version`, gdzie kamera cv2 dawała ok.
30 kl./s przy 1280×720. Rzeczywiste tempo zależy od łącza i czasu MediaPipe (`client_fps` w CSV; trzeba je
podać przy porównywaniu wyników). Progi okna przesuwnego zależą od słownika: osadzenia treningowe przebiegu to
baza podstawowa (`min_score` 0,75), słownik z `publish --index-data` to baza własna (`custom_min_score` 0,1),
jak `*_db_base` i `*_db_custom` w `test_version`; `--thresholds auto` wybiera według `manifest.json`.
„Pomiń” zeruje stan rozpoznawania.

### Ocena ciągła (`continuous-eval`)

Nagrania z eksportu `sequences` (kilka glos pod rząd, każda oznaczona klipem w DC) są przerzedzane do `--fps`
(w chwili t bierze się ostatnią klatkę nagrania wyświetloną do t, jak w kamerze) i przechodzą klatka po klatce
przez `GestureSegmenter` (segmentacja po pauzie), `MotionSegmenter` (segmentacja po zatrzymaniu nadgarstków, nowa),
`SlidingWindowRecognizer` (okno przesuwne) i `PhaseGatedWindowRecognizer` (`faza`: okno oceniane tylko w fazie
migania, gdy nadgarstek się rusza; tak działa `model-service`). Decyzje są wyrównywane z glosami z anotacji (odległość edycyjna; przy
remisie decyzja trafia do glosy, w której klipie zapadła, ±0,5 s).

- Parametry są w sekundach (`GRIDS` w `continuous.py`) i przeliczane na klatki dla tempa strumienia. Wariant
  `rozdział 6` to parametry z pracy w klatkach (`SEGMENTER_PARAMS`, `SLIDING_PARAMS`).
- Dobór: walidacja krzyżowa po sekwencjach (2 fałdy; ta sama sekwencja we wszystkich protokołach jest w jednym
  fałdzie). Każde nagranie jest oceniane ustawieniem o najmniejszym WER na drugim fałdzie (wariant `dobrane`).
  `best_params.json` ma też ustawienie najlepsze na wszystkich danych (do wdrożenia, nie do raportu).
- Wynik enkodera dla odcinka strumienia jest liczony raz i dzielony między ustawieniami siatki.

```
<out>/
├─ summary.csv       tempo × metoda × wariant × protokół: WER, zamiany, usunięcia, wstawienia, score, margines, czas
├─ decisions.csv     wiersz na glosę z anotacji (zgodność, zamiana, usunięcie) i na wstawienie, z czasem decyzji
├─ grid.csv          każde ustawienie siatki na każdym fałdzie
├─ best_params.json  ustawienia dobrane w każdym fałdzie i na wszystkich danych
└─ config.json       pakiet, dane, siatki, tolerancja
```

### Walidacja na osobie spoza treningu (`external-eval`)

Klipy izolowane są osadzane enkoderem i rozpoznawane metodą 1-NN w słowniku modelu (indeks FAISS, podobieństwo
kosinusowe, jak w model-service). Nagrania ciągłe przechodzą przez te same metody co w `continuous-eval`,
z ustawieniami `all_data` z `--params`, przy `--fps` i `--compare-fps`.

```
<out>/
├─ metrics.json      kind=external: accuracy_mean (izolowane), wyniki per glosa, lista błędów,
│                    continuous_results (metoda@tempo: parametry, WER, zamiany, usunięcia, wstawienia),
│                    rest_results (metoda@tempo: fałszywe decyzje, minuty nagrań, decyzje na minutę, na nagranie)
├─ isolated.csv      klip, glosa, rozpoznana glosa, podobieństwo
├─ continuous.csv    wiersz na glosę z anotacji i na wstawienie (jak decisions.csv), z tempem i metodą
└─ rest.csv          wiersz na każdą decyzję w nagraniach bez migania
```

`compare` zestawia część izolowaną wielu przebiegów (grupy po `variant`), jak wyniki `evaluate`.

## Jak czytać wyniki

- Walidacja służy jednocześnie do wyboru najlepszej epoki i do raportowania wyniku, a podział jest losowy w
  obrębie glosy, więc te same osoby mogą być w obu częściach. Wyniki są górnym oszacowaniem skuteczności dla
  nowych osób. Dotyczy to też `--folds`. Z `--groups` osoba walidacyjna nie występuje w treningu, ale nadal
  wybiera najlepszą epokę; porównuj też accuracy z ostatniej epoki (`training_logs.npz`, `val_acc[-1]`).
- W eksporcie z data-collection jedno nagranie może mieć kilka klipów tej samej glosy, a podział jest po
  klipach, więc klipy z jednego nagrania mogą trafić do obu części.
- Jedno ziarno: na zbiorze ASL jedna próbka walidacyjna to ok. 0,44 pp, więc różnice o kilka próbek między
  enkoderami nie są rozstrzygające.

## Zgodność z test_version i model-service

- `preprocessing.py`, `augmentation.py`, `sampler.py`, `distances.py` i `models/*.py` są kopiami plików z
  `test_version`; `tests/test_parity.py` sprawdza, że się nie rozjechały, oraz że przetwarzanie wstępne daje
  te same liczby co `src/model-service/app/landmarks.py`.
- Pętla treningowa w `train.py`, podział `build_splits`, `GestureDataset` i ocena 1-NN są przeniesione bez zmian
  w działaniu. Sprawdzone 22.12.2026: 35 epok Transformera starym i nowym kodem na tych samych danych daje
  identyczne logi, a stare checkpointy pięciu enkoderów ocenione nowym kodem dają identyczne osadzenia i te same
  dokładności co w ich logach.
- Rodzaj enkodera jest rozpoznawany z checkpointu, także ze starych checkpointów `test_version`.
- Opublikowany pakiet wczytuje kod `model-service` (`load_encoder`, `build_faiss_index`).

Świadome różnice względem `test_version`:
- `extract` tworzy świeżą parę landmarkerów MediaPipe dla każdego filmu. W `collector.py` para przechodziła
  między filmami, a w trybie VIDEO stan śledzenia zależał od poprzedniego filmu (różnice do 0,7 we
  współrzędnych). Punkty z `extract` różnią się więc nieco od dawnych `test_version/Features`.
- `check` uznaje za brak klatkę bez żadnej dłoni; dawny skrypt liczył gorszą dłoń, przez co każdy znak
  jednoręczny wychodził jako „bad”.
- `recognize_gesture` (test z kamerą, tak samo w model-service) przeszukuje cały słownik, a nie
  `max(20, k, 3 × liczba glos)` najbliższych nagrań. Gdy wszystkie te nagrania należały do jednej glosy (np.
  ponad 21 wzorców na glosę i dobrze zamigany znak), margines wychodził nieskończony i nie było go w CSV. Teraz
  jest zawsze różnicą względem najbliższego nagrania innej glosy. Próg marginesu 0,03 przepuszczał
  nieskończoność, a skończony margines w takich przypadkach jest duży, więc decyzje praktycznie się nie
  zmieniają.
- Puste pliki są pomijane przed utworzeniem zbioru, żeby ścieżki w `*_embeddings.npz` zgadzały się z
  osadzeniami.

Trening nie jest częścią data-collection (decyzja z 22.12.2026). DC dostarcza dane przez eksport, a to
narzędzie je pobiera, trenuje i publikuje. `train(TrainConfig)` i `publish` można wywołać z kodu, gdyby trening
miał kiedyś trafić do zadania w DC.
