// Aplikacje SLEP w przełączniku (kafelek w lewym górnym rogu). Ta sama lista jest w
// src/data-collection-frontend/src/ui/AppSwitcher.tsx i
// src/language-learning-frontend/src/components/layout/AppSwitcher.tsx: zmieniaj ją we
// wszystkich trzech miejscach. Adres powstaje z nazwy hosta, pod którą otwarto stronę.
export const apps = [
  { id: "data-collection", name: "Data collector", letter: "D", protocol: "https", port: 3444 },
  { id: "language-learning", name: "Sign language learning", letter: "S", protocol: "https", port: 3443 },
  { id: "docs", name: "Dokumentacja", letter: "?", protocol: "http", port: 8088 },
];

export function appUrl(app, hostname = window.location.hostname) {
  return `${app.protocol}://${hostname}:${app.port}/`;
}
