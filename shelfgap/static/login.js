"use strict";
const $ = (id) => document.getElementById(id), fresh = !!$("form").dataset.new;
async function send(password) {
  $("error").textContent = "";
  try {
    const r = await fetch(fresh ? "/api/password" : "/api/login", { method: "POST", headers: { "X-Shelfgap": "1", "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
    if (r.ok) return location.replace("/");
    $("error").textContent = (await r.json()).error;
  } catch { $("error").textContent = "Can't reach Shelfgap. Is the container running?"; }
}
$("form").onsubmit = (e) => {
  e.preventDefault();
  if (fresh && $("password").value !== $("again").value) { $("error").textContent = "The two passwords aren't the same."; return; }
  send($("password").value);
};
if (fresh) $("skip").onclick = () => {
  if ($("skip").dataset.sure) return send("");
  $("skip").dataset.sure = "yes"; $("skip").textContent = "Yes, let anyone on my network change my lists";
};
