// Jedyna lista stron dokumentacji: z niej powstaje panel boczny, a scripts/check-docs.py
// sprawdza, że każda strona istnieje. Nową stronę dopisz tutaj (icon to jeden znak).
export const sections = [
  {
    label: "Projekt",
    pages: [
      { href: "index.html", title: "Intro", icon: "▶" },
      { href: "overview.html", title: "Wprowadzenie", icon: "▣" },
      { href: "install.html", title: "Instalacja i Docker", icon: "⚙" },
      { href: "database.html", title: "Baza danych", icon: "▤" },
      { href: "style-guide.html", title: "Styl interfejsu", icon: "◐" },
    ],
  },
  {
    label: "Zbieranie danych",
    pages: [
      { href: "data-collection.html", title: "Data-collection", icon: "◫" },
      { href: "dc-user-guide.html", title: "Instrukcja użytkownika", icon: "☰" },
    ],
  },
  {
    label: "Nauka języka",
    pages: [
      { href: "language-learning.html", title: "Language-learning", icon: "◉" },
      { href: "model-service.html", title: "Model-service", icon: "◈" },
    ],
  },
  {
    label: "Architektura",
    pages: [
      { href: "architecture/index.html", title: "Przegląd", icon: "◇" },
      { href: "architecture/data-collection.html", title: "Diagram data-collection", icon: "⬡" },
      { href: "architecture/language-learning.html", title: "Diagram language-learning", icon: "⬡" },
    ],
  },
];
