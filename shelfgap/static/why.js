"use strict";
// Why Shelfgap does some things the way it does. The README has the same text, and a test compares them.
const WHY = {
  codes: ["Short names in front of playlists", "Plex shows playlists as a grid of posters and cuts off long names, so a long folder name in front would hide the part that tells them apart. Plex has no folders for playlists either, so your folders are in Shelfgap only. In Plex, a short name such as CC keeps the playlists of a folder next to each other when they are sorted by name."],
  kept: ["Lists that stay in Shelfgap", "Every playlist in Plex shows up in the same grid, so hundreds of them make it hard to find the ones you use. Shelfgap keeps every list you import, in folders, and you choose which ones go to Plex. They still count in the combined ranking, and you can send one to Plex later."],
  years: ["The year in file and folder names", "Many movies and shows share a title. Plex goes by the name of the file or folder to find out which one you have, and the year settles it. It also helps if Plex ever has to read your library anew."],
  worth: ["Worth fixing and Only style", "Worth fixing has names that Plex can get wrong, such as one without a year. Only style has names that Plex reads fine and that only look different from its guide. Renaming those is a matter of taste, so nothing is ticked for you."],
  renaming: ["Renaming is off until you turn it on", "Shelfgap itself can only read your drives, so a mistake in it can't harm your files. Renaming needs permission to change them, so it is a separate add-on that you turn on yourself. It never deletes or overwrites a movie or episode, shows every new name first, and can put the old ones back."],
};
/** "Why?" next to a choice, which opens the reason right there. */
const why = (id, ask = "Why?") => h("details", { className: "why" }, h("summary", {}, ask), h("p", {}, WHY[id][1]));
function showWhy() {
  S.view = { name: "why" }; S.target = null; document.body.classList.remove("show-side"); drawSide();
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "Why it works this way"), h("p", { className: "soft" }, "The reasons behind some choices in Shelfgap."))),
    h("div", { className: "scroll drive-page credits" }, Object.values(WHY).map(([title, text]) => h("section", { className: "card" }, h("h2", {}, title), h("p", {}, text)))));
}
