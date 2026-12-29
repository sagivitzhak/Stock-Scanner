/* Symbol search: a button that opens a search box over every US-listed stock (universe.json).
   Picking a symbol opens chart.html?tk=SYMBOL with its technical and fundamental data.
   Any element with [data-symsearch] opens it. */
(function () {
  const VALID = /^[A-Z]{1,6}([.\-][A-Z]{1,2})?$/;
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const st = document.createElement("style");
  st.textContent = `
  .ss-back{position:fixed;inset:0;z-index:70;background:rgba(0,0,0,.45);display:none;justify-content:center;align-items:flex-start;padding:10vh 16px 16px}
  .ss-back.on{display:flex}
  .ss-box{background:var(--card,#fff);color:var(--ink,#111);border-radius:6px;width:100%;max-width:520px;padding:18px 20px;max-height:80vh;overflow:auto;font:15px/1.5 Heebo,sans-serif}
  .ss-box h2{margin:0 0 10px;font-size:20px}
  .ss-top{display:flex;gap:8px}
  .ss-box input{flex:1;font:18px Heebo,sans-serif;min-height:48px;padding:0 12px;border:1px solid var(--ink,#111);border-radius:3px;background:var(--bg,#fff);color:var(--ink,#111);width:100%}
  .ss-box input:focus-visible,.ss-box button:focus-visible{outline:3px solid var(--claret,#990f3d);outline-offset:2px}
  .ss-x{font:700 15px Heebo,sans-serif;min-height:48px;padding:0 14px;border:1px solid var(--ink,#111);border-radius:3px;background:transparent;color:var(--ink,#111);cursor:pointer}
  .ss-list{list-style:none;margin:10px 0 0;padding:0}
  .ss-list li{display:flex;gap:12px;align-items:baseline;padding:10px 8px;border-top:1px solid var(--line,#ddd);cursor:pointer;direction:ltr;text-align:left}
  .ss-list li[aria-selected=true]{background:var(--line,#eee)}
  .ss-list b{min-width:4.2em;color:var(--teal,#0d7680);font-weight:800}
  .ss-msg{color:var(--mute,#666);font-size:13px;margin:10px 0 0}`;
  document.head.appendChild(st);
  const back = document.createElement("div");
  back.className = "ss-back";
  back.innerHTML = `<div class="ss-box" role="dialog" aria-modal="true" aria-labelledby="ss-h">
    <h2 id="ss-h">חיפוש סימבול</h2>
    <div class="ss-top"><input id="ss-q" dir="ltr" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="NVDA / Nvidia" role="combobox" aria-expanded="true" aria-controls="ss-l" aria-label="סימבול או שם חברה"><button class="ss-x" type="button">סגירה</button></div>
    <ul class="ss-list" id="ss-l" role="listbox"></ul>
    <p class="ss-msg" id="ss-m" role="status"></p></div>`;
  document.body.appendChild(back);
  const q = back.querySelector("#ss-q"), ul = back.querySelector("#ss-l"), msg = back.querySelector("#ss-m");
  let uni = null, hits = [], sel = 0, opener = null, loading = null;

  window.loadUniverse = () => loading = loading || fetch("universe.json").then(r => { if (!r.ok) throw 0; return r.json(); }).catch(() => { loading = null; return {}; });

  function find(s) {
    const k = s.toUpperCase().replace("-", "."), n = s.toLowerCase(), out = [];
    for (const [tk, v] of Object.entries(uni || {})) {
      const nm = (v.nm || "").toLowerCase();
      const r = tk === k ? 0 : tk.startsWith(k) ? 1 : nm.startsWith(n) ? 2 : nm.includes(" " + n) ? 3 : n.length > 2 && nm.includes(n) ? 4 : -1;
      if (r >= 0) out.push([r, (v.ix || []).length ? 0 : 1, tk, v.nm]);
    }
    return out.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2].length - b[2].length || a[2].localeCompare(b[2])).slice(0, 8).map(x => [x[2], x[3]]);
  }
  function draw() {
    const s = q.value.trim();
    hits = s ? find(s) : [];
    const up = s.toUpperCase();
    if (s && uni && VALID.test(up) && !hits.some(h => h[0].replace(".", "-") === up.replace(".", "-"))) hits.push([up, "חיפוש הסימבול כמו שהוקלד"]);
    sel = 0;
    ul.innerHTML = hits.map((h, i) => `<li role="option" data-i="${i}" aria-selected="${i === 0}"><b>${esc(h[0])}</b><span dir="auto">${esc(h[1])}</span></li>`).join("");
    msg.textContent = !uni ? "טוען את רשימת המניות…" : !s ? "אפשר להקליד סימבול או שם חברה באנגלית." : !hits.length ? "לא נמצאה מניה כזו." : "";
  }
  function go(tk) { location.href = "chart.html?tk=" + encodeURIComponent(tk); }
  function mark(d) { if (!hits.length) return; sel = (sel + d + hits.length) % hits.length; [...ul.children].forEach((li, i) => li.setAttribute("aria-selected", i === sel)); ul.children[sel].scrollIntoView({ block: "nearest" }); }
  function close() { back.classList.remove("on"); if (opener) opener.focus(); }
  function open(from) {
    opener = from || null; back.classList.add("on"); q.value = ""; draw(); q.focus();
    window.loadUniverse().then(u => { uni = u; draw(); });
  }
  q.addEventListener("input", draw);
  back.addEventListener("keydown", e => {
    if (e.key === "ArrowDown") { e.preventDefault(); mark(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); mark(-1); }
    else if (e.key === "Enter" && e.target === q) { e.preventDefault(); if (hits[sel]) go(hits[sel][0]); }
    else if (e.key === "Escape") close();
  });
  ul.addEventListener("click", e => { const li = e.target.closest("li"); if (li) go(hits[+li.dataset.i][0]); });
  back.addEventListener("click", e => { if (e.target === back || e.target.closest(".ss-x")) close(); });
  document.addEventListener("click", e => { const b = e.target.closest("[data-symsearch]"); if (b) open(b); });
})();
