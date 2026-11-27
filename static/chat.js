/* مساعد مِسبار — chat drawer (no libraries). Lives OUTSIDE #app, so the app's re-renders never touch it.
   Talks to: GET /api/me, GET /api/chat/status, POST /api/chat, POST /api/chat/pdf */
(() => {
const OPS = ["admin", "etma", "auditor"];
const LV = {green:"أخضر", yellow:"أصفر · إنذار مبكر", red:"أحمر · بلاغ", purple:"طوارئ", inconclusive:"غير حاسم", maintenance:"صيانة", none:"لا توجد قراءات"};
const CST = {open:"مفتوح", acknowledged:"تم التأكيد", action:"تم الإجراء", verifying:"قيد التحقق", closed:"مغلق"};
const CONF = {high:"ثقة عالية", medium:"ثقة متوسطة", low:"ثقة منخفضة"};
const YN = {need_data:"يحتاج بيانات أكثر", healthy:"سليم: ما فيه اختراق", early_breakthrough:"بدأ الاختراق", breakthrough:"وصل حد التبديل (10%)", fitted:"منحنى الاختراق واضح"};
const SRC = {device_simulated:["قراءات محاكاة · الجهاز التجريبي", "sim"], epa_real:["بيانات EPA حقيقية", "real"], model_epa_2024:["نموذج مدرّب على 2024", "real"], knowledge:["مكتبة المراجع", "lib"]};
const PDFNAME = {report:"التقرير التحليلي", notice:"مسودة الإشعار", monthly:"التقرير الشهري", incident:"تقرير الحادثة"};

const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num = (x, d = 0) => x == null || isNaN(x) ? "—" : Number(x).toLocaleString("en-US", {maximumFractionDigits: d, minimumFractionDigits: d});
const pct = (x, d = 0) => x == null || isNaN(x) ? "—" : num(x * 100, d) + "%";
const dt = s => s ? String(s).replace("T", " ").slice(0, 16) : "—";
const dtb = s => `<bdi dir="ltr">${dt(s)}</bdi>`;
const badge = (k, txt) => `<span class="b b-${esc(k)}">${esc(txt ?? LV[k] ?? k)}</span>`;

/* Latin/number runs keep LTR order inside Arabic text */
const LATIN = /([A-Za-z0-9][A-Za-z0-9.,:/%²³+\-–_=·]*(?:\s(?=[A-Za-z0-9=])[A-Za-z0-9.,:/%²³+\-–_=·]+)*)/g;
const bidi = t => String(t).split(LATIN).map((p, i) => i % 2 ? `<bdi dir="ltr">${esc(p)}</bdi>` : esc(p)).join("");
const inline = t => String(t).split(/(\*\*[^*]+\*\*|(?<![*\w])\*[^*\n]+\*(?![*\w]))/g).map(p =>
  p.startsWith("**") && p.endsWith("**") && p.length > 4 ? `<b>${bidi(p.slice(2, -2))}</b>` :
  p.length > 2 && p.startsWith("*") && p.endsWith("*") ? `<i>${bidi(p.slice(1, -1))}</i>` : bidi(p)).join("");
function md(text) {
  const out = []; let list = null;
  for (const raw of String(text || "").split("\n")) {
    const line = raw.trim();
    const m = line.match(/^([-•*]|\d+[.)])\s+(.*)$/);
    if (m) { const tag = /\d/.test(m[1]) ? "ol" : "ul"; if (!list || list.tag !== tag) { if (list) out.push(`</${list.tag}>`); list = {tag}; out.push(`<${tag}>`); } out.push(`<li>${inline(m[2])}</li>`); continue; }
    if (list) { out.push(`</${list.tag}>`); list = null; }
    if (!line) continue;
    const h = line.match(/^#{1,4}\s+(.*)$/);
    out.push(h ? `<p class="mc-h">${inline(h[1])}</p>` : `<p>${inline(line)}</p>`);
  }
  if (list) out.push(`</${list.tag}>`);
  return out.join("");
}

let ME = null, STATUS = null, MSGS = [], BUSY = false, OPEN = false, CHECKING = null;
const $ = s => document.querySelector(s);
const root = document.createElement("div");
root.id = "mchat"; root.className = "noprint"; root.hidden = true;
root.innerHTML = `
<button class="mc-fab" id="mc-fab" aria-label="مساعد مِسبار" aria-expanded="false">
  <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M4 5h16v10H9l-5 4z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><circle cx="9" cy="10" r="1.3" fill="currentColor"/><circle cx="12" cy="10" r="1.3" fill="currentColor"/><circle cx="15" cy="10" r="1.3" fill="currentColor"/></svg>
  <span>مساعد مِسبار</span></button>
<section class="mc-panel" id="mc-panel" role="dialog" aria-label="مساعد مِسبار" hidden>
  <header class="mc-head"><div><b>مساعد مِسبار</b><small id="mc-sub">يجاوب من بيانات مِسبار فقط، ويجهّز التقارير PDF</small></div>
    <button class="mc-ic" id="mc-clear" title="محادثة جديدة" aria-label="محادثة جديدة">↺</button>
    <button class="mc-ic" id="mc-close" title="إغلاق" aria-label="إغلاق">✕</button></header>
  <div class="mc-note" id="mc-note" hidden></div>
  <div class="mc-log" id="mc-log" aria-live="polite"></div>
  <div class="mc-chips" id="mc-chips"></div>
  <form class="mc-form" id="mc-form"><textarea id="mc-in" rows="1" maxlength="2000" placeholder="اسأل عن حالة الجهاز، التقارير، السبب، التوقع…" aria-label="سؤالك"></textarea>
    <button class="btn" id="mc-send" aria-label="إرسال">إرسال</button></form>
</section>`;
document.body.appendChild(root);

/* ------------------------------------------------------------ session / visibility */
const storeKey = () => ME ? `misbar_chat_${ME.user.id}` : null;
function save() { try { const k = storeKey(); if (k) sessionStorage.setItem(k, JSON.stringify(MSGS.slice(-30))); } catch {} }
function load() { try { const k = storeKey(); MSGS = k ? JSON.parse(sessionStorage.getItem(k) || "[]") : []; } catch { MSGS = []; } }

async function check() {
  if (CHECKING) return CHECKING;
  CHECKING = (async () => {
    const authPage = !!document.querySelector("#app .auth");
    if (authPage) { ME = null; root.hidden = true; return; }
    if (!ME) {
      try { const r = await fetch("/api/me", {credentials: "same-origin"}); ME = r.ok ? await r.json() : null; } catch { ME = null; }
      if (ME) { load(); STATUS = await fetch("/api/chat/status", {credentials: "same-origin"}).then(r => r.ok ? r.json() : null).catch(() => null); renderAll(); }
    }
    const f = ME && ME.facility;
    root.hidden = !(ME && (OPS.includes(ME.user.role) || (f && f.status === "active")));
    renderChips();
  })();
  try { await CHECKING; } finally { CHECKING = null; }
}
new MutationObserver(() => { clearTimeout(check._t); check._t = setTimeout(check, 120); }).observe($("#app"), {childList: true});
addEventListener("hashchange", () => { if (/^#(login|register)$/.test(location.hash)) { ME = null; root.hidden = true; } setTimeout(check, 150); });
check();

function toggle(open) {
  OPEN = open ?? !OPEN;
  $("#mc-panel").hidden = !OPEN; $("#mc-fab").setAttribute("aria-expanded", OPEN);
  root.classList.toggle("open", OPEN);
  if (OPEN) { renderChips(); scrollEnd(); setTimeout(() => $("#mc-in").focus(), 50); }
}
$("#mc-fab").onclick = () => toggle();
$("#mc-close").onclick = () => toggle(false);
$("#mc-clear").onclick = () => { MSGS = []; save(); renderAll(); };
addEventListener("keydown", e => { if (e.key === "Escape" && OPEN && $("#modal").hidden) toggle(false); });

/* ------------------------------------------------------------ context + chips */
function context() {
  const c = {hash: location.hash || "#home"};
  if (location.hash === "#station") { const t = ($("#tslv") || {}).textContent || ""; const m = t.match(/(2025-\d\d-\d\d) (\d\d:\d\d)/); if (m) c.station_at = `${m[1]}T${m[2]}:00`; }
  return c;
}
function chips() {
  if (!ME) return [];
  const r = ME.user.role, ops = OPS.includes(r), h = location.hash || "#home", notice = ["etma", "admin"].includes(r);
  const caseM = h.match(/^#(?:case|incident)-(\d+)$/), facM = h.match(/^#fac-(\d+)$/);
  const report = {label: "تقرير تحليلي أسبوعي (PDF)", tool: "analytics_report", args: {days: 7}};
  if (caseM) return [{label: "تقرير الحادثة (PDF)", tool: "incident_report", args: {case: +caseM[1]}}, {label: "ليش انفتح البلاغ؟", tool: "root_cause"}, {label: "لخّص هذا البلاغ وخطواته الجاية", text: "لخّص هذا البلاغ: وش صار، ووين وصل، ووش الخطوة الجاية؟"}];
  if (h === "#station") return [{label: "وش يتوقع النموذج للست ساعات الجاية؟", tool: "station_forecast"}, {label: "كم دقة الذكاء الاصطناعي؟", text: "كم دقة الذكاء الاصطناعي؟ وكيف اختبرتوه؟"}, {label: "لو صارت الرياح هادئة؟", tool: "station_what_if", args: {wind_speed: 0.5}}, {label: "هل البيانات هذي حقيقية؟", text: "هل بيانات محطة الرصد حقيقية؟ ووش المحاكى في مِسبار؟"}];
  if (h === "#reports") return [report, {label: "التقرير الشهري (PDF)", tool: "monthly_report"}, {label: "تقرير آخر بلاغ", text: "طلّع تقرير الحادثة لآخر بلاغ"}, ...(notice ? [{label: "مسودة إشعار تحذيري (PDF)", tool: "warning_notice_draft"}] : [])];
  if (ops && !facM) return [{label: "مين نفتش أول؟", tool: "risk_ranking"}, ...(notice ? [{label: "مسودة إشعار تحذيري (PDF)", tool: "warning_notice_draft"}] : []), report, {label: "وش البلاغات المفتوحة؟", text: "وش البلاغات المفتوحة الحين؟"}];
  if (ops && facM) return [{label: "وش حالة المنشأة الحين؟", text: "وش حالة هذي المنشأة الحين باختصار؟"}, report, ...(notice ? [{label: "مسودة إشعار تحذيري (PDF)", tool: "warning_notice_draft"}] : []), {label: "جهزني لزيارة تفتيشية", tool: "inspector_brief"}];
  return [{label: "ليش الحالة كذا؟", tool: "root_cause"}, report, {label: "كم باقي على تبديل الكربون؟", text: "كم باقي على تبديل الكربون؟ ووش نسوي؟"}, {label: "لو تأخرنا يوم في التبديل؟", tool: "what_if", args: {delay_h: 24}}];
}
function renderChips() {
  const el = $("#mc-chips"); if (!el) return;
  const list = chips();
  el.innerHTML = list.map((c, i) => `<button type="button" class="mc-chip" data-i="${i}">${bidi(c.label)}</button>`).join("");
  el.querySelectorAll(".mc-chip").forEach(b => b.onclick = () => { const c = list[+b.dataset.i]; c.tool ? ask(c.label, {tool: c.tool, args: c.args || {}, label: c.label}) : ask(c.text); });
}

/* ------------------------------------------------------------ conversation */
function welcome() {
  const r = ME ? ME.user.role : "";
  const can = OPS.includes(r)
    ? "أقدر أرتب لك أولويات التفتيش، أجهز تقارير تحليلية وشهرية وتقارير حوادث PDF" + (["etma", "admin"].includes(r) ? "، وأكتب مسودة إشعار تحذيري للمنشأة" : "") + "، وأشرح سبب أي إنذار وتوقعات الذكاء الاصطناعي."
    : "أقدر أشرح حالة جهازك وسبب الإنذار، أجهز لك تقرير تحليلي أو شهري PDF، وأحسب «ماذا لو؟»، وأعرض توقع الذكاء الاصطناعي على بيانات EPA الحقيقية.";
  return `<div class="mc-msg bot"><div class="mc-bubble"><p>هلا ${esc(ME ? ME.user.name : "")} 👋 أنا <b>مساعد مِسبار</b>.</p><p>${can}</p><p class="mc-muted">كل رقم أعطيك إياه من بيانات مِسبار نفسها، وأوضح لك إذا كان من القراءات المحاكاة أو من بيانات EPA الحقيقية.</p></div></div>`;
}
function renderAll() {
  if (!ME) return;
  const note = $("#mc-note");
  if (STATUS && !STATUS.enabled) { note.hidden = false; note.textContent = "الذكاء الاصطناعي غير مفعّل على هذا الخادم: الاختصارات تحت تشتغل وتطلع التقارير، بس الأسئلة الحرة متوقفة."; }
  else note.hidden = true;
  $("#mc-log").innerHTML = welcome() + MSGS.map(renderMsg).join("");
  wire($("#mc-log")); renderChips(); scrollEnd();
}
function scrollEnd() { const l = $("#mc-log"); if (l) l.scrollTop = l.scrollHeight; }

function renderMsg(m, idx) {
  if (m.role === "user") return `<div class="mc-msg me"><div class="mc-bubble">${md(m.content)}</div></div>`;
  const src = (m.sources || []).filter(s => SRC[s]).map(s => `<span class="mc-src mc-src-${SRC[s][1]}">${SRC[s][0]}</span>`).join("");
  return `<div class="mc-msg bot${m.error ? " err" : ""}" data-idx="${idx}"><div class="mc-bubble">${md(m.content)}
    ${(m.cards || []).map((c, j) => renderCard(c, idx, j)).join("")}
    ${src || m.offline ? `<div class="mc-meta">${src}${m.offline && !m.error ? `<span class="mc-src">بدون ذكاء اصطناعي</span>` : ""}</div>` : ""}</div></div>`;
}

async function ask(text, quick) {
  if (BUSY || !ME) return;
  text = (text || "").trim(); if (!text && !quick) return;
  if (!OPEN) toggle(true);
  const history = MSGS.filter(m => !m.error).map(m => ({role: m.role, content: m.content})).slice(-10);
  MSGS.push({role: "user", content: text || quick.label}); save(); renderAll();
  BUSY = true; $("#mc-send").disabled = true;
  const log = $("#mc-log"); log.insertAdjacentHTML("beforeend", `<div class="mc-msg bot" id="mc-typing"><div class="mc-bubble mc-typing"><i></i><i></i><i></i> <span>جاري التحليل…</span></div></div>`); scrollEnd();
  try {
    const r = await fetch("/api/chat", {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({message: text, history, context: context(), quick: quick || undefined})});
    const j = await r.json().catch(() => ({error: "خطأ في الاتصال"}));
    if (r.status === 401) { ME = null; root.hidden = true; return; }
    if (!r.ok) MSGS.push({role: "assistant", content: j.error || "صار خطأ. جرّب مرة ثانية.", error: true});
    else MSGS.push({role: "assistant", content: j.reply, cards: j.cards || [], sources: j.sources || [], offline: j.offline, error: j.error && !(j.cards || []).length});
  } catch { MSGS.push({role: "assistant", content: "تعذر الاتصال بالخادم. تأكد من الاتصال وجرب مرة ثانية.", error: true}); }
  finally { BUSY = false; $("#mc-send").disabled = false; save(); renderAll(); }
}
$("#mc-form").onsubmit = e => { e.preventDefault(); const v = $("#mc-in").value; $("#mc-in").value = ""; autosize(); ask(v); };
const autosize = () => { const t = $("#mc-in"); t.style.height = "auto"; t.style.height = Math.min(120, t.scrollHeight) + "px"; };
$("#mc-in").addEventListener("input", autosize);
$("#mc-in").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#mc-form").requestSubmit(); } });

/* ------------------------------------------------------------ cards */
function pdfBtn(c, idx, j) { return c.pdf ? `<button type="button" class="btn sm mc-pdf" data-m="${idx}" data-c="${j}">⬇ تحميل PDF · ${PDFNAME[c.pdf.kind] || ""}</button>` : ""; }
function kpi(v, l, cls = "") { return `<div class="mc-kpi ${cls}"><b>${v}</b><small>${bidi(l)}</small></div>`; }
function spark(rows, keys = [["b0", "#2A7369"], ["b1", "#D9822B"]], thr) {
  const pts = (rows || []).filter(r => keys.some(([k]) => r[k] != null)); if (pts.length < 2) return "";
  const W = 360, H = 110, p = 6, n = pts.length;
  const ymax = Math.max(thr ? thr * 1.3 : 0, ...pts.flatMap(r => keys.map(([k]) => r[k] || 0))) * 1.1 || 1;
  const X = i => p + i / (n - 1) * (W - 2 * p), Y = v => H - p - v / ymax * (H - 2 * p);
  const col = {yellow: "#d9a400", red: "#B23A2F", purple: "#6B2F7A"};
  const bw = (W - 2 * p) / (n - 1);
  const bands = pts.map((r, i) => col[r.status] ? `<rect x="${Math.max(p, X(i) - bw / 2)}" y="${p}" width="${bw}" height="${H - 2 * p}" fill="${col[r.status]}" opacity=".13"/>` : "").join("");
  const line = (k, c) => { let d = "", pen = false; pts.forEach((r, i) => { if (r[k] == null) { pen = false; return; } d += (pen ? "L" : "M") + X(i).toFixed(1) + "," + Y(r[k]).toFixed(1); pen = true; }); return `<path d="${d}" fill="none" stroke="${c}" stroke-width="1.8"/>`; };
  const t = thr ? `<line x1="${p}" x2="${W - p}" y1="${Y(thr)}" y2="${Y(thr)}" stroke="#B23A2F" stroke-dasharray="4 3"/>` : "";
  return `<svg class="mc-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="direction:ltr">${bands}${t}${keys.map(([k, c]) => line(k, c)).join("")}</svg>
    <div class="mc-legend"><span style="--c:#2A7369">${keys.length > 1 ? "بنزين قبل الجهاز (P0)" : "البنزين (ppb)"}</span>${keys.length > 1 ? `<span style="--c:#D9822B">بعد الجهاز (P1)</span>` : ""}<small>${dtb(pts[0].t)} ← ${dtb(pts[n - 1].t)}</small></div>`;
}
function renderCard(c, idx, j) {
  const d = c.data || {};
  const wrap = (title, body, extra = "") => `<div class="mc-card mc-${esc(c.type)}"><div class="mc-card-h">${title}</div>${body}<div class="mc-actions">${pdfBtn(c, idx, j)}${extra}</div></div>`;
  try {
    if (c.type === "choose") return `<div class="mc-card mc-choose">${(d.options || []).map((o, k) => `<button type="button" class="mc-opt${o.all ? " all" : ""}" data-m="${idx}" data-c="${j}" data-o="${k}">
      ${o.all ? `<span class="mc-opt-ic">⧉</span>` : badge(o.status || "none")}<span class="mc-opt-l">${bidi(o.label)}</span>${o.code ? `<small class="mono">${esc(o.code)}</small>` : ""}</button>`).join("")}</div>`;
    if (c.type === "report") { const facs = d.facilities || [];
      return wrap(`تقرير تحليلي · ${facs.length > 1 ? `كل المنشآت (${facs.length}) · ` : ""}آخر ${esc(d.days)} أيام`, (facs.length > 1 ? reportOverview(facs) : "") + facs.map(f => `<div class="mc-fac"><b>${bidi(f.facility.name)}</b> <small class="mono">${esc(f.facility.code || "")}</small>
      ${(f.sensors || []).length ? "" : `<p class="mc-small">ما فيه جهاز مِسبار مركّب في هذي المنشأة بعد.</p>`}
      ${(f.sensors || []).map(s => { const hb = s.hours_by_status || {}; const yn = s.yn || {};
        return `<div class="mc-row">${badge(s.status_now || "none")}<small>${esc(s.sensor)}</small></div>
        <div class="mc-kpis">${kpi(pct(s.removal_benzene_mean, 1), "متوسط إزالة البنزين")}${kpi(pct(s.removal_benzene_min, 1), "أقل إزالة في ساعة")}${kpi(num(s.stack_voc_max_mg_m3, 1), "أعلى VOC في المدخنة mg/m³")}
        ${kpi(`<span class="g">${num(hb.green || 0)}</span> · <span class="y">${num(hb.yellow || 0)}</span> · <span class="r">${num((hb.red || 0) + (hb.purple || 0))}</span>`, "ساعات أخضر · أصفر · أحمر")}</div>
        ${spark(s.chart_hourly)}
        ${yn.ratio_now != null ? `<p class="mc-small">اختراق الكربون: <b>${pct(yn.ratio_now, 1)}</b> · ${esc(YN[yn.status] || "—")}${yn.hours_left != null ? ` · Yoon–Nelson: باقي ${yn.hours_left < 1 ? "أقل من ساعة" : "تقريبًا " + num(yn.hours_left) + " ساعة"} لين 10%` : ""}</p>` : ""}`; }).join("")}
      ${(f.open_cases || []).length ? `<p class="mc-small">بلاغات مفتوحة: ${f.open_cases.map(x => `<span class="mono">${esc(x.code)}</span>`).join("، ")}</p>` : ""}</div>`).join("")); }
    if (c.type === "notice") {
      if (!d.needed) return `<div class="mc-card"><p>${bidi(d.note_ar || "ما فيه مخالفة حاليًا.")}</p></div>`;
      return wrap(`مسودة إشعار تحذيري · ${bidi(d.facility.name)}`, `<div class="mc-draft">مسودة — تحتاج مراجعة واعتماد ETMA قبل الإرسال. مِسبار ليس جهة رقابية.</div>
        <p class="mc-row">${badge(d.severity, d.severity_ar)} <small>${esc(d.sensor || "")}</small></p>
        <p><b>المخالفة:</b> ${bidi(d.violation_ar || "—")}</p>
        <p class="mc-sub">الأدلة</p><ul>${(d.evidence || []).map(e => `<li>${bidi(e)}</li>`).join("")}</ul>
        <p class="mc-sub">الإجراءات المطلوبة</p><ol>${(d.required_actions || []).map(a => `<li>${bidi(a.text_ar)}</li>`).join("")}</ol>
        <p class="mc-sub">المهل</p><ul>${(d.deadlines_ar || []).map(e => `<li>${bidi(e)}</li>`).join("")}</ul>`,
        `<button type="button" class="btn sm sec mc-copy" data-m="${idx}" data-c="${j}">نسخ النص</button>`);
    }
    if (c.type === "monthly") return wrap(`التقرير الشهري · ${esc(d.month)}`, `<p><b>${bidi(d.facility.name)}</b></p>` + (d.sensors || []).map(s => { const a = s.agg || {}, n = a.n || 0, sh = k => n ? pct((a[k] || 0) / n, 1) : "—";
      return `<div class="mc-kpis">${kpi(num(n), "دورة قياس")}${kpi(sh("g"), "أخضر", "g")}${kpi(sh("r"), "أحمر/طوارئ", "r")}${kpi(a.b0 ? pct(1 - a.b1 / a.b0, 1) : "—", "متوسط إزالة البنزين")}</div>
        <p class="mc-small">بلاغات الشهر: ${num((s.cases || []).length)} · تبديلات الكربون: ${num((s.maintenance || []).length)}</p>`; }).join(""));
    if (c.type === "incident") return wrap(`تقرير حادثة · <span class="mono">${esc(d.code)}</span>`, `<p class="mc-row">${badge(d.level)} ${badge(d.status === "closed" ? "closed" : "open", CST[d.status] || d.status)}</p>
      <p>${bidi(d.fname)} · ${esc(d.scode)} · بداية ${dtb(d.opened_ts)}</p><p class="mc-small">${bidi(d.summary || "")}</p>${spark(hourlyFrom(d.window))}`,
      c.link ? `<a class="btn sm sec" href="${esc(c.link.href)}">${esc(c.link.label)}</a>` : "");
    if (c.type === "causes") return `<div class="mc-card">` + (d.sensors || []).map(s => `<div class="mc-card-h">السبب المحتمل · ${esc(s.sensor)} ${badge(s.status || "none")}</div>` + (s.causes || []).map((x, i) => `<div class="mc-cause${i ? "" : " top"}">
      <b>${bidi(x.title_ar)}</b> <small>· ${CONF[x.confidence] || ""}</small><ul>${(x.evidence || []).map(e => `<li>${bidi(e)}</li>`).join("")}</ul>
      <p class="mc-sub">المطلوب</p><ul>${(x.recommendations || []).map(r => `<li>${bidi(r.text_ar)}</li>`).join("")}</ul></div>`).join("")).join("") + `</div>`;
    if (c.type === "ranking") return `<div class="mc-card"><div class="mc-card-h">درجة الخطر</div><table class="mc-t"><tr><th>#</th><th>المنشأة</th><th>الحالة</th><th>الدرجة</th></tr>
      ${(d.rows || []).map(x => `<tr><td>${x.rank}</td><td>${bidi(x.facility.name)} <small class="mono">${esc(x.sensor)}</small></td><td>${badge(x.status || "none")}</td><td><div class="meter mc-meter"><i style="width:${x.risk_score}%"></i></div><b>${x.risk_score}</b></td></tr>`).join("")}</table>
      <p class="mc-small">${bidi(d.method_ar || "")}</p></div>`;
    if (c.type === "forecast") { const f = d.forecast || {}, R = f.risk || {};
      return `<div class="mc-card"><div class="mc-card-h">توقع الذكاء الاصطناعي · ساعة المحطة ${dtb(d.station_time)}</div>
      ${Object.keys(R).length ? `<div class="mc-kpis">${["3h", "6h", "12h"].map(k => R[k] ? kpi(pct(R[k].probability, 0), `ارتفاع خلال ${k.replace("h", "")} ساعات${R[k].alarm ? " · إنذار" : ""}`, R[k].alarm ? "r" : "") : "").join("")}
      ${f.forecast_6h_ppb ? kpi(num(f.forecast_6h_ppb.value, 2), "البنزين المتوقع بعد 6 ساعات ppb") : ""}</div>` : `<p>${esc({spike_now: "البنزين مرتفع الحين", recent_spike: "صار ارتفاع خلال آخر 6 ساعات", no_data: "ما فيه قراءة هالساعة"}[f.state] || "")}</p>`}
      ${spark((d.series || []).map(s => ({t: s.t, b0: s.b})), [["b0", "#2A7369"]], d.spike_threshold_ppb)}
      ${d.truth_next_6h_max_ppb != null ? `<p class="mc-small">للتحقق — اللي صار فعلًا: أعلى بنزين خلال 6 ساعات بعدها <b>${num(d.truth_next_6h_max_ppb, 2)} ppb</b> (حد الارتفاع ${num(d.spike_threshold_ppb, 2)})</p>` : ""}</div>`; }
    if (c.type === "whatif") return `<div class="mc-card"><div class="mc-card-h">ماذا لو؟ <small>(تقدير بنفس معادلات المحرك، مو قياس)</small></div>` + (d.sensors || []).map(s => `
      <ul>${(s.assumptions_ar || []).map(a => `<li>${bidi(a)}</li>`).join("")}</ul>
      <table class="mc-t"><tr><th></th><th>الحين</th><th>ماذا لو</th></tr>
      <tr><td>بنزين بعد الجهاز ppb</td><td>${num(s.now.benzene_out_ppb, 1)}</td><td><b>${num(s.what_if.benzene_out_ppb, 1)}</b></td></tr>
      <tr><td>إزالة البنزين</td><td>${pct(s.now.removal_benzene, 1)}</td><td><b>${pct(s.what_if.removal_benzene, 1)}</b></td></tr>
      <tr><td>المدخنة mg/m³ (الحد ${num(s.now.permit_voc_mg_m3)})</td><td>${num(s.now.stack_voc_out_mg_m3_min, 1)}</td><td><b>${num(s.what_if.stack_voc_out_mg_m3_min, 1)}</b></td></tr>
      <tr><td>الحكم</td><td>${esc(s.now.status_ar)}</td><td><b>${esc(s.what_if.status_ar)}</b></td></tr>
      <tr><td>اختبار المجموع (FID)</td><td>${s.now.totals_test_says_pass ? "ناجح" : "فاشل"}</td><td>${s.what_if.totals_test_says_pass ? "ناجح" : "فاشل"}</td></tr></table>`).join("") + `</div>`;
    if (c.type === "station_whatif") { const a = d.now || {}, b = d.what_if || {}, rk = (x, k) => x.risk && x.risk[k] ? pct(x.risk[k].probability) : "—";
      return `<div class="mc-card"><div class="mc-card-h">ماذا لو تغيرت الرياح؟ <small>${esc(d.change && d.change.sector || "")} ${d.change && d.change.wind_speed_m_s != null ? `· ${esc(d.change.wind_speed_m_s)} m/s` : ""}</small></div>
      <table class="mc-t"><tr><th></th><th>الحين</th><th>ماذا لو</th></tr>${["3h", "6h", "12h"].map(k => `<tr><td>ارتفاع خلال ${k.replace("h", "")} ساعات</td><td>${rk(a, k)}</td><td><b>${rk(b, k)}</b></td></tr>`).join("")}
      <tr><td>البنزين بعد 6 ساعات ppb</td><td>${num(a.forecast_6h_ppb && a.forecast_6h_ppb.value, 2)}</td><td><b>${num(b.forecast_6h_ppb && b.forecast_6h_ppb.value, 2)}</b></td></tr></table><p class="mc-small">${bidi(d.note_ar || "")}</p></div>`; }
    if (c.type === "brief") return `<div class="mc-card"><div class="mc-card-h">تحضير زيارة تفتيشية · ${bidi(d.facility.name)}</div><p class="mc-sub">قائمة الفحص</p><ul>${(d.checklist_ar || []).map(x => `<li>${bidi(x)}</li>`).join("")}</ul></div>`;
    if (c.type === "knowledge") return `<div class="mc-card mc-lib"><small>من مكتبة المراجع:</small> ${(d.files || []).map(f => `<span class="mono">${esc(f.split("/").pop())}</span>`).join(" · ")}</div>`;
  } catch (e) { return ""; }
  return "";
}
const RANK = ["green", "maintenance", "inconclusive", "yellow", "red", "purple"];
function reportOverview(facs) {
  return `<table class="mc-t"><tr><th>المنشأة</th><th>الحالة</th><th>أقل متوسط إزالة</th><th>بلاغات مفتوحة</th></tr>${facs.map(f => {
    const ss = f.sensors || [], st = ss.map(s => s.status_now).filter(x => RANK.includes(x));
    const worst = st.length ? st.reduce((a, b) => RANK.indexOf(b) > RANK.indexOf(a) ? b : a) : (ss.length ? "none" : null);
    const rem = ss.map(s => s.removal_benzene_mean).filter(x => x != null);
    return `<tr><td>${bidi(f.facility.name)}</td><td>${worst ? badge(worst) : `<small>بدون جهاز</small>`}</td><td>${rem.length ? pct(Math.min(...rem), 1) : "—"}</td><td>${num((f.open_cases || []).length)}</td></tr>`; }).join("")}</table>`;
}
function hourlyFrom(win) {
  const out = []; (win || []).forEach((w, i) => { if (i % 12 === 0) out.push({t: w.ts, b0: w.b0, b1: w.b1, status: w.status}); }); return out;
}

/* ------------------------------------------------------------ actions: pdf / copy */
function wire(el) {
  el.querySelectorAll(".mc-pdf").forEach(b => b.onclick = () => downloadPdf(b, MSGS[+b.dataset.m], MSGS[+b.dataset.m].cards[+b.dataset.c]));
  el.querySelectorAll(".mc-opt").forEach(b => b.onclick = () => { const o = MSGS[+b.dataset.m].cards[+b.dataset.c].data.options[+b.dataset.o];
    ask(o.say || o.label, {tool: o.tool, args: o.args || {}, label: o.say || o.label}); });
  el.querySelectorAll(".mc-copy").forEach(b => b.onclick = () => { const d = MSGS[+b.dataset.m].cards[+b.dataset.c].data; copyNotice(d, b); });
}
async function downloadPdf(btn, msg, card) {
  const label = btn.textContent; btn.disabled = true; btn.textContent = "جاري تجهيز PDF…";
  try {
    const r = await fetch("/api/chat/pdf", {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({kind: card.pdf.kind, args: card.pdf.args, summary: msg.offline ? "" : msg.content, context: context()})});
    if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || "تعذر تجهيز الملف"); }
    const blob = await r.blob();
    const cd = r.headers.get("Content-Disposition") || ""; const m = cd.match(/filename="([^"]+)"/);
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = m ? m[1] : "misbar.pdf";
    document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
    btn.textContent = "✓ تم التحميل";
  } catch (e) { btn.textContent = "⚠ " + e.message; }
  finally { setTimeout(() => { btn.disabled = false; btn.textContent = label; }, 2500); }
}
function copyNotice(d, btn) {
  const t = ["مسودة إشعار تحذيري (تحتاج مراجعة واعتماد ETMA قبل الإرسال)", `إلى: ${d.facility.name} (${d.facility.code || ""})`, `الدرجة: ${d.severity_ar}`, `المخالفة: ${d.violation_ar}`, "", "الأدلة:",
    ...(d.evidence || []).map(e => "- " + e), "", "الإجراءات المطلوبة:", ...(d.required_actions || []).map((a, i) => `${i + 1}. ${a.text_ar}`), "", "المهل:", ...(d.deadlines_ar || []).map(e => "- " + e), "", d.inspection_note_ar || ""].join("\n");
  navigator.clipboard.writeText(t).then(() => { btn.textContent = "✓ تم النسخ"; setTimeout(() => btn.textContent = "نسخ النص", 2000); }, () => { btn.textContent = "تعذر النسخ"; });
}
})();
