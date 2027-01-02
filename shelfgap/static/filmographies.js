"use strict";
// Filmographies: choose directors or actors, and each gets a kept list with all their movies, yours and the ones you don't have.
const FILM_ROLES = { director: { many: "Directors", find: "Find any director", did: "directed", make: "List of movies directed" }, actor: { many: "Actors", find: "Find any actor", did: "acted in", make: "List of movies acted in" } };
const PP = { role: "director", q: "", order: "listed", picked: new Map(), data: {}, pasted: null, text: "", at: 0, busy: false, more: { q: "", list: [] } };
const personId = (p) => p.person || p.name; // two people can have the same name
const filmOf = (name, role = PP.role) => S.charts.find((c) => c.person?.startsWith(role + " ") && fold(c.name) === fold(name));
const filmFor = (p, role = PP.role) => (p.person ? S.charts.find((c) => c.person === `${role} ${p.person}`) : filmOf(p.name, role));


let peopleRows;
async function showPeople() {
  openTab("people");
  const view = S.view, role = PP.role;
  if (!PP.pasted && !(PP.data[role]?.items === S.items && PP.data[role].counted === counting().length)) {
    $("main").replaceChildren(importTabs("people"), h("div", { className: "empty soft" }, "Loading…"));
    try {
      const d = await api("/api/people?role=" + role, "GET", undefined, `Reading the ${FILM_ROLES[role].many.toLowerCase()} of your movies…`);
      PP.data[role] = { items: S.items, counted: counting().length, list: d.people.map(([name, owned, listed]) => ({ name, owned, listed })) };
    } catch (e) {
      if (S.view === view) $("main").replaceChildren(importTabs("people"), h("div", { className: "empty" }, h("p", { className: "error" }, e.message), h("button", { onclick: () => showPeople() }, "Try again")));
      return;
    }
    if (S.view !== view) return;
  }
  drawPeople();
}
function drawPeople() {
  const word = FILM_ROLES[PP.role], all = PP.pasted || PP.data[PP.role].list, lists = all.some((p) => p.listed), order = new Intl.Collator();
  if (!lists && PP.order === "listed") PP.order = "owned";
  const by = { listed: (a, b) => b.listed - a.listed || b.owned - a.owned, owned: (a, b) => b.owned - a.owned || b.listed - a.listed, name: () => 0 }[PP.order];
  const sorted = PP.pasted ? all : [...all].sort((a, b) => by(a, b) || order.compare(a.name, b.name));
  const visible = () => { const q = fold(PP.q); if (!q) return sorted;
    const mine = sorted.filter((p) => (" " + fold(p.name)).includes(" " + q)); if (!answered()) return mine;
    // Your own come first. Someone TMDB has under the same name is probably the same person, unless it has several.
    const have = new Set(mine.map((p) => fold(p.name))), times = (name) => PP.more.list.filter((p) => fold(p.name) === fold(name)).length;
    return [...mine, ...PP.more.list.filter((p) => !have.has(fold(p.name)) || times(p.name) > 1)]; };
  const answered = () => !PP.pasted && PP.more.q === PP.q.trim() && PP.more.role === PP.role;
  const facts = (p) => [p.lost ? "TMDB doesn't know this name" : p.far ? "Found on TMDB" : `${plural(p.owned, "movie")} in your library`, p.listed > 0 && `on your lists ${p.listed.toLocaleString()} ${p.listed === 1 ? "time" : "times"}`, p.known?.length > 0 && `known for ${p.known.join(", ")}`, p.sure === false && "check that this is who you mean", filmFor(p) && "has a list"].filter(Boolean).join(" · ");
  const tick = (some, on) => { for (const p of some) if (!p.lost) on ? PP.picked.set(personId(p), p) : PP.picked.delete(personId(p)); rows.paint(); say(); };
  const rows = peopleRows = new Rows((p, n) => {
    const made = filmFor(p);
    return h("div", { className: "row" + (PP.picked.has(personId(p)) ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: PP.picked.has(personId(p)), disabled: !!p.lost, "aria-label": `Choose ${p.name}`, "data-f": "p" + n, onchange: (e) => tick([p], e.target.checked) })),
      h("div", { className: "what" }, p.lost ? h("div", { className: "t" }, p.name) : h("button", { className: "t", "data-f": "n" + n, onclick: () => tick([p], !PP.picked.has(personId(p))) }, p.name), h("div", { className: "s", title: facts(p) }, facts(p))),
      !made && !p.lost && h("button", { "aria-label": `Make a list for ${p.name}`, onclick: () => makeFilmographies([p]) }, "Make a list"),
      made && h("button", { onclick: () => { K.folder = made.folder || null; openKept(made.id); } }, "Open its list"));
  }, { plain: true });
  const note = h("span", { className: "grow soft" }), go = h("button", { className: "primary", onclick: () => makeFilmographies([...PP.picked.values()]) }), none = h("div", { className: "empty", hidden: true });
  const say = () => { const n = PP.picked.size; note.textContent = n ? `${n.toLocaleString()} chosen` : `Tick the ${word.many.toLowerCase()} you want a list of.`; go.textContent = n > 1 ? `Make ${n.toLocaleString()} lists` : "Make a list"; go.disabled = !n; };
  const redraw = (at = 0) => { const data = visible(); rows.el.hidden = !data.length; none.hidden = data.length > 0; rows.set(data, at);
    none.replaceChildren(PP.pasted || PP.q.trim().length < 2 ? "Nobody here by that name." : !answered() ? "Looking on TMDB…" : PP.more.error ? h("p", { className: "error" }, PP.more.error) : PP.more.key ? h("button", { onclick: () => askKey() }, "Look on TMDB") : "TMDB knows nobody by that name."); };
  // While you type, the names of your library show at once, and everyone else a moment later.
  let timer;
  const seek = (wait = 400, key) => {
    clearTimeout(timer); const q = PP.q.trim(), role = PP.role;
    if (PP.pasted || q.length < 2 || (answered() && !key)) return;
    timer = setTimeout(async () => {
      let more;
      try { const r = await api("/api/people/search", "POST", { role, text: q, ...(key ? { tmdb_key: key } : {}) }, false); more = { list: (r.people || []).map((p) => ({ ...p, owned: 0, far: true })), key: r.need_key, refused: r.refused }; } catch (e) { more = { list: [], error: e.message }; }
      if (PP.q.trim() !== q || PP.role !== role || PP.pasted) return;
      PP.more = { q, role, ...more }; if (rows.el.isConnected) redraw(rows.el.hidden ? 0 : rows.at);
    }, wait);
  };
  const askKey = () => dialog(keyForm(PP.more.refused, "directors and actors", (k) => { closeDialog(); seek(0, k); }));
  const change = (role) => { if (role === PP.role) return; Object.assign(PP, { role, q: "", pasted: null, at: 0 }); PP.picked.clear(); showPeople(); };
  const first = h("button", { onclick: () => tick(visible().filter((p) => !p.lost && !p.far && !filmFor(p)).slice(0, 25), true), title: "The first 25 that don't have a list yet" }, "Select first 25");
  rows.el.addEventListener("scroll", () => { if (rows.el.isConnected) PP.at = rows.at; });
  $("main").replaceChildren(importTabs("people"),
    h("div", { className: "bar" }, h("div", { className: "info grow" }, h("h1", {}, PP.pasted ? "From the text you pasted" : "Filmographies"), h("p", { className: "soft" }, PP.pasted ? "Take away the ticks you don't want." : `A list of everything someone ${word.did}, oldest first, with what you don't have yet.`)),
      h("div", { className: "tabs" }, Object.entries(FILM_ROLES).map(([r, x]) => h("button", { "aria-pressed": String(PP.role === r), onclick: () => change(r) }, x.many))), h("button", { onclick: pasteNames }, "Paste names")),
    h("div", { className: "bar" }, PP.pasted && h("button", { onclick: () => { PP.pasted = null; PP.picked.clear(); showPeople(); } }, "‹ Back to your library"), h("input", { type: "search", value: PP.q, placeholder: word.find, "aria-label": "Find a name", oninput: (e) => { PP.q = e.target.value; redraw(); seek(); } }),
      !PP.pasted && h("select", { "aria-label": "Order", onchange: (e) => { PP.order = e.target.value; PP.at = 0; drawPeople(); } }, [lists && ["listed", "Most on your lists"], ["owned", "Most movies you own"], ["name", "By name"]].filter(Boolean).map(([v, t]) => h("option", { value: v, selected: PP.order === v }, t)))),
    rows.el, none, h("div", { className: "bar picked" }, PP.pasted ? h("button", { onclick: () => tick(visible(), true) }, "Select all") : first, h("button", { onclick: () => { PP.picked.clear(); rows.paint(); say(); } }, "Select none"), note, go),
    h("div", { className: "bar soft small-print" }, "Shelfgap uses the TMDB API but is not endorsed or certified by TMDB."));
  redraw(PP.at); say(); seek(0);
}
/** Names from anywhere: one on each line, a whole page with a list of people, or IMDb's export. */
function pasteNames() {
  const text = h("textarea", { rows: 12, value: PP.text, "aria-label": "Names", placeholder: "Akira Kurosawa\nAgnès Varda\n…" }), word = FILM_ROLES[PP.role];
  const error = h("p", { className: "error", role: "alert" });
  const file = h("input", { type: "file", accept: ".csv,.txt,text/*", onchange: async (e) => { if (e.target.files[0]) text.value = await e.target.files[0].text(); e.target.value = ""; } });
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault(); error.textContent = ""; PP.text = text.value;
    try { await holding(async () => { const found = await api("/api/people/names", "POST", { text: text.value }); await findPeople(found); }); } catch (err) { error.textContent = err.message; }
  } }, h("h2", {}, `Paste names of ${word.many.toLowerCase()}`), h("p", { className: "soft", style: "margin:0" }, "One on each line, or everything on a page that lists them, such as a list of people on IMDb. Shelfgap finds the names and shows you who they are."), text, h("label", { className: "file" }, "Choose a CSV or text file", file), error,
  h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, "Find them"))));
  text.focus();
}
async function findPeople({ names: some, sure }, key) {
  const role = PP.role, view = S.view, out = [], seen = new Set();
  for (let n = 0; n < some.length; n += 10) {
    const part = some.slice(n, n + 10), r = await api("/api/people/find", "POST", { role, sure, names: part, ...(key ? { tmdb_key: key } : {}) }, `Looking up ${Math.min(n + 10, some.length).toLocaleString()} of ${plural(some.length, "name")}…`);
    if (S.view !== view || PP.role !== role) return;
    if (r.need_key) return void dialog(keyForm(r.refused, "who made which movie", (k) => attempt(() => findPeople({ names: some, sure }, k))));
    r.people.forEach((p, i) => { if (p ? !seen.has(p.person) : sure) { out.push(p || { ...part[i], owned: 0, lost: true }); if (p) seen.add(p.person); } });
  }
  if (!out.some((p) => !p.lost)) throw new Error(`TMDB knows no ${FILM_ROLES[role].many.toLowerCase()} by the names in that text.`);
  closeDialog(); Object.assign(PP, { pasted: out, q: "", at: 0 }); PP.picked = new Map(out.filter((p) => !p.lost).map((p) => [personId(p), p])); drawPeople();
}
/** Makes the lists one after another. They stay in Shelfgap until you put them in Plex. */
const makeFilmographies = (some, key) => attempt(async () => {
  if (PP.busy) return;
  PP.busy = true;
  const role = PP.role, view = S.view, made = [], failed = [];
  try {
    for (const [n, p] of some.entries()) {
      try {
        const r = await api("/api/people/list", "POST", { role, name: p.name, person: p.person, ...(key ? { tmdb_key: key } : {}) }, `${p.name}, ${(n + 1).toLocaleString()} of ${some.length.toLocaleString()}…`);
        if (r.need_key) return void dialog(keyForm(r.refused, "who made which movie", (k) => { closeDialog(); makeFilmographies(some, k); }));
        made.push(r); PP.picked.delete(personId(p));
      } catch (e) { failed.push(e.message); if (failed.length > 4 && !made.length) break; }
    }
  } finally { PP.busy = false; if (made.length) await loadCharts(); }
  if (made.length && S.view === view) {
    const lists = S.charts.filter((c) => made.some((m) => m.id === c.id));
    K.q = K.show = ""; K.folder = lists.every((c) => c.folder === lists[0].folder) ? lists[0].folder || null : null; K.picked = new Set(lists.filter((c) => c.have && !inPlex(c).length).map((c) => c.id));
    if (!PP.picked.size) PP.pasted = null;
    lists.length === 1 ? openKept(lists[0].id) : showKept();
  } else if (S.view === view) drawPeople();
  toast([made.length > 0 && (made.length === 1 ? `${made[0].name}: you have ${made[0].have.toLocaleString()} of ${plural(made[0].count, "movie")}.` : `Made ${plural(made.length, "list")}. ${K.picked.size ? "Put in Plex does the ticked ones." : ""}`.trim()), failed.length > 0 && (failed.length === 1 ? failed[0] : `${plural(failed.length, "name")} didn't work: ${failed[0]}`)].filter(Boolean).join(" "));
});
/** The list of one person, from their own page. */
const personList = (name, role, key) => attempt(async () => {
  const p = S.person, r = await api("/api/people/list", "POST", { role, name, ...(key ? { tmdb_key: key } : {}) }, `Looking up everything ${name} ${FILM_ROLES[role].did}…`);
  if (r.need_key) return void dialog(keyForm(r.refused, "who made which movie", (k) => { closeDialog(); personList(name, role, k); }));
  await loadCharts(); drawSide();
  const open = () => { if (S.person) leavePerson(); K.folder = S.charts.find((c) => c.id === r.id)?.folder || null; return openKept(r.id); };
  S.person === p ? open() : toast(`The list of ${r.name} is ready.`, "Open", open);
});
