"use strict";
// Importing by web address: one page, all the pages a list is spread over, or many lists at once.
const ADDRESS = /^(https?:\/\/\S+|[\w.-]+\.[a-z]{2,}\/\S*)$/i;
/** The addresses, if that is all the text has. Links to single movies are a list of titles instead. */
function addresses(text) {
  const lines = [...new Set(text.split("\n").map((x) => x.trim()).filter(Boolean))];
  return lines.length && lines.every((x) => ADDRESS.test(x) && !/\/title\/tt\d+|themoviedb\.org\/(movie|tv)\//i.test(x)) ? lines : [];
}
const hostOf = (url) => { try { return new URL(/:\/\//.test(url) ? url : "https://" + url).hostname.replace(/^www\./, ""); } catch { return url; } };
/** What the review page works with, made from the answer of the server. */
const toReview = (r, text, more = {}) => ({ source: r.source, name: r.name, text: r.text || text, left: r.left, from: r.name, link: r.link || (r.source ? `https://www.themoviedb.org/list/${r.source}` : ""), next: r.next || "", ranked: !!r.ranked, rows: r.entries.map(importRow), show: "all", ...more });
const markOf = (r) => (r.status === "owned" && r.key ? "k" + r.key : r.imdb || (r.tmdb ? `t${r.kind || ""}${r.tmdb}` : `${fold(r.title)}|${r.year || ""}`));

/** Reads the rest of a list that goes on at other pages. */
async function readRest(im) {
  const seen = new Set([im.link]), stop = busy("Reading the other pages…");
  let pages = 0, added = 0;
  try {
    while (im.next && !seen.has(im.next) && pages < 40) {
      const url = im.next, r = await api("/api/import", "POST", { text: url, kind: im.kind }, false);
      seen.add(url); pages++;
      const have = new Set(im.rows.map(markOf)), last = Math.max(0, ...im.rows.map((x) => x.rank || 0)), fresh = r.entries.map(importRow).filter((x) => !have.has(markOf(x)));
      const low = Math.min(...fresh.map((x) => x.rank || Infinity)), shift = im.ranked && low <= last ? last : 0; // some sites start at 1 again on each page
      for (const x of fresh) { x.line = (x.line || 0) + pages * 1e5; if (shift && x.rank) x.rank += shift; im.rows.push(x); }
      im.rows.forEach((x, n) => { x.n = n + 1; });
      im.left = [...(im.left || []), ...r.left.map((x) => ({ ...x, line: x.line + pages * 1e5 }))]; im.text += "\n" + (r.text || "");
      added += fresh.length; im.next = fresh.length ? r.next || "" : "";
    }
    if (seen.has(im.next)) im.next = "";
    toast(`Read ${plural(pages, "more page")} with ${plural(added, "more title")}.${im.next ? " There are still more." : ""}`);
  } catch (e) { toast(`${pages ? `Read ${plural(pages, "more page")}, then stopped. ` : ""}${e.message}`); }
  stop();
}

/** Pasted text that holds several lists. They go through the same page as many addresses do. */
function readLists(r, text, kind) {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  S.batch = { kind, text, folder: r.folder || "", pages: r.lists.map((x, n) => { const p = { url: `list ${n + 1}`, state: "done", use: true }; p.im = toReview({ ...x, name: x.name }, lines.slice(x.start, x.end).join("\n"), { part: p, kind, whole: true }); return p; }) };
  showBatch();
}
/** Titles that could be more than one movie, or that only look alike. The others with a single match are taken as yours. */
const doubtful = (r) => r.status === "check" && !r.use;

function readPages(urls, kind) {
  const batch = S.batch = { kind, folder: "", pages: urls.map((url) => ({ url, state: "waiting", use: true })) }, hosts = new Set();
  const again = () => { if (S.batch === batch && S.view.name === "import" && !S.view.tab && !S.imported && !S.pasteFor) showBatch(); };
  const work = async () => {
    for (;;) {
      const p = S.batch === batch && batch.pages.find((x) => x.state === "waiting" && !hosts.has(hostOf(x.url))); // one page at a time from each site
      if (!p) return;
      const host = hostOf(p.url); hosts.add(host); p.state = "reading"; again();
      try {
        const r = await api("/api/import", "POST", { text: p.url, kind }, false);
        if (r.need_key) throw new Error("TMDB lists need your free TMDB key. Import this one by itself first, and Shelfgap asks for it.");
        p.im = toReview(r, p.url, { part: p, kind }); if (!p.im.from) p.im.from = hostOf(p.url); p.state = "done";
      } catch (e) { p.state = "failed"; p.error = e.message; p.use = false; }
      hosts.delete(host); again(); go();
    }
  };
  let running = 0;
  const go = () => { while (running < 3 && batch.pages.some((x) => x.state === "waiting" && !hosts.has(hostOf(x.url)))) { running++; work().finally(() => { running--; }); } };
  showBatch(); go();
}
let batchRows;
function showBatch() {
  const b = S.batch, at = batchRows?.el.isConnected ? batchRows.at : 0, busyWith = b.pages.filter((p) => p.state === "waiting" || p.state === "reading").length, failed = b.pages.filter((p) => p.state === "failed").length;
  const unsure = (im) => im.rows.filter(doubtful).length;
  const ready = () => b.pages.filter((p) => p.im && p.use), sum = (im, s) => im.rows.filter((r) => r.status === s).length;
  const about = (p) => (p.im && p.state === "done" ? [plural(p.im.rows.length, "title"), `${(p.im.rows.length - sum(p.im, "missing") - unsure(p.im)).toLocaleString()} in your library`, unsure(p.im) && `${unsure(p.im).toLocaleString()} to check`, p.im.ranked ? "in order" : "no order", p.im.next && "goes on at another page"].filter(Boolean).join(" · ")
    : p.state === "failed" ? p.error.replace(/ Open the page yourself.*/, "") : p.state === "reading" ? "Reading…" : "Waiting");
  batchRows = new Rows((p) => h("div", { className: "row" + (p.state === "failed" ? " failed" : "") },
    h("label", {}, h("input", { type: "checkbox", checked: p.use && !!p.im, disabled: !p.im, "aria-label": `Use ${p.im?.from || p.url}`, "data-f": "c" + p.url, onchange: (e) => { p.use = e.target.checked; sync(); } })),
    h("div", { className: "what" }, h("div", { className: "t", title: p.url }, p.im ? p.im.from : p.url.replace(/^https?:\/\//, "")), h("div", { className: "s", title: about(p) }, (p.im && !b.text ? hostOf(p.url) + " · " : "") + about(p))),
    p.im?.next && p.state === "done" && h("button", { title: "This list is spread over several pages", onclick: () => { p.state = "reading"; sync(); readRest(p.im).then(() => { p.state = "done"; if (S.batch === b && !S.imported && S.view.name === "import" && !S.view.tab) showBatch(); }); showBatch(); } }, "Read the rest"),
    p.im && p.state === "done" && h("button", { onclick: () => { S.imported = p.im; showImport(); } }, unsure(p.im) ? "Check" : "Look"),
    p.state === "failed" && h("button", { onclick: () => { p.state = "waiting"; readAgain(p); } }, "Try again"),
    p.state === "failed" && h("button", { onclick: () => { S.pasteFor = p; showImport(); } }, "Paste it")), { plain: true });
  const readAgain = async (p) => {
    p.state = "reading"; showBatch();
    try { const r = await api("/api/import", "POST", { text: p.url, kind: b.kind }, false); if (r.need_key) throw new Error(p.error); p.im = toReview(r, p.url, { part: p, kind: b.kind }); p.im.from ||= hostOf(p.url); p.state = "done"; p.use = true; } catch (e) { p.state = "failed"; p.error = e.message; }
    if (S.batch === b && !S.imported && !S.pasteFor && S.view.name === "import" && !S.view.tab) showBatch();
  };
  const one = h("button", { onclick: () => { S.imported = together(ready().map((p) => p.im)); showImport(); } }), each = h("button", { className: "primary", onclick: () => keepEach() }), note = h("span", { className: "grow soft" });
  const settle = h("button", { title: "Titles that could be more than one movie, each once for all lists", onclick: () => {
    const im = together(ready().filter((p) => unsure(p.im)).map((p) => p.im)); im.rows = im.rows.filter((r) => r.same.some(doubtful)); im.settle = true; S.imported = im; showImport();
  } });
  const sync = () => {
    const n = ready().length;
    one.textContent = "Put them all in one list"; each.textContent = `Keep ${plural(n, "list")}`; one.disabled = each.disabled = !n || busyWith > 0;
    note.textContent = "Kept lists stay in Shelfgap. You choose later which ones go to Plex.";
    const odd = busyWith ? 0 : new Set(ready().flatMap((p) => p.im.rows.filter(doubtful).map(markOf))).size;
    settle.hidden = !odd; settle.textContent = `Check ${plural(odd, "title")}`;
  };
  const keepEach = () => attempt(async () => {
    const list = ready(), stop = busy("Keeping the lists…");
    try { for (const p of list) await keepSource(Object.assign(p.im, { folder: b.folder })); } finally { stop(); }
    S.batch = null; await loadCharts(); Object.assign(K, { folder: b.folder.trim() || null, q: "", show: "", at: 0 }); K.picked.clear(); showKept(); toast(`Kept ${plural(list.length, "list")}. Tick the ones you want in Plex.`);
  });
  $("main").replaceChildren(importTabs("import"), h("div", { className: "bar" }, h("h1", { className: "grow" }, b.text ? `Found ${plural(b.pages.length, "list")}` : busyWith ? `Reading ${plural(b.pages.length, "page")}, ${busyWith.toLocaleString()} to go` : `Read ${(b.pages.length - failed).toLocaleString()} of ${plural(b.pages.length, "page")}`),
    b.text && h("button", { title: "Reads the text again without splitting it", onclick: () => attempt(async () => {
      const r = await api("/api/import", "POST", { text: b.text, kind: b.kind, one: true }, "Finding the titles in your library…"); if (S.batch !== b) return; S.batch = null; S.imported = toReview(r, b.text, { kind: b.kind }); showImport();
    }) }, "It's one list"), h("button", { onclick: () => { S.batch = null; showImport(); } }, "Start over")),
  h("div", { className: "bar source" }, h("label", { className: "soft", htmlFor: "batch-folder" }, "Keep them in the folder"), Object.assign(folderInput(b.folder, (v) => { b.folder = v; }), { id: "batch-folder" }), folderNames(), settle), batchRows.el, h("div", { className: "bar picked" }, note, one, each));
  batchRows.set(b.pages, at); sync();
}
/** Several lists as one, each title once. Every list is still kept as its own source. */
function together(parts) {
  const seen = new Map();
  for (const im of parts) for (const r of im.rows) {
    const marks = [markOf(r), `${fold(r.title)}|${r.year || ""}`], old = marks.map((m) => seen.get(m)).find(Boolean), row = old || { ...r, rank: null, same: [r] };
    for (const m of marks) seen.set(m, row);
    if (!old) continue;
    old.same.push(r);
    if ((r.status === "owned" && old.status !== "owned") || (r.use && !old.use)) Object.assign(old, { use: r.use, key: r.key, keys: r.keys, status: r.status, said: r.said, refused: r.refused });
  }
  const rows = [...new Set(seen.values())]; rows.forEach((r, n) => { r.n = n + 1; r.line = n; });
  return { parts, rows, left: [], show: "all", name: "", from: "", link: "" };
}
/** Keeps a list as it was published, with what you decided about each title. */
const share = (im) => { for (const r of im.rows) for (const x of r.same) Object.assign(x, { status: r.status, key: r.key, keys: r.keys, use: r.use, refused: r.refused, said: r.said }); };
async function keepSource(im, list, name) {
  if (im.parts) {
    share(im);
    for (const part of im.parts) await keepSource(part, list, name);
    return {};
  }
  return api("/api/charts", "POST", { name: im.from?.trim() || name || hostOf(im.link || "") || "Imported list", link: im.link, ranked: im.ranked, folder: im.folder, whole: im.whole, source: im.source, list: list && { kind: list.kind, key: list.key },
    rows: im.rows.map((r) => ({ title: r.title, year: r.year, imdb: r.imdb, tmdb: r.tmdb, kind: r.kind, original: r.original, rank: r.rank, got: r.status === "owned" || (r.status === "check" && r.use) ? r.key : null, no: r.refused || [] })) });
}
