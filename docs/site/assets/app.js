// Wspólne zachowanie stron dokumentacji: nawigacja z listy stron, motyw, menu mobilne,
// przycisk kopiowania przy blokach kodu. Treść stron jest w HTML, nie tutaj.
import { sections } from "./pages.js";

const THEME_KEY = "arch-theme"; // ten sam klucz co strony architektury

function renderNav() {
  const nav = document.querySelector("#sidebar nav");
  const current = document.body.dataset.page;
  let number = 0;
  for (const section of sections) {
    const label = document.createElement("p");
    label.className = "nav-label";
    label.textContent = section.label;
    nav.append(label);
    for (const page of section.pages) {
      number += 1;
      const link = document.createElement("a");
      link.href = page.href;
      const index = document.createElement("span");
      index.textContent = String(number).padStart(2, "0");
      link.append(index, page.title);
      if (page.href === `${current}.html`) link.setAttribute("aria-current", "page");
      nav.append(link);
    }
  }
}

function setTheme(theme) {
  if (theme === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.dataset.theme = theme;
  document.querySelector(".theme-toggle").textContent = `Motyw: ${theme}`;
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // brak dostępu do storage: motyw działa do przeładowania
  }
}

function setupTheme() {
  let saved = "auto";
  try {
    saved = localStorage.getItem(THEME_KEY) || "auto";
  } catch {
    // jak wyżej
  }
  setTheme(saved);
  const order = ["auto", "light", "dark"];
  document.querySelector(".theme-toggle").addEventListener("click", () => {
    const current = document.documentElement.dataset.theme || "auto";
    setTheme(order[(order.indexOf(current) + 1) % order.length]);
  });
}

function setupMenu() {
  const menu = document.querySelector(".menu-toggle");
  menu.addEventListener("click", () => {
    const open = menu.getAttribute("aria-expanded") !== "true";
    menu.setAttribute("aria-expanded", String(open));
    document.querySelector("#sidebar").classList.toggle("open", open);
  });
}

function setupCopy() {
  for (const block of document.querySelectorAll("pre")) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy";
    button.textContent = "Kopiuj";
    button.setAttribute("aria-label", "Kopiuj blok kodu");
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(block.querySelector("code").textContent);
        button.textContent = "Skopiowano";
      } catch {
        button.textContent = "Zaznacz ręcznie";
      }
      setTimeout(() => (button.textContent = "Kopiuj"), 1500);
    });
    block.append(button);
  }
}

renderNav();
setupTheme();
setupMenu();
setupCopy();
