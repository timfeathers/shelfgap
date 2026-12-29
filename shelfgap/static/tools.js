"use strict";
// Two pages under Drives in the side panel: where space could be won back, and the saved library record.
const drivePages = () => [["cleanup", "Free up space", showCleanup], ["records", "Library record", showRecords]].map(([name, text, go]) =>
  h("button", { className: "drive tool", "aria-current": S.view.name === name ? "page" : null, onclick: go }, text));
async function toolPage(name, url, draw) {
  const view = { name };
  S.view = view; S.target = null; document.body.classList.remove("show-side"); drawSide(); loadDrives();
  $("main").replaceChildren(h("div", { className: "empty soft" }, "Loading…"));
  await attempt(async () => { const d = await api(url); if (S.view === view) draw(d); });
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
