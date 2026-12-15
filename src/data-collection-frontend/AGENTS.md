# Frontend data-collection

Obowiązują też zasady z głównego `AGENTS.md` (wspólny wygląd, przełącznik aplikacji, Tailwind, `toast.error`). Zmiany widoczne dla użytkownika opisuj w `docs/site/data-collection.html` i `docs/site/dc-user-guide.html`.

- Wejście aplikacji: `src/App.tsx` (topbar, panel boczny, treść); logowanie i sesja: `src/AuthProvider.tsx`, `src/auth.ts` (tokeny w `localStorage` pod `slep-dc-session`).
- Nawigacja przez React Router; definicje ścieżek i pozycje panelu bocznego w `src/routes.ts`.
- Typy i funkcje API w `src/actions.ts`, dopóki projekt nie potrzebuje osobnej warstwy klienta API. Wywołania idą względnie pod `/api` (nginx w kontenerze, proxy Vite w dev).
- Powtarzające się zestawy klas trzymaj w `src/ui/classes.ts`. Część kolorów jest wpisana wprost (`text-[#738099]`); przy zmianach przechodź na wzór LL opisany w `docs/site/style-guide.html`.
- Przed oddaniem zmian: `npm run lint` i `npm run build` (na PowerShellu `npm.cmd`).
