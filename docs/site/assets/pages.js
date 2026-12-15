// Jedyna lista stron dokumentacji: z niej powstaje nawigacja, a scripts/check-docs.py
// sprawdza, że każda strona istnieje. Nową stronę dopisz tutaj.
export const sections = [
  {
    label: "Projekt",
    pages: [
      { href: "index.html", title: "Wprowadzenie" },
      { href: "install.html", title: "Instalacja i Docker" },
      { href: "database.html", title: "Baza danych" },
    ],
  },
  {
    label: "Zbieranie danych",
    pages: [
      { href: "data-collection.html", title: "Data-collection" },
      { href: "dc-user-guide.html", title: "Instrukcja użytkownika" },
    ],
  },
  {
    label: "Nauka języka",
    pages: [
      { href: "language-learning.html", title: "Language-learning" },
      { href: "model-service.html", title: "Model-service" },
    ],
  },
  {
    label: "Architektura",
    pages: [
      { href: "architecture/index.html", title: "Przegląd" },
      { href: "architecture/data-collection.html", title: "Diagram data-collection" },
      { href: "architecture/language-learning.html", title: "Diagram language-learning" },
    ],
  },
];
