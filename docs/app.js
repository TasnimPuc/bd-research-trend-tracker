/* global Charts */
"use strict";
const $ = (id) => document.getElementById(id);
const bn = (v, d = 0) => (v === null || v === undefined || Number.isNaN(v) ? "—" : Number(v).toLocaleString("bn-BD", { maximumFractionDigits: d, minimumFractionDigits: d }));
const yr = (y) => Number(y).toLocaleString("bn-BD", { useGrouping: false });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const load = (n) => fetch(`data/${n}.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
const PAL = Charts.PALETTE.concat(["#3a9bdc", "#c06c84", "#6c9a8b", "#b07d62"]);

let D = {}, sortKey = "works", sortDir = -1, selected = null;

function stats() {
  const ys = D.national.years, cy = D.meta.partial_year;
  const full = ys.filter((r) => r.year < cy && r.works > 0);
  const last = full[full.length - 1], prev = full[full.length - 2];
  const total = ys.reduce((s, r) => s + r.works, 0);
  const g = last && prev && prev.works ? (last.works - prev.works) / prev.works : null;
  const card = (t, v, s = "") => `<div class="stat"><span class="small muted">${t}</span><b>${v}</b><span class="small muted">${s}</span></div>`;
  $("stats").innerHTML = [
    card(`মোট প্রকাশনা (${yr(ys[0].year)}–)`, bn(total)),
    last ? card(`${yr(last.year)} সালে`, bn(last.works), g !== null ? `আগের বছরের চেয়ে ${g >= 0 ? "+" : ""}${bn(g * 100, 1)}%` : "") : "",
    last ? card("ওপেন অ্যাক্সেস", `${bn(last.oa_share * 100, 1)}%`, `${yr(last.year)} সালের প্রকাশনা`) : "",
    D.universities ? card("তালিকাভুক্ত বিশ্ববিদ্যালয়", bn(D.universities.length), "OpenAlex type: education") : "",
  ].join("");
}

function national() {
  const cy = D.meta.partial_year, ys = D.national.years.filter((r) => r.works > 0);
  $("cYears").innerHTML = Charts.bars(ys.map((r) => ({ label: String(r.year), value: r.works, color: r.year === cy ? "#9aa3b2" : undefined,
    title: `${r.year}: ${r.works.toLocaleString()} works${r.year === cy ? " (partial)" : ""}` })), { height: 260, maxLabels: 13, yFormat: (v) => bn(v) });
  const oa = ys.filter((r) => r.year < cy && r.oa_share !== null).map((r) => [r.year, r.oa_share * 100]);
  $("cOA").innerHTML = Charts.line([{ name: "OA %", points: oa }], { height: 260, yMin: 0, yFormat: (v) => `${bn(v)}%` });
}

function fields() {
  const F = D.fields; if (!F) return;
  const top = F.fields.slice(0, 14);
  $("fieldSel").innerHTML = top.map((f, i) => `<label><input type="checkbox" value="${f.id}" ${i < 5 ? "checked" : ""}>${esc(f.name)}</label>`).join("");
  const draw = () => {
    const on = [...$("fieldSel").querySelectorAll("input:checked")].map((x) => x.value);
    const cy = D.meta.partial_year;
    const ser = top.filter((f) => on.includes(f.id)).map((f) => ({
      name: f.name, color: PAL[top.indexOf(f) % PAL.length],
      points: F.years.map((y, i) => [y, f.counts[i]]).filter(([y]) => y < cy),
    }));
    $("cFields").innerHTML = ser.length ? Charts.line(ser, { width: 1100, height: 340, yMin: 0, yFormat: (v) => bn(v) }) : "<p class='muted'>কোনো ক্ষেত্র বাছাই হয়নি</p>";
  };
  $("fieldSel").addEventListener("change", draw); draw();
}

function rising() {
  const R = D.rising; if (!R) return;
  $("risingWin").textContent = `(${R.recent.join("–")} বনাম ${R.previous.join("–")})`;
  const rows = R.subfields.filter((d) => d.growth !== null && d.growth > 0).slice(0, 15);
  $("cRising").innerHTML = Charts.hbars(rows.map((d) => ({ label: d.name, value: Math.max(0, d.growth * 100),
    title: `${d.name}: ${d.previous} → ${d.recent}`, color: "#00a07a" })), { format: (v) => `+${bn(v)}%`, left: 230 });
  const parts = D.national.partners.slice(0, 15);
  $("partWin").textContent = `(${D.national.partner_window.join("–")}, যৌথ প্রকাশনা)`;
  $("cPartners").innerHTML = Charts.hbars(parts.map((p) => ({ label: p.name, value: p.works })), { format: (v) => bn(v), left: 170 });
}

function table() {
  const U = D.universities || [], q = $("q").value.trim().toLowerCase();
  const cols = [["name", "বিশ্ববিদ্যালয়"], ["city", "শহর"], ["works", "প্রকাশনা", 1], ["citations", "সাইটেশন", 1],
    ["h_index", "h-index", 1], ["mean_cites_2yr", "২-বছর গড় সাইটেশন", 1], ["recent", "গত পূর্ণ বছর", 1]];
  const cy = D.meta.partial_year;
  const recent = (u) => (u.by_year.find((b) => b.year === cy - 1) || {}).works || 0;
  const rows = U.filter((u) => !q || u.name.toLowerCase().includes(q) || (u.city || "").toLowerCase().includes(q))
    .map((u) => Object.assign({ recent: recent(u) }, u))
    .sort((a, b) => sortDir * (((a[sortKey] ?? -1) > (b[sortKey] ?? -1)) - ((a[sortKey] ?? -1) < (b[sortKey] ?? -1))));
  $("tbl").innerHTML = `<thead><tr>${cols.map(([k, t, n]) => `<th data-k="${k}" class="${n ? "n" : ""}">${t}${k === sortKey ? (sortDir < 0 ? " ▾" : " ▴") : ""}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((u) => `<tr data-id="${u.id}" class="${u.id === selected ? "sel" : ""}"><td>${esc(u.name)}</td><td>${esc(u.city || "")}</td>` +
      `<td class="n">${bn(u.works)}</td><td class="n">${bn(u.citations)}</td><td class="n">${bn(u.h_index)}</td><td class="n">${bn(u.mean_cites_2yr, 2)}</td><td class="n">${bn(u.recent)}</td></tr>`).join("") + "</tbody>";
}

function detail(id) {
  const u = (D.universities || []).find((x) => x.id === id); if (!u) return;
  selected = id; table();
  const cy = D.meta.partial_year;
  $("uName").textContent = u.name;
  $("cUYears").innerHTML = Charts.bars(u.by_year.map((b) => ({ label: String(b.year), value: b.works, color: b.year === cy ? "#9aa3b2" : undefined })), { height: 220, yFormat: (v) => bn(v) });
  $("uMeta").innerHTML = `প্রকাশনা ${bn(u.works)} · সাইটেশন ${bn(u.citations)} · h-index ${bn(u.h_index)} · i10 ${bn(u.i10_index)}` +
    (u.homepage ? ` · <a href="${esc(u.homepage)}" rel="noopener">ওয়েবসাইট</a>` : "") + ` · <a href="https://openalex.org/${u.id}" rel="noopener">OpenAlex</a>`;
  $("cUFields").innerHTML = u.fields ? Charts.hbars(u.fields.map((f) => ({ label: f.name, value: f.works })), { format: (v) => bn(v), left: 230 })
    : "<p class='muted small'>শুধু বড় বিশ্ববিদ্যালয়গুলোর (config: detail_top) ক্ষেত্র-বিভাজন সংগ্রহ করা হয়।</p>";
}

function authors() {
  const A = D.authors || []; if (!A.length) return;
  $("authorsCard").hidden = false;
  $("authors").innerHTML = A.map((a) => `<div class="card"><b>${esc(a.name)}</b> <span class="small muted">${esc(a.institution || "")}</span>
    <div class="small">প্রকাশনা ${bn(a.works)} · সাইটেশন ${bn(a.citations)} · h-index ${bn(a.h_index)} · <a href="https://openalex.org/${a.id}">OpenAlex</a>${a.orcid ? ` · <a href="${esc(a.orcid)}">ORCID</a>` : ""}</div>
    ${Charts.bars(a.by_year.map((b) => ({ label: String(b.year), value: b.cites })), { height: 140, yFormat: (v) => bn(v) })}
    <div class="small muted">বছরে সাইটেশন</div>
    <ul>${a.recent.map((w) => `<li>${w.doi ? `<a href="${esc(w.doi)}">${esc(w.title)}</a>` : esc(w.title)} <span class="muted">— ${esc(w.venue || "")} ${esc(w.date || "")}${w.oa ? " · OA" : ""}</span></li>`).join("")}</ul></div>`).join("");
}

async function init() {
  const names = ["meta", "national", "fields", "rising", "universities", "authors"];
  (await Promise.all(names.map(load))).forEach((v, i) => { D[names[i]] = v; });
  if (!D.meta || !D.meta.generated || !D.national) {
    $("upd").innerHTML = '<span class="warn">ডেটা এখনো তৈরি হয়নি — Actions → update workflow চালান (OPENALEX_API_KEY secret লাগবে)।</span>';
    return;
  }
  $("upd").textContent = `হালনাগাদ: ${new Date(D.meta.generated).toLocaleString("bn-BD")}`;
  stats(); national(); fields(); rising(); table(); authors();
  $("q").addEventListener("input", table);
  $("tbl").addEventListener("click", (e) => {
    const th = e.target.closest("th");
    if (th) { const k = th.dataset.k; sortDir = k === sortKey ? -sortDir : (k === "name" || k === "city" ? 1 : -1); sortKey = k; table(); return; }
    const tr = e.target.closest("tr[data-id]"); if (tr) detail(tr.dataset.id);
  });
  if (D.universities && D.universities.length) detail(D.universities[0].id);
}
init();
