"use strict";
// Loaded before the page is drawn, so a dark page never flashes white. Remembered in this browser.
const nightfall = matchMedia("(prefers-color-scheme: dark)");
function theme() { return localStorage.getItem("theme") || "auto"; }
function applyTheme() {
  document.documentElement.dataset.theme = theme() === "auto" ? (nightfall.matches ? "dark" : "light") : theme();
}
applyTheme();
nightfall.addEventListener("change", applyTheme);
