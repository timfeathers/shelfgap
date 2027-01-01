"use strict";
// Lists that you have twice, in Plex or in Shelfgap. Nothing goes until you press the button, and it can all come back.
const showTwins = () => toolPage("twins", "/api/twins", drawTwins);
function drawTwins(d) {
  const groups = [...d.playlists.map((rows) => ({ what: "playlist", rows })), ...d.kept.map((rows) => ({ what: "kept", rows }))], drop = new Set(), id = (g, x) => `${g.what}${x.key}`;
  for (const g of groups) for (const x of g.rows) if (x.copy && !x.fixed) drop.add(id(g, x));
  const data = groups.flatMap((g) => g.rows.map((x, n) => ({ g, x, n }))), going = (g) => g.rows.filter((x) => drop.has(id(g, x))), newest = (g) => Math.max(...g.rows.map((x) => x.key));
  const facts = ({ g, x, n }) => [g.what === "kept" ? "Kept list" : "Playlist", g.what === "kept" && (x.folder || "no folder"), plural(x.count, "title"), x.fixed ? "refreshes by itself" : x.key === newest(g) && g.what === "playlist" && "newest",
    n && (x.more || x.less ? [x.more && `${x.more.toLocaleString()} the first one lacks`, x.less && `lacks ${x.less.toLocaleString()} of the first one`].filter(Boolean).join(", ") : "same titles")].filter(Boolean).join(" · ");
  const note = h("span", { className: "grow soft" }), go = h("button", { className: "danger", onclick: () => clean() });
  const rows = new Rows(({ g, x, n }) => {
    const gone = drop.has(id(g, x)), about = facts({ g, x, n });
    return h("div", { className: "row twin" + (n ? "" : " first") + (gone ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: gone, disabled: x.fixed, "aria-label": `Remove ${x.title}, copy ${n + 1}`, "data-f": "t" + id(g, x), onchange: (e) => {
      if (!e.target.checked) drop.delete(id(g, x)); else if (going(g).length === g.rows.length - 1) toast("One copy has to stay. Untick the other one first."); else drop.add(id(g, x));
      rows.paint(); say();
    } })), h("div", { className: "what" }, h("button", { className: "t", "data-f": "o" + id(g, x), onclick: () => (g.what === "kept" ? openKept(x.key) : openList({ kind: "playlist", key: x.key })) }, x.title), h("div", { className: "s", title: about }, about)), h("span", { className: gone ? "warn" : "soft" }, gone ? "Goes" : "Stays"));
  }, { plain: true });
  const say = () => { const p = groups.filter((g) => g.what === "playlist").reduce((n, g) => n + going(g).length, 0); go.disabled = !drop.size; go.textContent = `Remove ${drop.size === 1 ? "1 copy" : `${drop.size.toLocaleString()} copies`}`; note.textContent = drop.size ? [p && plural(p, "playlist"), drop.size > p && plural(drop.size - p, "kept list")].filter(Boolean).join(" and ") + " ticked" : "Tick the copies that should go."; };
  const clean = async () => {
    const todo = groups.filter((g) => going(g).length), total = drop.size;
    if (!(await ask(`Remove ${total === 1 ? "1 copy" : `${total.toLocaleString()} copies`}?`, "One of each stays. The others go to Recently deleted, so you can bring them back. Your movies and shows stay in Plex.", "Remove", true))) return;
    const undo = []; let n = 0;
    await attempt(async () => { for (const g of todo) { const out = going(g); undo.push(...(await api("/api/twins/drop", "POST", { what: g.what, keep: g.rows.find((x) => !out.includes(x)).key, drop: out.map((x) => x.key) }, `Removing ${(n + 1).toLocaleString()} of ${total.toLocaleString()}…`)).undo); n += out.length; } });
    await loadLists(); await showTwins();
    if (undo.length) toast(`Removed ${undo.length === 1 ? "1 copy" : `${undo.length.toLocaleString()} copies`}.`, "Undo", async () => {
      let k = 0; for (const t of undo) await api(`/api/trash/${t}/restore`, "POST", {}, `Bringing back ${(++k).toLocaleString()} of ${undo.length.toLocaleString()}…`);
      await loadLists(); await showTwins(); toast(undo.length === 1 ? "It's back." : `All ${undo.length.toLocaleString()} are back.`);
    });
  };
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "Duplicate lists"), h("p", { className: "soft" }, groups.length ? "Playlists and kept lists that you have more than once. The newest of each stays. Copies with mostly the same titles are ticked. Those that only share a name aren't." : "Playlists and kept lists that you have more than once show up here."))),
    ...(groups.length ? [rows.el, h("div", { className: "bar picked" }, h("button", { onclick: () => { drop.clear(); rows.paint(); say(); } }, "Select none"), note, go)] : [h("div", { className: "empty" }, h("h1", {}, "No duplicates"), h("p", {}, "Every list is there once."))]));
  if (groups.length) { rows.set(data, 0); say(); }
}
