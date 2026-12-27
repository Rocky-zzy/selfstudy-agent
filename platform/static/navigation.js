(() => {
  "use strict";
  const header = document.querySelector(".site-nav");
  const links = header?.querySelector(".nav-links");
  const more = links?.querySelector(".nav-more");
  if (!more) return;
  const destinations = more.querySelector(".nav-destinations");
  const primary = [...links.querySelectorAll(":scope > a")];
  const narrow = matchMedia("(max-width: 960px)");
  function layout() {
    const compact = narrow.matches || document.body.classList.contains("pg-work");
    header.classList.toggle("nav-compact", compact);
    for (const link of primary) {
      if (compact) destinations.append(link);
      else links.insertBefore(link, more);
    }
    more.open = false;
  }
  layout();
  narrow.addEventListener("change", layout);
  const menus = [...header.querySelectorAll("details[data-disclosure]")];
  const closeOutside = node => {
    for (const menu of menus) if (menu.open && !menu.contains(node)) menu.open = false;
  };
  document.addEventListener("click", e => {
    closeOutside(e.target);
    if (e.target.closest(".nav-drawer a")) more.open = false;
  });
  document.addEventListener("focusin", e => closeOutside(e.target));
  header.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    const menu = menus.find(m => m.open);
    if (!menu) return;
    menu.open = false;
    menu.querySelector("summary").focus();
    e.preventDefault();
  });
})();
