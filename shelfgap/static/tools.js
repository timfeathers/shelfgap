"use strict";
// The menu behind the Settings button at the bottom of the side panel.
function setUpSettings() {
  const menu = $("settings-menu"), button = $("settings");
  button.prepend(icon("sliders"));
  const entries = [["cleanup", "Free up space", showCleanup], ["records", "Library record", showRecords], ["mistakes", "Titles to fix", showMistakes], ["naming", "File names", showNaming], ["twins", "Duplicate lists", showTwins], ["password", "Password", showPassword], ["why", "Why it works this way", showWhy], ["credits", "About and credits", showCredits]].map(([name, text, go]) =>
    h("button", { className: "drive", "data-tool": name, onclick: () => { menu.hidePopover(); go(); } }, text));
  menu.prepend(...entries.slice(0, 5)); menu.append(...entries.slice(5));
  menu.onbeforetoggle = () => { const at = button.getBoundingClientRect(); menu.style.left = `${at.left + 8}px`; menu.style.bottom = `${innerHeight - at.top + 4}px`; };
}
async function toolPage(name, url, draw) {
  const view = { name };
  S.view = view; S.target = null; document.body.classList.remove("show-side"); drawSide(); loadDrives();
  $("main").replaceChildren(h("div", { className: "empty soft" }, "Loading…"));
  await attempt(async () => { const d = await api(url); if (S.view === view) await draw(d); });
}

// --- free up space -----------------------------------------------------------
const C = { tab: "extra", kind: "", q: "", picked: new Set() };
const showCleanup = () => { C.picked.clear(); return toolPage("cleanup", "/api/cleanup", drawCleanup); };
const quality = (r) => (r ? sharp(r) : "unknown quality");
function drawCleanup(d) {
  const by = new Map(d.titles.map((t) => [t.key, t])), rows = [];
  for (const t of d.titles) {
    const i = S.byKey.get(t.key);
    if (!i) continue;
    const show = i.type === "show";
    if (t.spare > 0) rows.push({ tab: "extra", i, frees: t.spare, about: show ? `${plural(t.extra, "episode")} with more than one version` : `${t.versions.length} versions: ${t.versions.map(([size, r]) => `${quality(r)} ${bytes(size)}`).join(", ")}` });
    if (i.watched) rows.push({ tab: "watched", i, frees: t.size, about: show ? `All ${plural(t.entries, "episode")} watched` : `Watched · ${quality(i.resolution)}` });
    if (t.low) rows.push({ tab: "low", i, frees: t.size, about: show ? `${t.low.toLocaleString()} of ${plural(t.entries, "episode")} below 720p` : quality(i.resolution) });
  }
  // The largest copy comes first and is the one to keep.
  for (const [best, ...others] of d.twins) for (const key of others) {
    const i = S.byKey.get(key), other = S.byKey.get(best), where = (x) => S.sections.find((s) => s.id === x.section)?.title;
    if (i && other) rows.push({ tab: "extra", i, frees: by.get(key).size, about: `${where(i)}, ${quality(i.resolution)} ${bytes(by.get(key).size)}. Also in ${where(other)}, ${quality(other.resolution)} ${bytes(by.get(best).size)}` });
  }
  const tabs = h("div", { className: "tabs" }), note = h("p", { className: "soft" }), foot = h("div", { className: "bar picked" });
  const TABS = { extra: ["Extra copies", "Titles you have more than once. The amount is what you'd get back by keeping only the largest copy of each."],
    watched: ["Watched", "Everything you have already watched, largest first. Shows count once every episode is watched."],
    low: ["Low quality", "Titles below 720p. These are ones to replace with a better copy, so they won't give you space back."] };
  const all = (tab) => rows.filter((r) => r.tab === tab), id = (r) => `${r.tab}:${r.i.key}`, sum = (list) => bytes(list.reduce((n, r) => n + r.frees, 0));
  const visible = () => { const q = fold(C.q); return all(C.tab).filter((r) => (!C.kind || r.i.type === C.kind) && r.i.find.includes(q)).sort((a, b) => b.frees - a.frees); };
  const table = new Rows((r) => {
    const on = C.picked.has(id(r));
    return h("div", { className: "row" + (on ? " on" : ""), "data-more": r.i.key }, h("label", {}, h("input", { type: "checkbox", checked: on, "aria-label": `Select ${r.i.title}`, "data-f": "c" + id(r), onchange: (e) => { e.target.checked ? C.picked.add(id(r)) : C.picked.delete(id(r)); table.paint(); drawFoot(); } })),
      poster(r.i.key), h("div", { className: "what" }, opener(r.i.key, r.i.title + (r.i.year ? ` (${r.i.year})` : "")), h("div", { className: "s", title: r.about }, (asCards() ? bytes(r.frees) + " · " : "") + r.about)), h("span", { className: "num" }, bytes(r.frees)));
  }, { foot: 0 });
  const empty = h("div", { className: "empty", hidden: true }, h("h1", {}, "Nothing here"), h("p", {}, d.reading ? "Shelfgap is still reading your files from Plex. Come back in a few minutes." : "Nothing in this group."));
  const drawFoot = () => {
    const list = all(C.tab).filter((r) => C.picked.has(id(r)));
    foot.hidden = !list.length;
    foot.replaceChildren(h("strong", { className: "grow" }, `${plural(list.length, "title")} ticked, ${sum(list)}`), h("button", { onclick: () => { for (const r of list) C.picked.delete(id(r)); table.paint(); drawFoot(); } }, "Clear"),
      h("button", { className: "primary", onclick: () => chooseList([...new Map(list.map((r) => [r.i.key, r.i])).values()]) }, "Add to a list"));
  };
  const draw = () => {
    const data = visible();
    tabs.replaceChildren(...Object.entries(TABS).map(([k, [name]]) => h("button", { "aria-pressed": String(C.tab === k), onclick: () => { C.tab = k; draw(); } }, `${name} ${all(k).length.toLocaleString()}`)));
    note.replaceChildren(h("strong", {}, `${plural(data.length, "title")}, ${sum(data)}. `), TABS[C.tab][1]);
    empty.hidden = data.length > 0; table.el.hidden = !data.length;
    table.set(data, 0); drawFoot();
  };
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, icon("drive"), "Free up space"), h("p", { className: "soft" }, "Shelfgap only reports. It never deletes a file: do that in Plex or on the server. Ticking titles adds up their size, and you can put them in a list to work through."))),
    h("div", { className: "bar" }, tabs, h("input", { type: "search", value: C.q, placeholder: "Find a title", "aria-label": "Find a title", oninput: (e) => { C.q = e.target.value; draw(); } }),
      h("select", { "aria-label": "Type", onchange: (e) => { C.kind = e.target.value; draw(); } }, ...[["", "Movies and shows"], ["movie", "Movies"], ["show", "TV shows"]].map(([v, t]) => h("option", { value: v, selected: C.kind === v }, t))), viewBar(() => table)),
    h("div", { className: "bar tools" }, note), table.el, empty, foot);
  draw();
}

// --- credits -------------------------------------------------------------------
// One of the logos TMDB approves, from its own site, so it is always theirs and never changed.
const TMDB_LOGO = "https://www.themoviedb.org/assets/v4/logos/v2/blue_short-8e7b30f73a4020692ccca9c88bafe5dcb6f8a62a4c6bc55cd9ba82bb2cd95f6c.svg";
// TVmaze lets anyone use its icon. JustWatch only speaks of its partners, and Plex asks for a license notice, so those two stay text.
const TVMAZE_ICON = "https://static.tvmaze.com/images/favico/mstile-144x144.png";
function showCredits() {
  S.view = { name: "credits" }; S.target = null; document.body.classList.remove("show-side"); drawSide();
  const link = (url, text) => h("a", { href: url, target: "_blank", rel: "noopener" }, text), card = (name, ...kids) => h("section", { className: "card" }, h("h2", {}, name), ...kids);
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "About Shelfgap"), h("p", { className: "soft" }, `Version ${$("settings").dataset.version}. Free and open source under the MIT license, on `, link("https://github.com/timfeathers/shelfgap", "GitHub"), "."))),
    h("div", { className: "scroll drive-page credits" }, h("p", {}, "Shelfgap uses information from these sources:"),
      card("TMDB", h("p", {}, h("a", { href: "https://www.themoviedb.org", target: "_blank", rel: "noopener" }, h("img", { src: TMDB_LOGO, alt: "TMDB", width: 130, referrerPolicy: "no-referrer", onerror: (e) => e.target.replaceWith("themoviedb.org") }))), h("p", {}, h("strong", {}, "This product uses the TMDB API but is not endorsed or certified by TMDB.")), h("p", { className: "soft" }, "Details and posters of titles you don't have, movie series, the movies of a person, and TMDB lists.")),
      card("JustWatch", h("p", {}, "Where titles can be streamed, rented or bought is data from ", link("https://www.justwatch.com", "JustWatch"), ", by way of TMDB.")),
      card("TVmaze", h("p", {}, h("a", { href: "https://www.tvmaze.com", target: "_blank", rel: "noopener" }, h("img", { src: TVMAZE_ICON, alt: "TVmaze", width: 56, referrerPolicy: "no-referrer", onerror: (e) => e.target.replaceWith("tvmaze.com") }))), h("p", {}, "Missing and upcoming episodes come from ", link("https://www.tvmaze.com", "TVmaze"), ", under the license ", link("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA 4.0"), ".")),
      card("Plex", h("p", {}, "Everything about your own library comes from your Plex server. Shelfgap is not made by or connected to Plex."))));
}

// --- titles to fix -------------------------------------------------------------
const E = { tab: "", q: "" };
const showMistakes = () => toolPage("mistakes", "/api/mistakes", drawMistakes);
function drawMistakes(d) {
  const TABS = { doubt: ["Maybe the wrong match", "The file or folder says something else than Plex shows. If Plex is right, for example because the title is translated, choose It's right."],
    unmatched: ["Not matched", "Plex doesn't know what these are, so they have no details, cast or rating. Renaming the file to the title and year often helps."],
    poster: ["No poster", "Plex has no picture for these. Refreshing their details in Plex usually finds one, or choose one there."], fine: ["Marked as right", "The ones you said are right."] };
  const all = d.titles.filter((t) => S.byKey.has(t.key)), of = (tab) => all.filter((t) => (tab === "fine" ? t.fine : !t.fine && t[tab])), tabs = h("div", { className: "tabs" }), note = h("p", { className: "soft" });
  if (!E.tab || (E.tab !== "fine" && !of(E.tab).length)) E.tab = ["doubt", "unmatched", "poster"].find((k) => of(k).length) || "doubt";
  const visible = () => of(E.tab).filter((t) => S.byKey.get(t.key).find.includes(fold(E.q)) || fold(t.doubt?.file || "").includes(fold(E.q))).sort((a, b) => !!b.doubt?.far - !!a.doubt?.far || byName.compare(S.byKey.get(a.key).title, S.byKey.get(b.key).title));
  const rows = new Rows((t) => {
    const i = S.byKey.get(t.key), about = t.doubt && E.tab !== "poster" ? `${i.type === "show" ? "The folder" : "The file"} says ${t.doubt.said} (${t.doubt.year})` : [t.unmatched && "not matched", t.poster && "no poster"].filter(Boolean).join(", ").replace(/^./, (c) => c.toUpperCase()), place = S.sections.find((s) => s.id === i.section)?.title;
    return h("div", { className: "row", "data-more": i.key }, poster(i.key), h("div", { className: "what" }, opener(i.key, i.title + (i.year ? ` (${i.year})` : "")), h("div", { className: "s", title: t.doubt?.file || about }, [about, place].filter(Boolean).join(" · "))),
      h("button", { "data-f": "r" + i.key, onclick: () => attempt(async () => { await api("/api/mistakes/fine", "POST", { key: t.key, on: !t.fine }); t.fine = !t.fine; draw(true); toast(t.fine ? `${i.title} is marked as right.` : `${i.title} is back on the list.`); }) }, t.fine ? "Put back" : "It's right"));
  });
  const empty = h("div", { className: "empty", hidden: true }, h("h1", {}, "Nothing here"), h("p", {}, d.reading ? "Shelfgap is still reading your files from Plex. Come back in a few minutes." : "Nothing to fix in this group."));
  const draw = (stay) => {
    const data = visible();
    tabs.replaceChildren(...Object.entries(TABS).map(([k, [name]]) => h("button", { "aria-pressed": String(E.tab === k), onclick: () => { E.tab = k; draw(); } }, `${name} ${of(k).length.toLocaleString()}`)));
    note.textContent = TABS[E.tab][1]; empty.hidden = data.length > 0; rows.el.hidden = !data.length; rows.set(data, stay ? undefined : 0);
  };
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "Titles to fix"), h("p", { className: "soft" }, "Click a title, then Open in Plex. There, the ⋮ menu has Fix Match and Refresh Metadata. This page follows after the next Refresh library."))),
    h("div", { className: "bar" }, tabs, h("input", { type: "search", value: E.q, placeholder: "Find a title or file", "aria-label": "Find a title or file", oninput: (e) => { E.q = e.target.value; draw(); } }), viewBar(() => rows)), h("div", { className: "bar tools" }, note), rows.el, empty);
  draw();
}

// --- file names ----------------------------------------------------------------
const N = { tab: "", q: "", section: "", sort: "title", picked: new Set() };
const showNaming = () => toolPage("naming", "/api/naming", async (d) => {
  const view = S.view; if (d.renaming !== "off" || d.renames) Object.assign(d, await api("/api/rename")); // which batches there are
  if (S.view !== view) return;
  if (N.next) { N.tab = N.next; N.next = ""; }
  drawNaming(d); if (d.now?.running) followRenames();
});
function drawNaming(d) {
  const guide = h("a", { href: "https://support.plex.tv/articles/naming-and-organizing-your-tv-show-files/", target: "_blank", rel: "noopener" }, "Plex's naming guide");
  const head = (...more) => h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "File names"), h("p", { className: "soft" }, "How your files and folders are named, next to how ", guide, " has it. ", d.renaming === "on" ? "It only renames what you choose." : "Shelfgap only shows this.")), ...more);
  if (d.reading) return $("main").replaceChildren(head(), h("div", { className: "empty" }, h("h1", {}, "Still reading"), h("p", {}, "Shelfgap is reading the names of your files and episodes from Plex. Come back in a few minutes. If this stays, press Refresh library.")));
  const TABS = { worth: ["Worth fixing", "Plex can get these wrong, now or when it reads your library anew: the year, the season folder or the S01E01 is missing or says something else, or a show has a folder too many."],
    style: ["Only style", "Plex reads these fine. They are only written in another way than the guide does it, so renaming them only makes them tidier."],
    match: ["Check the match first", "Plex may have taken these for something else, so a new name could be wrong too. Settle them under Titles to fix."],
    renamed: ["Renamed", "What Shelfgap gave another name, the last batch first. Putting a batch back gives its files their old names again."],
    episodes: ["Episodes without a name", d.guide ? "Plex only calls these something like Episode 5, and the episode guide of TVmaze has a name. This changes the name in Plex, not your files." : "This needs the episode guide. Run the check under Episodes first."] };
  const name = (key) => { const i = S.byKey.get(key); return i.title + (i.year && !i.title.includes(`(${i.year})`) ? ` (${i.year})` : ""); };
  const many = S.sections.length > 1, library = (key) => S.sections.findIndex((s) => s.id === S.byKey.get(key).section);
  if (!many || !S.sections.some((s) => String(s.id) === N.section)) N.section = "";
  // Everything here goes by the chosen library: what is shown, the numbers on the tabs, and what gets renamed or filled in.
  const mine = (key) => S.byKey.has(key) && (!N.section || String(S.byKey.get(key).section) === N.section);
  const of = (tab) => (tab === "episodes" ? d.episodes.filter((s) => mine(s.show)) : d.titles.filter((t) => t.state === tab && mine(t.key)));
  const batches = d.batches || [], fixable = () => N.tab === "worth" || N.tab === "style", can = (t) => d.renaming === "on" && fixable() && t.can > 0;
  const size = (tab) => (tab === "renamed" ? batches.length : tab === "episodes" ? of(tab).reduce((n, s) => n + s.episodes.length, 0) : of(tab).length);
  if (!N.tab || !size(N.tab)) N.tab = Object.keys(TABS).find(size) || "worth";
  const visible = () => { const q = fold(N.q); if (N.tab === "renamed") return batches.filter((b) => b.titles.some((t) => fold(t.title).includes(q))); return of(N.tab).filter((t) => S.byKey.get(t.key ?? t.show).find.includes(q) || (t.now && fold(t.now).includes(q))).sort((a, b) => (N.sort === "library" && library(a.key ?? a.show) - library(b.key ?? b.show)) || byName.compare(S.byKey.get(a.key ?? a.show).title, S.byKey.get(b.key ?? b.show).title)); };
  // Names that are surely right are chosen from the start. The others wait for you.
  for (const s of d.episodes) s.use ??= s.episodes.every((e) => e.sure);
  const cap = (x) => x.replace(/^./, (c) => c.toUpperCase());
  const rows = new Rows((t) => {
    if (N.tab === "episodes") {
      const doubt = t.episodes.filter((e) => !e.sure).length, some = t.episodes.slice(0, 3).map((e) => `S${e.season}E${e.number} ${e.new}`).join(", ");
      return h("div", { className: "row" + (t.use ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: t.use, "aria-label": `Fill in ${name(t.show)}`, "data-f": "c" + t.show, onchange: (e) => { t.use = e.target.checked; rows.paint(); sync(); } })), poster(t.show),
        h("div", { className: "what" }, h("div", { className: "t" }, name(t.show)), h("div", { className: "s", title: some }, `${many && S.sections[library(t.show)] ? `${S.sections[library(t.show)].title} · ` : ""}${plural(t.episodes.length, "episode")}${doubt ? `, ${doubt.toLocaleString()} to look at first` : ""} · ${some}${t.episodes.length > 3 ? "…" : ""}`)),
        h("button", { "data-f": "n" + t.show, onclick: () => showNew(t) }, "Look"));
    }
    if (N.tab === "renamed") return batchRow(t);
    if (!S.byKey.has(t.key)) return h("div", { className: "row" }); // it has another key now, and the page is about to be drawn again
    return h("div", { className: "row" + (can(t) && N.picked.has(t.key) ? " on" : ""), "data-more": t.key }, d.renaming === "on" && fixable() && h("label", {}, h("input", { type: "checkbox", disabled: !t.can, checked: N.picked.has(t.key), title: t.can ? "" : "Plex shows another number than the file. Fix that by hand.", "aria-label": `Rename ${name(t.key)}`, "data-f": "p" + t.key, onchange: (e) => { e.target.checked ? N.picked.add(t.key) : N.picked.delete(t.key); rows.paint(); sync(); } })), poster(t.key), h("div", { className: "what" }, opener(t.key, name(t.key)),
      h("div", { className: "s", title: t.now }, [many && S.sections[library(t.key)]?.title, cap(t.why.join(", ")), t.state !== "match" && (S.byKey.get(t.key).type === "show" ? `${t.off.toLocaleString()} of ${plural(t.files, "file")}` : t.want)].filter(Boolean).join(" · "))),
      t.state !== "match" && h("button", { "data-f": "n" + t.key, onclick: () => showNames(t) }, "Names"));
  });
  const listed = (title, lines, note) => dialog(h("div", { className: "stack" }, h("h2", {}, title), note && h("p", { className: "soft" }, note), h("div", { className: "choices" }, ...lines), h("div", { className: "buttons" }, h("button", { onclick: closeDialog }, "Close")))).classList.add("more");
  const showNames = (t) => attempt(async () => {
    const r = (await api("/api/naming/" + t.key)).rows;
    listed(name(t.key), r.slice(0, 300).map((x) => h("div", { className: "pair" }, h("div", { className: "soft" }, x.now), h("div", {}, x.want), h("div", { className: "soft small-print" }, cap(x.why.join(", "))))), r.length > 300 ? `The first 300 of ${r.length.toLocaleString()} files.` : "The name it has, and below it the name by the guide.");
  });
  const showNew = (t) => listed(name(t.show), t.episodes.map((e) => h("div", { className: "pair" }, h("div", { className: "soft" }, `S${e.season}E${e.number} ${e.old || "no name"}`), h("div", {}, e.new), !e.sure && h("div", { className: "warn" }, "The guide may count these differently. Compare one before you fill them in."))));
  const STATES = { running: "Busy", stopped: "Not finished", done: "Done", undone: "Put back", failed: "Nothing renamed" };
  const batchRow = (b) => {
    const bad = b.titles.filter((t) => t.error), files = b.titles.reduce((n, t) => n + t.files, 0), names = b.titles.map((t) => t.title).join(", ");
    return h("div", { className: "row" }, h("div", { className: "what" }, h("div", { className: "t", title: names }, names),
      h("div", { className: "s" }, [new Date(b.at * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }), STATES[b.state], plural(files, "file"), bad.length && `${plural(bad.length, "title")} with a problem`].filter(Boolean).join(" · "))),
    h("button", { "data-f": "l" + b.id, onclick: () => listed("What happened", b.titles.map((t) => h("div", { className: "pair" }, h("div", {}, t.title), h("div", { className: t.error ? "warn" : "soft" }, t.error || { done: "Renamed", undone: "Has its old names again", failed: "Not renamed", moved: "Renamed, but Plex isn't done", back: "Put back, but Plex isn't done", todo: "Not started" }[t.state])))) }, "Look"),
    b.state === "stopped" && d.renaming === "on" && h("button", { "data-f": "f" + b.id, onclick: () => settle(b, "finish") }, "Finish"),
    b.titles.some((t) => ["done", "moved"].includes(t.state)) && d.renaming === "on" && h("button", { "data-f": "u" + b.id, onclick: () => settle(b, "undo") }, "Put back"));
  };
  const settle = (b, what) => attempt(async () => {
    const n = b.titles.filter((t) => ["done", "moved"].includes(t.state)).length;
    if (what === "undo" && !(await ask("Put the old names back?", `${plural(n, "title")} will have the file names from before this batch.`, `Put back ${plural(n, "title")}`))) return;
    await api(`/api/rename/${b.id}/${what}`, "POST", {}); followRenames();
  });
  const preview = () => attempt(async () => {
    const keys = pickedNow(), how = { quality: kept("rename-quality", true), note: kept("rename-note", false) };
    const choice = (field, text, more) => h("label", { className: "check" }, h("input", { type: "checkbox", checked: how[field], onchange: (e) => { localStorage.setItem("rename-" + field, JSON.stringify(e.target.checked)); preview(); } }), h("span", {}, text, " ", h("span", { className: "soft" }, more)));
    const p = (await api("/api/rename/plan", "POST", { keys, ...how }, "Working out the new names…")).titles, good = p.filter((t) => !t.error), files = good.reduce((n, t) => n + t.files.length, 0);
    dialog(h("div", { className: "stack" }, h("h2", {}, `Rename ${plural(files, "file")} of ${plural(good.length, "title")}?`),
      h("p", { className: "soft" }, "Subtitles and pictures that belong to them go along. You can put a batch back under Renamed. Other programs that use these files, such as a torrent program, won't find them under the new names."),
      h("div", { className: "stack" }, choice("quality", "Keep the quality in the names.", "Only what the old name says, such as [1080p BluRay]."), choice("note", "Leave a text file with the old names.", "Each folder gets Old names.txt. Putting the batch back takes it away again.")),
      h("div", { className: "choices" }, ...p.map((t) => h("section", {}, h("h3", {}, t.title), t.error && h("p", { className: "warn" }, `This one is skipped. ${t.error}`),
        ...t.files.slice(0, 100).map(([a, b]) => h("div", { className: "pair" }, h("div", { className: "soft" }, a), h("div", {}, b))), t.files.length > 100 && h("p", { className: "soft" }, `And ${plural(t.files.length - 100, "file")} more.`),
        ...t.left.map((f) => h("p", { className: "soft" }, `Some other files stay in ${f}.`))))),
      h("div", { className: "buttons" }, h("button", { onclick: closeDialog }, "Cancel"), h("button", { className: "primary", disabled: !good.length, onclick: () => attempt(async () => { await api("/api/rename", "POST", { keys: good.map((t) => t.key), ...how }); N.picked.clear(); closeDialog(); followRenames(); }) }, `Rename ${plural(good.length, "title")}`)))).classList.add("more");
  });
  const how = () => listed("Turn on renaming", [h("p", {}, d.renaming === "read" ? "The add-on for renaming is on, but it can only read your drives. Check that they aren't mounted read-only." : "Shelfgap itself can only read your drives. Renaming needs a small add-on that is allowed to change names there. It can't delete or overwrite your files."), why("renaming"),
    d.renaming === "off" && h("p", {}, "On your server, open the file .env in Shelfgap's folder. Add rename to the line COMPOSE_PROFILES, for example:"), d.renaming === "off" && h("pre", {}, "COMPOSE_PROFILES=health,rename"), d.renaming === "off" && h("p", {}, "Then run this there, and reload this page:"), d.renaming === "off" && h("pre", {}, "docker compose up -d")].filter(Boolean));
  const most = () => d.most[N.tab], pickedNow = () => of(N.tab).filter((t) => t.can && N.picked.has(t.key)).map((t) => t.key);
  const tabs = h("div", { className: "tabs" }), note = h("p", { className: "soft" }), reasons = h("div", { className: "reasons" }), foot = h("div", { className: "bar picked" });
  const empty = h("div", { className: "empty" }, h("h1", {}, "Nothing here"), h("p", {}, "Nothing in this group."));
  const go = h("button", { className: "primary", onclick: () => fill() }), undo = d.named > 0 && h("button", { onclick: () => unfill() }, `Put ${plural(d.named, "old name")} back`);
  const chosen = () => of("episodes").filter((s) => s.use).flatMap((s) => s.episodes.map((e) => e.key));
  const look = h("button", { className: "primary", onclick: preview }), turnOn = h("button", { onclick: how }, "How to turn on renaming");
  const sync = () => {
    if (fixable()) {
      const n = pickedNow().length, shown = visible().filter((t) => t.can);
      look.textContent = n > most() ? `Choose up to ${most()} at a time` : `Preview ${plural(n, "title")}`; look.disabled = !n || n > most();
      all.textContent = shown.length > most() ? `Select the first ${most()}` : "Select all"; all.disabled = !shown.length; none.disabled = !n;
      return;
    }
    all.textContent = "Select all"; const n = chosen().length; go.textContent = `Fill in ${plural(n, "name")} in Plex`; go.disabled = !n;
    const shown = N.tab === "episodes" ? visible() : [];
    all.disabled = shown.every((s) => s.use); none.disabled = !shown.some((s) => s.use);
  };
  // Only the shows in sight, so a search narrows it.
  const mark = (use) => { if (fixable()) { N.picked.clear(); if (use) for (const t of visible().filter((x) => x.can).slice(0, most())) N.picked.add(t.key); } else for (const s of visible()) s.use = use; rows.paint(); sync(); };
  const all = h("button", { onclick: () => mark(true) }, "Select all"), none = h("button", { onclick: () => mark(false) }, "Select none");
  const fill = async () => {
    const keys = chosen(), doubt = of("episodes").filter((s) => s.use).flatMap((s) => s.episodes).filter((e) => !e.sure).length;
    if (!(await ask(`Fill in ${plural(keys.length, "name")}?`, `This changes the names in Plex, not your files. Plex keeps them when it refreshes. You can put the old names back here.${doubt ? ` For ${doubt.toLocaleString()} of them the guide may count differently, so look at those first.` : ""}`, `Fill in ${plural(keys.length, "name")}`))) return;
    await attempt(async () => {
      const stop = busy(`Filling in ${plural(keys.length, "name")}…`); let done = 0;
      try { for (let n = 0; n < keys.length; n += 50) done += (await api("/api/naming/episodes", "POST", { keys: keys.slice(n, n + 50) }, false)).done; } finally { stop(); if (S.view.name === "naming") await showNaming(); }
      toast(`Filled in ${plural(done, "name")}.`);
    });
  };
  const unfill = () => attempt(async () => { const r = await api("/api/naming/undo", "POST", {}, "Putting the old names back…"); await showNaming(); toast(`Put ${plural(r.done, "old name")} back.`); });
  const pick = (field, label, options) => h("select", { "aria-label": label, onchange: (e) => { N[field] = e.target.value; draw(); } }, ...options.map(([v, text]) => h("option", { value: v, selected: v === N[field] }, text)));
  const picks = many ? [pick("section", "Library", [["", "All libraries"], ...S.sections.map((s) => [String(s.id), s.title])]), pick("sort", "Sort by", [["title", "Sort by title"], ["library", "Sort by library"]])] : [];
  const draw = () => {
    const data = visible();
    tabs.replaceChildren(...Object.entries(TABS).filter(([k]) => k !== "renamed" || batches.length).map(([k, [text]]) => h("button", { "aria-pressed": String(N.tab === k), onclick: () => { N.tab = k; draw(); } }, `${text} ${size(k).toLocaleString()}`)));
    for (const s of picks) s.hidden = N.tab === "renamed"; // a batch can hold titles from several libraries
    note.replaceChildren(TABS[N.tab][1]); reasons.replaceChildren(...(N.tab === "worth" ? [why("years", "Why the year?"), why("worth", "Why two groups?")] : N.tab === "style" ? [why("worth", "Why two groups?")] : [])); empty.hidden = data.length > 0; rows.el.hidden = !data.length; foot.hidden = !(N.tab === "episodes" ? data.length || undo : fixable() && size(N.tab));
    const on = d.renaming === "on"; foot.replaceChildren(...(fixable() ? (on ? [all, none, h("span", { className: "grow" }), look] : [h("span", { className: "grow" }), turnOn]) : [all, none, undo, h("span", { className: "grow" }), go]).filter(Boolean));
    rows.set(data, 0); sync();
  };
  $("main").replaceChildren(head(), h("div", { className: "bar" }, tabs, h("input", { type: "search", value: N.q, placeholder: "Find a title or file", "aria-label": "Find a title or file", oninput: (e) => { N.q = e.target.value; draw(); } }), ...picks, viewBar(() => rows)), h("div", { className: "bar tools" }, h("div", {}, note, reasons)), rows.el, empty, foot);
  draw();
}

/** Shows how far a batch is, until it's done. */
let following = false;
async function followRenames() {
  if (following) return;
  following = true;
  const stop = busy(""), told = [...busyNow].at(-1);
  try {
    for (;;) {
      const { now, batches } = await api("/api/rename", "GET", undefined, false);
      if (!now.running) {
        const last = batches[0], bad = now.error || batches[0]?.titles.find((t) => t.error)?.error;
        await loadLibrary(); await loadLists();
        N.next = "renamed"; if (S.view.name === "naming") await showNaming();
        toast(now.error || (bad ? `Done, with a problem: ${bad}` : last?.state === "undone" ? "Done. The old names are back." : "Done. Plex has the new names."));
        return;
      }
      told.say = `${now.say}${now.total ? ` ${now.done} of ${now.total}` : ""}`;
      await new Promise((ok) => { setTimeout(ok, 1000); });
    }
  } catch (e) { toast(e.message); } finally { stop(); following = false; }
}

// --- library record ----------------------------------------------------------
const showRecords = () => toolPage("records", "/api/records", drawRecords);
const recordDay = (r) => new Date(r.made * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
function drawRecords(d) {
  const make = h("button", { className: "primary", disabled: d.reading, onclick: () => attempt(async () => { make.disabled = true; make.textContent = "Saving…"; try { await api("/api/records", "POST", {}); toast("Saved a new record."); } finally { if (S.view.name === "records") await showRecords(); } }) }, "Save one now");
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "Library record"), h("p", { className: "soft" }, "A list of everything you have: every movie, show and episode, the path of each file, and what is in your lists. If a drive ever fails, it tells you exactly what to replace. It isn't a copy of the files themselves.")), make),
    h("div", { className: "scroll drive-page" }, h("p", {}, "Shelfgap saves one every week and keeps the last eight, one a month for a year, and always the fullest one. They are stored with Shelfgap's own data, not in your media folders. Download one now and then and keep it on another computer or in cloud storage, so it survives if the whole server is lost."),
      d.reading && h("p", { className: "soft" }, "Shelfgap is still reading your files from Plex. The first record is saved when that is done."),
      ...d.records.map((r, n) => h("section", { className: "card record" }, h("div", { className: "grow" }, h("strong", {}, recordDay(r)), n === 0 && h("span", { className: "soft" }, " latest"), h("div", { className: "soft" }, [plural(r.movies, "movie"), plural(r.shows, "show"), plural(r.episodes, "episode"), plural(r.lists, "list"), bytes(r.size)].join(" · "))),
        h("button", { onclick: () => showGone(r) }, "What's gone since?"), h("a", { className: "button", href: `/api/records/${r.name}/download` }, `Download ${r.bytes < 1e6 ? Math.ceil(r.bytes / 1e3) + " KB" : (r.bytes / 1e6).toFixed(1) + " MB"}`)))));
}
/** What a record has that the library doesn't any more. */
async function showGone(r) {
  await toolPage("records", `/api/records/${r.name}/gone`, (d) => {
    const list = [...d.titles.map((t) => ({ ...t, about: [t.kind === "show" ? "TV show" : "Movie", t.size > 0 && bytes(t.size)].filter(Boolean).join(" · ") })), ...d.episodes.map((s) => ({ ...s, show: true, about: `${plural(s.episodes.length, "episode")}: ${ranges(s.episodes)}` }))];
    const rows = new Rows((t) => {
      const row = h("div", { className: "row", "data-more": t.key }, t.show ? poster(t.key) : wantedCover(t), h("div", { className: "what" }, opener(t.key || "g" + t.title, t.title + (t.year ? ` (${t.year})` : "")), h("div", { className: "s", title: t.about }, t.about)));
      return t.show ? row : wanted(t, row);
    }, { foot: 0 });
    const save = () => download(`gone since ${r.name}.txt`, list.map((t) => `${t.title}${t.year ? ` (${t.year})` : ""}${t.show ? `: ${t.episodes.map((e) => `S${String(e.season).padStart(2, "0")}E${String(e.number).padStart(2, "0")}`).join(" ")}` : t.imdb ? ` ${t.imdb}` : ""}`).join("\n") + "\n");
    $("main").replaceChildren(h("div", { className: "bar" }, h("button", { onclick: showRecords }, "‹ Back"), h("h1", { className: "grow" }, `Gone since ${recordDay(r)}`), list.length > 0 && h("button", { onclick: save }, "Save as text"), list.length > 0 && viewBar(() => rows)),
      list.length ? rows.el : h("div", { className: "empty" }, h("h1", {}, "Nothing is gone"), h("p", {}, "Everything in this record is still in your library.")));
    if (list.length) rows.set(list, 0);
  });
}
