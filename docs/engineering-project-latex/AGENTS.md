# Praca inżynierska (`docs/engineering-project-latex`)

Obowiązują też zasady z głównego `AGENTS.md`. Pracę pisze kilka osób, każda swój rozdział; te zasady trzymają rysunki, tabele i zrzuty w jednym stylu. Wzorem jest rozdział o platformie do zbierania i anotacji danych (`chapters/04_annotation_platform_pl.tex`).

## Struktura
- `SLEP.tex`: preambuła i lista rozdziałów. Kompilowane są tylko rozdziały `chapters/*_pl.tex` i `chapters/09_bibliography.tex`; praca jest po polsku.
- `projektInzynierskiMS1z.cls`: klasa uczelni (kodowanie cp852). Nie zmieniaj jej; obejścia jej zachowania dopisuj w preambule `SLEP.tex`.
- `figures/thesis-style.tex`: wspólne kolory, style TikZ i makra (diagramy, ERD, drzewa katalogów, znaczniki na zrzutach). Nowy wspólny element dopisz tam, nie w pliku rysunku.
- `figures/<rozdział>/`: rysunki rozdziału, np. `figures/annotation-platform/`. Diagram to plik `.tex`, zrzut to `.jpg`.
- Rozdział o platformie edukacyjnej ma jeszcze obrazki z zewnętrznych narzędzi; przy zmianie przerysuj je według zasad poniżej.

## Kompilacja i sprawdzenie
Na maszynie nie ma TeX-a; kompiluj w kontenerze (z tego katalogu, Docker przez `sg docker -c` tam, gdzie trzeba):

```bash
docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp -v $PWD:/work -w /work texlive/texlive:latest latexmk -pdf -interaction=nonstopmode SLEP.tex
```

Po zmianie sprawdź w `SLEP.log`: błędy (`^!`), niezdefiniowane odwołania, `Overfull \hbox` w swoim rozdziale (żadnych nowych) i `Overfull \vbox`. Zmienione strony obejrzyj jako obraz, bo log nie pokazuje nachodzących napisów:

```bash
docker run --rm -u $(id -u):$(id -g) -v $PWD:/work -w /work texlive/texlive:latest gs -q -dSAFER -dBATCH -dNOPAUSE -sDEVICE=png16m -r80 -dFirstPage=23 -dLastPage=23 -sOutputFile=/tmp/strona.png SLEP.pdf
```

Pojedynczy diagram szybciej sprawdzisz w samodzielnym pliku `standalone` z tą samą preambułą (`tikz`, biblioteki z `SLEP.tex`, `\input{figures/thesis-style.tex}`). Pliki pośrednie i PDF są w `.gitignore`.

## Diagramy
- Tylko TikZ w LaTeX-u, bez zewnętrznych narzędzi do diagramów (draw.io, dbdiagram.io, Lucidchart) i bez wklejanych obrazków diagramów.
- Jeden diagram to plik `figures/<rozdział>/<nazwa>.tex` z samym `tikzpicture`, z komentarzem na górze (co przedstawia, etykieta rysunku). W rozdziale:

  ```latex
  \begin{figure}[htbp]
    \centering
    \resizebox{\textwidth}{!}{\input{figures/<rozdział>/<nazwa>.tex}}
    \caption{Opis rysunku.}
    \label{fig:<nazwa>}
  \end{figure}
  ```

- Kolory tylko z palety `thesis-style.tex`: `diaghead`, `diagline`, `diagmuted` i wypełnienia `fillfront` (interfejs, brama), `fillapp` (aplikacja, procesy), `filldata` (bazy, magazyny, kolejki). Czcionka bezszeryfowa (`\sffamily`), w kafelkach `\footnotesize`, w podpisach linii `\scriptsize`.
- Architektura i przepływ: kafelki `box=<wypełnienie>` z `\boxtitle{Nazwa}{opis \\ druga linia}`, połączenia `call` (strzałka wskazuje stronę inicjującą połączenie), podpisy `lbl`, granica grupy (np. Docker Compose) `group` przez bibliotekę `fit` na warstwie tła. Wzór: `figures/annotation-platform/system-architecture.tex`.
- ERD: makra `\dbtitle`, `\dbrows`, `\dbpk`, `\dbcol`, `\dbfk` i relacje `dbrel` / `dblogic` z krotnościami `dbone` i `dbmany`. Tabele w kolumnach co ok. 5,7 cm, kolumny w tej samej kolejności co w modelu. Wzór: `figures/annotation-platform/database-erd.tex`.
- Podpisy i opisy na diagramach po polsku; nazwy z kodu (tabele, ścieżki, klasy) w `\texttt`.
- Napis nie może nachodzić na linię, kafelek ani ramkę grupy. Podpis linii stawiaj na jej dłuższym odcinku (`pos`, `above`/`left`/`right`), a krótkie odcinki wydłużaj, przesuwając kafelki.

## Tabele
- Tabela jest w `center` + `minipage{\textwidth}`, z podpisem nad tabelą przez `\captionof{table}{...}` i etykietą `tab:...`.
- Kolumny o stałej szerokości `p{...}` sumujące się do ok. 13,8 cm (szerokość tekstu to 15 cm), `\footnotesize` (duże zestawienia `\scriptsize`), `\setlength{\tabcolsep}{4pt}`, `\renewcommand{\arraystretch}{1.15}`.
- Linie poziome `\hline` (nagłówek i grupy wierszy), bez linii pionowych; komórki tekstowe z `\raggedright`, koniec wiersza `\tabularnewline`.
- Długie nazwy w `\texttt` łam przez `\allowbreak` po `_` lub `/`, np. `\texttt{import\_dataset\_\allowbreak jobs}`; nie zostawiaj wierszy wystających poza kolumnę.
- Wzór: tabela API w `chapters/10_appendices_pl.tex` i tabele bazy w `chapters/04_annotation_platform_pl.tex`.

## Struktura katalogów i plików
- Zawsze `dirtree` w rysunku, nigdy `verbatim` ani obrazek:

  ```latex
  \begin{figure}[htbp]
    \centering
    \begin{minipage}{0.8\textwidth}
      \dirtreesetup
      \dirtree{%
        .1 \texttt{src/data-collection-backend/}.
        .2 \texttt{app/}\DTcomment{krótki opis}.
      }
    \end{minipage}
    \caption{Struktura projektu ...}
    \label{fig:...}
  \end{figure}
  ```

- Jedna pozycja na wiersz, komentarz `\DTcomment` krótki (kilka słów), szerokość `minipage` 0,6–0,8 tekstu.

## Zrzuty ekranu
- Format JPG, szerokość najwyżej 2560 px, jakość 85 (jak w rozdziałach o obu platformach); nie wstawiaj zrzutów PNG w pełnej rozdzielczości, bo PDF szybko rośnie.
- Przytnij do treści (bez pustego tła), a dane osobowe (adresy e-mail, nazwiska) rozmyj przed dodaniem do repozytorium; repozytorium jest publiczne. Nie pokazuj pasków adresu ani wewnętrznych adresów IP.
- Nazwy `<aplikacja>-<widok>[-<element>].jpg`, np. `dc-editor-timeline.jpg`.
- Dwa powiązane widoki obok siebie przez `subfigure` z osobnymi podpisami; zbliżenie elementu jako osobny plik, a nie wycinek pomniejszonego widoku.
- Kluczowe elementy oznaczaj znacznikami: `\markedshot{\textwidth}{plik.jpg}{\shotmark{x}{y}{1} ...}` (współrzędne to ułamki obrazu od lewego dolnego rogu), a w tekście `\shotref{1}`. Po przycięciu zrzutu przelicz współrzędne znaczników.

## Bibliografia
- Pozycje są w `literatura.bib`, a spis drukuje biblatex z biberem (`chapters/09_bibliography.tex`); `latexmk` uruchamia bibera sam. Spis zawiera tylko cytowane pozycje, numerowane według kolejności pierwszego cytowania.
- Każde źródło ma DOI sprawdzony w Crossref (`https://api.crossref.org/works/<doi>`); autorzy, tytuł, tom i strony przepisane z tego rekordu, z polskimi i innymi znakami diakrytycznymi w nazwiskach. Bez DOI tylko preprinty (`eprinttype = {arxiv}`, `eprint`) i materiały bez DOI (`url`). Pole `url` tylko wtedy, gdy nie ma DOI.
- Rok to rok tomu lub wydania, a nie publikacji online (*early access*).
- Opis cudzej pracy w tekście musi się zgadzać z jej treścią (co najmniej streszczeniem, a liczby i wnioski z pełnym tekstem). Nowe źródło dodaje się dopiero po akceptacji przez autora rozdziału.
- Klucz: `<nazwisko pierwszego autora><rok><słowo z tytułu>`, np. `bohacek2022spoter`.

## Tekst i odwołania
- Etykiety z prefiksem: `sec:`, `fig:`, `tab:`; unikalne w całej pracy (duplikaty widać w logu jako `multiply defined`).
- Odwołania z twardą spacją: `rysunek~\ref{...}`, `tabela~\ref{...}`, `podrozdział~\ref{...}`.
- Nazwy z kodu w `\texttt` z `\_`; ścieżki z `\allowbreak` po `/`.
- Opisuj stan kodu na gałęzi głównej; przed opisem funkcji sprawdź ją w kodzie i w dokumentacji `docs/site/`. Ograniczenia i dalsze prace wszystkich części trafiają do rozdziału „Podsumowanie” (`08_conclusions_pl.tex`), nie do rozdziałów opisowych.
- Brakującą treść oznaczaj `\todo[inline]{DO UZUPEŁNIENIA: …}` (pakiet `todonotes`): co trzeba napisać i, jeśli dotyczy, który punkt formularza tematu pracy to pokrywa. Przed oddaniem w pracy nie może zostać żaden `\todo`.
