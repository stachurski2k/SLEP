# SLEP

Zbieranie i opisywanie nagrań polskiego języka migowego, trenowanie modeli rozpoznawania gestów i nauka języka migowego.

Dokumentacja projektu: [`docs/site/`](docs/site/index.html), po uruchomieniu pod http://localhost:8088/ (instalacja: [`docs/site/install.html`](docs/site/install.html)).

Szybki start (cała aplikacja; na Windowsie `.\start.ps1`, z GPU `make up-gpu` / `.\start.ps1 -Gpu`):
```
make up
```

Nie uruchamiaj gołego `docker compose up --build`: startuje jednocześnie `s3` i `s3-dev`, które zajmują ten sam port 9000.
