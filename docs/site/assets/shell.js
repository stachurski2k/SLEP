// Szkielet stron dokumentacji: topbar z przełącznikiem aplikacji, panel boczny z listy stron
// (pages.js) i przyciski kopiowania kodu. Strona zawiera tylko swoją treść w elemencie
// id="content" (<main> na zwykłych stronach, <div> na diagramach architektury).
// Atrybuty <body>: data-page (ścieżka strony bez .html) i data-root ("" albo "../").
import { apps, appUrl } from "./apps.js";
import { sections } from "./pages.js";

const CURRENT_APP = "docs";
const body = document.body;
const root = body.dataset.root ?? "";
const current = body.dataset.page;

function element(tag, attributes = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "text") node.textContent = value;
    else node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

function appSwitcher() {
  const menuId = "app-switcher-menu";
  const button = element(
    "button",
    {
      type: "button",
      class: "switcher-button",
      "aria-haspopup": "true",
      "aria-expanded": "false",
      "aria-controls": menuId,
      "aria-label": "Przełącz aplikację SLEP",
    },
    [
      element("span", { class: "app-tile", "aria-hidden": "true", text: apps.find((a) => a.id === CURRENT_APP).letter }),
      element("span", { class: "chevron", "aria-hidden": "true", text: "▾" }),
    ],
  );
  const menu = element("div", { class: "switcher-menu", id: menuId, hidden: "" }, [
    element("p", { class: "eyebrow", text: "Aplikacje SLEP" }),
    ...apps.map((app) => {
      const url = appUrl(app);
      const link = element("a", { href: app.id === CURRENT_APP ? `${root}index.html` : url }, [
        element("span", { class: "app-tile small", "aria-hidden": "true", text: app.letter }),
        element("span", {}, [
          element("span", { class: "app-name", text: app.name }),
          element("span", { class: "app-url", text: url.replace(/\/$/, "") }),
        ]),
      ]);
      if (app.id === CURRENT_APP) link.setAttribute("aria-current", "true");
      return link;
    }),
  ]);
  const wrapper = element("div", { class: "switcher" }, [button, menu]);

  const setOpen = (open) => {
    menu.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  };
  button.addEventListener("click", () => setOpen(menu.hidden));
  document.addEventListener("click", (event) => {
    if (!wrapper.contains(event.target)) setOpen(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !menu.hidden) {
      setOpen(false);
      button.focus();
    }
  });
  return wrapper;
}

function topbar() {
  return element("div", { class: "topbar", role: "banner" }, [
    element("div", { class: "brand" }, [
      appSwitcher(),
      element("div", { style: "min-width:0" }, [
        element("p", { class: "eyebrow", text: "SLEP" }),
        element("p", { class: "brand-title", text: "Dokumentacja" }),
      ]),
    ]),
    element("div", { class: "topbar-actions" }, [
      element("a", { class: "ghost-button", href: `${root}architecture/index.html`, text: "Architektura" }),
    ]),
  ]);
}

function sidebar() {
  const nav = element("nav", { "aria-label": "Strony dokumentacji" });
  for (const section of sections) {
    nav.append(element("p", { class: "nav-group", text: section.label }));
    for (const page of section.pages) {
      const link = element("a", { class: "nav-item", href: `${root}${page.href}` }, [
        element("span", { class: "nav-icon", "aria-hidden": "true", text: page.icon }),
        page.title,
      ]);
      if (page.href === `${current}.html`) link.setAttribute("aria-current", "page");
      nav.append(link);
    }
  }
  return element("aside", { class: "sidebar" }, [nav]);
}

function copyButtons() {
  for (const block of document.querySelectorAll("pre")) {
    const button = element("button", { type: "button", class: "copy", "aria-label": "Kopiuj blok kodu", text: "Kopiuj" });
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(block.querySelector("code").textContent);
        button.textContent = "Skopiowano";
      } catch {
        // schowek działa tylko w bezpiecznym kontekście (https albo localhost)
        button.textContent = "Zaznacz ręcznie";
      }
      setTimeout(() => (button.textContent = "Kopiuj"), 1500);
    });
    block.append(button);
  }
}

const content = document.getElementById("content");
body.prepend(element("a", { class: "skip", href: "#content", text: "Przejdź do treści" }), topbar());
if (content) {
  const layout = element("div", { class: "docs-layout" });
  content.replaceWith(layout);
  layout.append(sidebar(), content);
  // Diagramy dopasowują się do szerokości przy zmianie rozmiaru; panel boczny ją właśnie zmienił.
  window.dispatchEvent(new Event("resize"));
}
copyButtons();

// Linki do aplikacji w treści (<a data-app="...">, <span data-app-url="...">) z adresu tej strony.
for (const node of document.querySelectorAll("[data-app], [data-app-url]")) {
  const app = apps.find((item) => item.id === (node.dataset.app ?? node.dataset.appUrl));
  if (!app) continue;
  const url = appUrl(app);
  if (node.dataset.app) node.setAttribute("href", url);
  else node.textContent = url.replace(/\/$/, "");
}
