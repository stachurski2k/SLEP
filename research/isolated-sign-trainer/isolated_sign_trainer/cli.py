"""Wejście wiersza poleceń: ``python -m isolated_sign_trainer <polecenie>`` (opis w README.md)."""
import argparse
from pathlib import Path

from isolated_sign_trainer.models import MODELS


def _train(args):
    from isolated_sign_trainer.data import group_splits, kfold_splits, list_samples, resolve_features
    from isolated_sign_trainer.train import TrainConfig, train

    models = list(MODELS) if "all" in args.model else list(dict.fromkeys(args.model))
    if args.folds is not None and args.folds < 2:
        raise SystemExit("--folds musi być co najmniej 2")
    if args.folds and args.groups:
        raise SystemExit("--folds i --groups wykluczają się")
    overrides = {k: v for k, v in {
        "epochs": args.epochs, "learning_rate": args.lr, "rec_weight": args.rec_weight, "init": args.init,
        "variant": args.variant,
    }.items() if v is not None}
    overrides["overwrite"] = args.overwrite
    if args.loss:
        overrides["loss"] = args.loss
    if args.skip_preprocess:
        overrides["preprocess_skip"] = tuple(args.skip_preprocess)
    if args.no_augment:
        overrides["augment"] = False

    for model in models:
        for seed in args.seeds:
            run = Path(args.out)
            if len(models) > 1 or len(args.seeds) > 1:
                run = run / model / f"seed{seed}"
            if not args.folds and not args.groups:
                train(TrainConfig(data=args.data, out=str(run), model=model, seed=seed,
                                  split_seed=args.split_seed, **overrides))
                continue
            samples = list_samples(resolve_features(args.data))
            if args.groups:
                splits, label_map, names = group_splits(samples, args.groups)
            else:
                split_seed = seed if args.split_seed is None else args.split_seed
                splits, label_map = kfold_splits(samples, folds=args.folds, seed=split_seed)
                names = [None] * len(splits)
            for fold, (train_paths, val_paths) in enumerate(splits):
                tags = {"fold": fold, "folds": len(splits)}
                if names[fold] is not None:
                    tags["group"] = names[fold]
                config = TrainConfig(data=args.data, out=str(run / f"fold{fold}"), model=model, seed=seed,
                                     split_seed=args.split_seed, tags=tags, **overrides)
                train(config, split=(train_paths, val_paths, label_map))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="isolated_sign_trainer", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("extract", help="punkty MediaPipe z katalogu filmów <glosa>/*.mp4")
    p.add_argument("--videos", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--mediapipe", help="katalog z hand_landmarker.task i pose_landmarker_full.task")
    p.add_argument("--workers", type=int)

    p = sub.add_parser("fetch", help="nowy eksport `sequences` z data-collection i pobranie zipa")
    p.add_argument("--dataset", required=True, help="nazwa albo id zbioru w data-collection")
    p.add_argument("--out", default="data/dc")
    p.add_argument("--url", help="adres data-collection (domyślnie DC_URL albo https://localhost:3444)")
    p.add_argument("--insecure", action="store_true", help="nie sprawdzaj certyfikatu TLS (domyślnie tylko dla localhost)")

    p = sub.add_parser("check", help="braki dłoni i pozy w zbiorze albo w jednym pliku .npy")
    p.add_argument("data", help="zbiór (katalog/zip) albo plik .npy")
    p.add_argument("--dump", help="przy pliku .npy: zapisz współrzędne wszystkich klatek do pliku tekstowego")

    p = sub.add_parser("train", help="trening enkodera; kilka modeli/ziaren -> <out>/<model>/seed<n>")
    p.add_argument("--data", required=True, help="katalog <glosa>/*.npy, katalog z Features/ albo zip z DC")
    p.add_argument("--out", required=True)
    p.add_argument("--model", nargs="+", default=["transformer"], choices=[*MODELS, "all"])
    p.add_argument("--seeds", nargs="+", type=int, default=[42])
    p.add_argument("--split-seed", type=int,
                   help="ziarno podziału (80/20 albo fałdów); domyślnie = ziarno treningu. Stałe przy kilku "
                        "--seeds daje te same dane walidacyjne i zmienia tylko losowość treningu")
    p.add_argument("--folds", type=int, help="k-krotna walidacja krzyżowa zamiast podziału 80/20")
    p.add_argument("--groups", help="JSON {grupa: [[od, do], ...]} z zakresami id nagrań: walidacja leave-one-group-out "
                                    "(np. jedna osoba migająca poza treningiem w każdym fałdzie)")
    p.add_argument("--init", help="dostrajanie: katalog przebiegu albo checkpoint z wagami startowymi")
    p.add_argument("--epochs", type=int)
    p.add_argument("--lr", type=float)
    p.add_argument("--rec-weight", type=float, help="waga straty rekonstrukcji (domyślnie 0.25)")
    p.add_argument("--no-augment", action="store_true")
    p.add_argument("--loss", choices=["multi_similarity", "softmax"],
                   help="ablacja: softmax = warstwa liniowa i entropia krzyżowa zamiast Multi-Similarity")
    p.add_argument("--skip-preprocess", nargs="+", choices=["normalization", "temporal_filter"],
                   help="ablacja: pomiń kroki przetwarzania wstępnego (takiego enkodera nie da się opublikować)")
    p.add_argument("--variant", help="nazwa wariantu w tabelach `compare` (domyślnie: model)")
    p.add_argument("--overwrite", action="store_true", help="nadpisz istniejące wyniki w katalogu przebiegu")

    p = sub.add_parser("baseline", help="metody bazowe bez uczenia: 1-NN na przetworzonych sekwencjach "
                                        "(ten sam podział 80/20 co train)")
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--split-seed", type=int, default=42)

    p = sub.add_parser("evaluate", help="ocena enkodera na innym zbiorze (indeks z tego zbioru, walidacja krzyżowa)")
    p.add_argument("--encoder", required=True, help="katalog przebiegu albo best_encoder.pt")
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--folds", type=int, default=5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--groups", help="jak w train: leave-one-group-out zamiast --folds")
    p.add_argument("--variant", help="nazwa wariantu w tabelach `compare` (domyślnie: enkoder)")
    p.add_argument("--shots", nargs="+", type=int,
                   help="dodatkowo krzywa: accuracy przy k losowych nagraniach wzorcowych na glosę (shots.json)")
    p.add_argument("--repeats", type=int, default=20, help="liczba losowań wzorców dla każdego k")

    p = sub.add_parser("new-glosses", help="dopisywanie glos spoza treningu do słownika bez treningu: accuracy "
                                           "starych i nowych glos (new-glosses.json, asl-new-glosses.pdf)")
    p.add_argument("--encoders", required=True, nargs="+", help="przebiegi enkoderów, np. runs/asl-dc9/transformer/seed*")
    p.add_argument("--data", required=True, help="zbiór treningowy enkoderów (podział 80/20 jak w train)")
    p.add_argument("--new", required=True, help="zbiór z nowymi glosami (glosy z treningu są pomijane)")
    p.add_argument("--out", required=True)
    p.add_argument("--split-seed", type=int, default=42)
    p.add_argument("--folds", type=int, default=5, help="fałdy nagrań nowych glos (wzorce / zapytania)")
    p.add_argument("--orders", type=int, default=10, help="losowe kolejności dopisywania na fałd i enkoder")

    p = sub.add_parser("report", help="wykresy przebiegu, oceny albo testu z kamerą (CSV)")
    p.add_argument("paths", nargs="+")

    p = sub.add_parser("compare", help="tabela średnia ± odchylenie dla wielu przebiegów")
    p.add_argument("runs", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--group-by", help="pole z metrics.json (domyślnie: nazwa katalogu nadrzędnego)")

    p = sub.add_parser("thesis-figures", help="rysunki do pracy: enkodery i Transformer (rozdz. 5), --eval, --live (rozdz. 6)")
    p.add_argument("runs", nargs="+", help="katalogi przebiegów (po jednym na enkoder), ocen (--eval) albo CSV (--live)")
    p.add_argument("--out", required=True)
    p.add_argument("--main", default="transformer", help="enkoder do macierzy pomyłek, t-SNE itd.")
    p.add_argument("--eval", action="store_true",
                   help="katalogi to wyniki `evaluate`: macierz pomyłek, t-SNE i krzywa wzorców (pjm-*)")
    p.add_argument("--live", action="store_true", help="argumenty to CSV z testów `live` (rozdział 6)")
    p.add_argument("--continuous", action="store_true",
                   help="argument to katalog wyników `continuous-eval` (rozdział 6, nagrania ciągłe)")

    p = sub.add_parser("continuous-eval", help="ocena rozpoznawania ciągłego na nagraniach z eksportu sequences "
                                               "(segmentacja, ruch, okno; siatka w sekundach, walidacja krzyżowa)")
    p.add_argument("--package", required=True, help="pakiet z `publish` albo katalog przebiegu, np. runs/packages/pjm")
    p.add_argument("--data", required=True, nargs="+", metavar="PROTOKÓŁ=ZIP",
                   help="nagrania ciągłe: nazwa protokołu i zip eksportu, np. P1=data/dc/PJM-CONTINOUS-1-...zip")
    p.add_argument("--out", required=True, help="katalog wyników, np. runs/continuous/pjm")
    p.add_argument("--fps", type=float, default=12.5, help="tempo strumienia (12,5 jak w teście z kamerą)")
    p.add_argument("--compare-fps", type=float, nargs="*", default=[30.0], help="dodatkowe tempa do porównania")
    p.add_argument("--methods", nargs="+", default=["segmentacja", "ruch", "okno", "faza"],
                   choices=["segmentacja", "ruch", "okno", "faza"])

    p = sub.add_parser("external-eval", help="walidacja na osobie spoza treningu: izolowane (1-NN do słownika "
                                             "modelu) i ciągłe (parametry all_data z continuous-eval)")
    p.add_argument("--package", required=True, help="katalog przebiegu albo pakiet z `publish`")
    p.add_argument("--isolated", help="klipy nowej osoby: zip z DC albo katalog <glosa>/*.npy")
    p.add_argument("--continuous", help="nagrania ciągłe nowej osoby: zip eksportu sequences")
    p.add_argument("--rest", help="nagrania bez migania (spoczynek): zip eksportu sequences; klipy są pomijane, "
                                  "każda decyzja liczy się jako fałszywa")
    p.add_argument("--params", help="best_params.json z continuous-eval (wymagane z --continuous i --rest)")
    p.add_argument("--params-fps", type=float,
                   help="parametry dobrane dla tego tempa przy wszystkich tempach (np. 12.5: jedno ustawienie "
                        "jak w model-service, a --compare-fps 2 3 5 daje zależność wyniku od tempa strumienia)")
    p.add_argument("--out", required=True)
    p.add_argument("--fps", type=float, default=12.5)
    p.add_argument("--compare-fps", type=float, nargs="*", default=[30.0])
    p.add_argument("--methods", nargs="+", default=["segmentacja", "ruch", "okno", "faza"],
                   choices=["segmentacja", "ruch", "okno", "faza"])
    p.add_argument("--variant", help="nazwa wariantu w tabelach `compare` (domyślnie: nazwa katalogu modelu)")

    p = sub.add_parser("publish", help="pakiet dla model-service: enkoder + słownik")
    p.add_argument("--encoder", required=True)
    p.add_argument("--to", required=True, help="katalog pakietu, np. runs/packages/pjm")
    p.add_argument("--language", required=True, choices=["pjm", "asl"], help="język modelu w model-service")
    p.add_argument("--index-data", help="zbiór, z którego powstaje słownik (domyślnie: trening przebiegu)")

    p = sub.add_parser("upload", help="podmiana modelu języka w działającym model-service (token z "
                                      "MODEL_SERVICE_ADMIN_TOKEN)")
    p.add_argument("--package", required=True, help="katalog z `publish` albo <język>.zip")
    p.add_argument("--url", default="http://localhost:5001", help="adres model-service")

    p = sub.add_parser("release", help="<język>.zip do wydania GitHub `models` (pobierane przy pierwszym starcie)")
    p.add_argument("--package", required=True, help="katalog z `publish` albo <język>.zip")
    p.add_argument("--repo", help="owner/repo (domyślnie repozytorium z bieżącego katalogu)")

    p = sub.add_parser("live", help="test z kamerą w przeglądarce (strona + FastAPI, WebSocket)")
    p.add_argument("--package", required=True, help="katalog przebiegu albo pakiet z `publish`")
    p.add_argument("--port", type=int, default=7860)
    p.add_argument("--out", default="runs/live")
    p.add_argument("--thresholds", choices=["auto", "base", "custom"], default="auto",
                   help="progi okna przesuwnego: auto = z pakietu (słownik treningowy -> base, "
                        "publish --index-data -> custom)")

    args = parser.parse_args(argv)

    if args.command == "extract":
        import os
        for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "TF_NUM_THREADS"):  # jeden wątek na proces roboczy
            os.environ.setdefault(var, "1")
        from isolated_sign_trainer.landmarks import extract_directory
        done = extract_directory(Path(args.videos), Path(args.out), args.mediapipe, args.workers)
        print(f"Zapisano {done} plików w {args.out}")
    elif args.command == "fetch":
        from isolated_sign_trainer.fetch import DCError, fetch
        try:
            fetch(args.dataset, args.out, args.url, verify_tls=False if args.insecure else None)
        except DCError as exc:
            raise SystemExit(f"Błąd data-collection: {exc}")
    elif args.command == "check":
        from isolated_sign_trainer.check import check_dataset, check_file
        if args.data.endswith(".npy"):
            check_file(args.data, args.dump)
        else:
            check_dataset(args.data)
    elif args.command == "train":
        _train(args)
    elif args.command == "baseline":
        from isolated_sign_trainer.baseline import baseline
        baseline(args.data, args.out, args.split_seed)
    elif args.command == "evaluate":
        from isolated_sign_trainer.evaluate import evaluate
        if args.folds < 2:
            raise SystemExit("--folds musi być co najmniej 2")
        evaluate(args.encoder, args.data, args.out, folds=args.folds, seed=args.seed, variant=args.variant,
                 groups=args.groups)
        if args.shots:
            from isolated_sign_trainer.evaluate import shots_curve
            shots_curve(args.encoder, args.data, args.out, args.shots, args.repeats, args.folds, args.seed)
    elif args.command == "new-glosses":
        from isolated_sign_trainer.new_glosses import new_glosses
        new_glosses(args.encoders, args.data, args.new, args.out, args.split_seed, args.folds, args.orders)
    elif args.command == "report":
        from isolated_sign_trainer.report import report, report_live
        for path in args.paths:
            out = report_live(Path(path)) if path.endswith(".csv") else report(Path(path))
            print(f"Wykresy: {out}")
    elif args.command == "compare":
        from isolated_sign_trainer.compare import compare
        compare([Path(r) for r in args.runs], Path(args.out), args.group_by)
    elif args.command == "thesis-figures":
        from isolated_sign_trainer.thesis_figures import thesis_figures, thesis_figures_eval
        if args.continuous:
            from isolated_sign_trainer.thesis_figures import thesis_figures_continuous
            thesis_figures_continuous(args.runs[0], args.out)
        elif args.live:
            from isolated_sign_trainer.thesis_figures import thesis_figures_live
            thesis_figures_live(args.runs, args.out)
        elif args.eval:
            for run in args.runs:
                thesis_figures_eval(run, args.out)
        else:
            thesis_figures(args.runs, args.out, args.main)
    elif args.command == "continuous-eval":
        from isolated_sign_trainer.continuous import continuous_eval
        data = {}
        for item in args.data:
            if "=" not in item:
                parser.error(f"--data: oczekiwano PROTOKÓŁ=ZIP, jest {item!r}")
            name, path = item.split("=", 1)
            data[name] = path
        continuous_eval(args.package, data, args.out, args.fps, args.compare_fps, args.methods)
    elif args.command == "external-eval":
        from isolated_sign_trainer.external import external_eval
        external_eval(args.package, args.out, args.isolated, args.continuous, args.params, args.fps,
                      args.compare_fps, args.methods, args.variant, args.rest, args.params_fps)
    elif args.command == "publish":
        from isolated_sign_trainer.publish import publish
        publish(args.encoder, args.to, args.language, args.index_data)
    elif args.command == "upload":
        from isolated_sign_trainer.deploy import upload
        upload(args.package, args.url)
    elif args.command == "release":
        from isolated_sign_trainer.deploy import release
        release(args.package, args.repo)
    elif args.command == "live":
        from isolated_sign_trainer.live_app import run
        run(args.package, args.port, args.out, thresholds=args.thresholds)
