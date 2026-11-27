/* مِسبار — واجهة المستخدم (بدون مكتبات) */
(() => {
const $ = s => document.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num = (x, d = 0) => x == null || isNaN(x) ? "—" : Number(x).toLocaleString("en-US", {maximumFractionDigits: d, minimumFractionDigits: d});
const pct = (x, d = 0) => x == null || isNaN(x) ? "—" : num(x * 100, d) + "%";
const dt = s => s ? String(s).replace("T", " ").slice(0, 16) : "—";
/* bidi: a number (already formatted) + unit in one LTR-isolated run, so "0.12 ppb" never flips to "ppb 0.12" */
const vu = (v, unit = "") => `<bdi class="vu" dir="ltr">${v}${unit ? `<span class="u"> ${unit}</span>` : ""}</bdi>`;
const dv = s => vu(dt(s));
const LV = {green:"أخضر", yellow:"أصفر · إنذار مبكر", red:"أحمر · بلاغ", purple:"طوارئ", inconclusive:"غير حاسم", maintenance:"صيانة", none:"لا توجد قراءات", info:"معلومة"};
const FST = {pending:"قيد المراجعة", active:"مفعّلة", rejected:"مرفوضة", suspended:"موقوفة"};
const CST = {open:"مفتوح", acknowledged:"تم التأكيد", action:"تم الإجراء", verifying:"قيد التحقق", closed:"مغلق"};
const ROLE = {admin:"مدير النظام", etma:"منسق ETMA", manager:"مدير منشأة", engineer:"مهندس بيئة", auditor:"مدقق"};
const SEV = {high: "مرتفعة", medium: "متوسطة", low: "منخفضة"};
const OPS = ["admin", "etma", "auditor"];
const tag = (k, map = LV, extra = "") => `<span class="tag t-${esc(k)} ${extra}">${esc(map[k] || k)}</span>`;
const badge = tag;
const sevTag = (sev, label) => `<span class="tag sev-${esc(sev)}">${esc(label)}</span>`;
const PROV = {sim: "قراءات محاكاة", real: "قياس حقيقي · EPA", model: "◇ تقدير النموذج", valid: "○ تحقق لاحق", derived: "مشتق", rule: "قواعد المحرك"};
const prov = (k, t) => `<span class="prov ${k}">${esc(t || PROV[k])}</span>`;
const STC = {green: "#2E7D4F", yellow: "#D9A400", red: "#B23A2F", purple: "#6B2F7A", inconclusive: "#8C969D", maintenance: "#1D5FA8", none: "#DCDFDA"};
const ROLE_IS = r => ME && ME.user.role === r, role = () => ME ? ME.user.role : "", isOps = () => OPS.includes(role());
const can = {   // mirrors need() in server.py; the server still enforces every rule
  approve: () => ["etma", "admin"].includes(role()), maint: () => ["manager", "engineer", "admin"].includes(role()),
  ack: () => ["manager", "engineer", "admin"].includes(role()), close: () => ["etma", "admin"].includes(role()),
  editFac: () => ["manager", "admin"].includes(role()), sensors: () => ["admin", "etma"].includes(role()),
  demo: () => ["admin", "etma"].includes(role()), bypass: () => role() === "admin", notice: () => ["admin", "etma"].includes(role()),
  outbox: () => ["admin", "etma"].includes(role()), audit: () => ["admin", "auditor"].includes(role()), users: () => role() === "admin",
};
let ME = null, META = null, TIMER = null, ANIM = null, CACHE = new Map(), CLOCK = null;

async function api(path, opt = {}) {
  const o = {method: opt.method || "GET", headers: {}, credentials: "same-origin"};
  if (opt.body) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(opt.body); o.method = opt.method || "POST"; }
  const r = await fetch("/api/" + path, o);
  const j = await r.json().catch(() => ({error: "خطأ في الاتصال"}));
  if (!r.ok) { if (r.status === 401 && ME && !path.startsWith("login")) { ME = null; go("login"); } throw new Error(j.error || "خطأ"); }
  return j;
}
/* GET once per render: the shell and the page share the same calls */
function get(path) { if (!CACHE.has(path)) CACHE.set(path, api(path).catch(e => { CACHE.delete(path); throw e; })); return CACHE.get(path); }
function toast(t) { const e = $("#toast"); e.textContent = t; e.hidden = false; e.setAttribute("role", "status"); clearTimeout(e._t); e._t = setTimeout(() => e.hidden = true, 3200); }

/* ---- side panel: modal(html) / closeModal() keep their signatures; rendered as a panel sliding from the left edge ---- */
let PANEL_RET = null;
function modal(html) {
  const m = $("#modal"), body = $("#modal-body");
  if (m.hidden) PANEL_RET = document.activeElement;
  let h = html.trim(), title = "";
  const t = h.match(/^<h2[^>]*>([\s\S]*?)<\/h2>/);
  if (t) { title = t[1]; h = h.slice(t[0].length); }
  body.innerHTML = `<div class="sp-head"><h2 id="sp-title">${title}</h2><button type="button" class="sp-close" data-close aria-label="إغلاق اللوحة">✕</button></div>${h}`;
  const box = m.querySelector(".modal-box");
  box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true"); box.setAttribute("aria-labelledby", "sp-title"); box.tabIndex = -1;
  m.hidden = false;
  body.querySelectorAll("[data-close]").forEach(b => b.onclick = closeModal);
  const f = body.querySelector("input:not([type=hidden]),select,textarea") || body.querySelector(".sp-close");
  setTimeout(() => f && f.focus(), 30);
}
function closeModal() {
  const m = $("#modal"); if (m.hidden) return;
  m.hidden = true; $("#modal-body").innerHTML = "";
  if (PANEL_RET && document.contains(PANEL_RET)) PANEL_RET.focus(); PANEL_RET = null;
}
$("#modal").addEventListener("click", e => { if (e.target.id === "modal") closeModal(); });
addEventListener("keydown", e => {
  const m = $("#modal"); if (m.hidden) return;
  if (e.key === "Escape") { e.stopImmediatePropagation(); closeModal(); return; }
  if (e.key === "Tab") {   // keep focus inside the panel
    const f = $$('button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])', m).filter(x => x.getClientRects().length);
    if (!f.length) return;
    const a = f[0], z = f[f.length - 1];
    if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
    else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
    else if (!m.contains(document.activeElement)) { e.preventDefault(); a.focus(); }
  }
});
function go(h) { if (location.hash !== "#" + h) location.hash = h; else route(); }
function form(el) { const o = {}; new FormData(el).forEach((v, k) => o[k] = typeof v === "string" ? v.trim() : v); el.querySelectorAll("input[type=checkbox]").forEach(c => o[c.name] = c.checked); return o; }
const safe = (fn) => async (...a) => { try { return await fn(...a); } catch (x) { toast(x.message); } };

/* ------------------------- shared components ------------------------- */
/* verdict strip: status tag + sentence + reason + since-when, coloured inline-start border */
function verdictStrip(st, sentence, why, since, tagHtml, actions = "") {
  return `<div class="verdict vc-${esc(st)}">${tagHtml || tag(st)}<div class="vt"><span class="big">${sentence}</span>${why ? `<span class="why">${why}</span>` : ""}${since ? `<span class="since">${since}</span>` : ""}</div>${actions}</div>`;
}
/* threshold meter: bar + black threshold ticks + scale label. v = ratio, max = scale end */
function tmeter(v, max, ticks = [], label = "", cls = "") {
  const w = v == null || isNaN(v) ? 0 : Math.max(0, Math.min(100, v / max * 100));
  return `<div class="tm" role="img" aria-label="${esc(label || "مقياس")}: ${v == null ? "—" : pct(v, 1)}"><div class="bar"><i class="${cls}" style="width:${w}%"></i>${ticks.map(t => `<b style="inset-inline-start:${t / max * 100}%"></b>`).join("")}</div>
  <div class="sc">${ticks.map(t => `<span style="inset-inline-start:${t / max * 100}%">${vu(pct(t))}</span>`).join("")}</div>${label ? `<div class="cap">${esc(label)}</div>` : ""}</div>`;
}
function panel(title, body, opt = {}) {
  return `<section class="panel ${opt.cls || ""}" ${opt.id ? `id="${opt.id}"` : ""}><div class="ph"><h2>${title}</h2>${opt.meta ? `<span class="meta">${opt.meta}</span>` : ""}${opt.act ? `<div class="act">${opt.act}</div>` : ""}</div>
  <div class="pb" ${opt.pad === false ? 'style="padding:0"' : ""}>${body}</div>${opt.foot ? `<div class="pf">${opt.foot}</div>` : ""}</section>`;
}
const empty = (t, plain) => `<div class="empty ${plain ? "plain" : ""}">${t}</div>`;
const src = t => `<div class="src">المصدر: ${t}</div>`;
const segm = (id, opts, cur, aria) => `<div class="seg" role="group" aria-label="${esc(aria || "")}" id="${id}">${opts.map(([v, t]) => `<button type="button" data-v="${esc(v)}" aria-pressed="${String(v) === String(cur)}">${t}</button>`).join("")}</div>`;
function onSeg(id, fn) { const g = document.getElementById(id); if (g) g.querySelectorAll("button").forEach(b => b.onclick = () => fn(b.dataset.v)); }
const addH = (iso, h) => { const d = new Date(String(iso).slice(0, 19) + "Z"); d.setUTCHours(d.getUTCHours() + h); return d.toISOString().slice(0, 16); };
const hDiff = (a, b) => (new Date(String(a).slice(0, 19) + "Z") - new Date(String(b).slice(0, 19) + "Z")) / 3600000;
const dur = h => { if (h == null || isNaN(h)) return "—"; const s = h < 0 ? "−" : ""; h = Math.abs(h); const H = Math.floor(h), M = Math.round((h - H) * 60); return `${s}${H} س${M ? ` ${M} د` : ""}`; };
/* status sentences from v5 (unchanged) */
const MSG = {green: "الجهاز يشيل البنزين بشكل سليم.", yellow: "إنذار مبكر: الكربون قريب يتشبع أو البنزين بعد الجهاز بدأ يرتفع.", red: "الجهاز أضاف بنزين أو المدخنة فوق حد التصريح. تم فتح بلاغ عند المنشأة وETMA.",
  purple: "طوارئ: الجهاز ما يعالج الهواء. طبقوا خطة الطوارئ وبلّغوا المركز الوطني فورًا.", inconclusive: "القراءة غير صالحة (خط العينة أو الحساس). ما نطلق حكم.", maintenance: "الجهاز في وضع الصيانة. التنبيهات موقوفة.", none: "ما وصلت قراءات بعد."};

const LOGO = `<svg width="30" height="30" viewBox="0 0 240 240" aria-hidden="true"><polygon points="120,36 192.7,78 192.7,162 120,204 47.3,162 47.3,78" fill="none" stroke="#F3EFE6" stroke-width="14"/><circle cx="120" cy="120" r="40" fill="none" stroke="#6FC1B3" stroke-width="12"/><line x1="234" y1="120" x2="166" y2="120" stroke="#E9A65C" stroke-width="12"/><circle cx="120" cy="120" r="13" fill="#E9A65C"/><path d="M74 120 H58 L50 94 L42 146 L34 120 H6" fill="none" stroke="#E9A65C" stroke-width="10"/></svg>`;

/* ------------------------- auth pages ------------------------- */
function authShell(inner) {
  $("#app").innerHTML = `<div class="auth"><div class="hero">${LOGO.replace('width="30" height="30"', 'width="72" height="72"')}
  <h1>مِسبار</h1><p>نظام يتحقق باستمرار إن أجهزة معالجة الهواء في المنشآت ما تطلّع بنزين أكثر من اللي يدخلها، بحساس كاوست الليزري، وينبّه قبل ما تصير المشكلة.</p>
  <p style="font-size:14px">الكل يقيس كم انشال من الملوث… واحنا نقيس وش طلع بداله.</p></div>
  <div class="formside"><div class="formbox">${inner}</div></div></div>`;
}
function pageLogin() {
  authShell(`<h1>تسجيل الدخول</h1><p class="sub">للمنشآت المشاركة ومنسقي جمعية ETMA</p>
  <form id="f"><label>البريد الإلكتروني<input name="email" type="email" required autocomplete="username"></label>
  <label>كلمة المرور<input name="password" type="password" required autocomplete="current-password"></label>
  <div id="e" class="err"></div><button class="btn" style="width:100%">دخول</button></form>
  <p style="margin-top:14px">منشأة جديدة؟ <a href="#register">سجّل منشأتك في البرنامج</a></p>
  <div class="demo-acc"><b>حسابات تجريبية</b> (اضغط لتعبئتها):<br>
  ${[["admin@misbar.sa","Misbar@2026","مدير النظام"],["etma@misbar.sa","Etma@2026","منسق ETMA"],["manager@f1.sa","Manager@2026","مدير المنشأة (أ)"],["engineer@f1.sa","Engineer@2026","مهندسة البيئة (أ)"],["manager@f4.sa","Manager@2026","منشأة طلبها قيد المراجعة"],["auditor@misbar.sa","Audit@2026","مدقق"]]
    .map(a => `<button type="button" data-e="${a[0]}" data-p="${a[1]}">${a[2]} — <span class="mono">${a[0]}</span></button>`).join("<br>")}</div>`);
  document.querySelectorAll(".demo-acc button").forEach(b => b.onclick = () => { $("[name=email]").value = b.dataset.e; $("[name=password]").value = b.dataset.p; });
  $("#f").onsubmit = async e => { e.preventDefault(); $("#e").textContent = "";
    try { await api("login", {body: form(e.target)}); await loadMe(); go("home"); } catch (x) { $("#e").textContent = x.message; } };
}
function pageRegister() {
  const opt = a => a.map(v => `<option>${esc(v)}</option>`).join("");
  authShell(`<h1>تسجيل منشأة</h1><p class="sub">بعد التسجيل تراجع جمعية ETMA الطلب، وإذا انقبل يصير للمنشأة رقم ويتجدول تركيب مِسبار.</p>
  <form id="f"><h3>بيانات المنشأة</h3>
  <label>اسم المنشأة<input name="name" required maxlength="120"></label>
  <div class="grid g2"><label>رقم السجل التجاري (10 أرقام)<input name="cr_number" required pattern="\\d{10}" inputmode="numeric"></label>
  <label>رقم الترخيص البيئي<input name="env_license" maxlength="40"></label></div>
  <div class="grid g2"><label>المدينة<select name="city">${opt(META.cities)}</select></label>
  <label>نوع النشاط<select name="ftype">${opt(META.ftypes)}</select></label></div>
  <label>الجهة الرقابية<select name="regulator">${opt(META.regulators)}</select></label>
  <label>العنوان<input name="address" maxlength="200"></label>
  <div class="grid g2"><label>خط العرض (اختياري)<input name="lat" inputmode="decimal"></label><label>خط الطول (اختياري)<input name="lon" inputmode="decimal"></label></div>
  <h3>حساب مدير المنشأة</h3>
  <div class="grid g2"><label>الاسم<input name="mgr_name" required></label><label>الجوال<input name="mgr_phone" required inputmode="tel"></label></div>
  <label>البريد الإلكتروني<input name="mgr_email" type="email" required></label>
  <label>كلمة المرور (8 خانات على الأقل)<input name="password" type="password" minlength="8" required></label>
  <label style="display:flex;gap:8px;align-items:flex-start;font-weight:400"><input type="checkbox" name="agree" style="width:auto;min-height:auto;margin-top:6px">
  <span>أوافق على اتفاق برنامج التحقق: بيانات القياس ملك المنشأة، وETMA تشوف نتائج الدورات والبلاغات فقط، والبلاغ اللي ما ينقفل خلال 72 ساعة يُرفع للجهة الرقابية، وفي الطوارئ تبلّغ المنشأة المركز الوطني فورًا.</span></label>
  <div id="e" class="err"></div><button class="btn" style="width:100%">إرسال الطلب</button></form>
  <p><a href="#login">عندي حساب</a></p>`);
  $("#f").onsubmit = async e => { e.preventDefault(); $("#e").textContent = "";
    try { const r = await api("register", {body: form(e.target)});
      authShell(`<h1>تم إرسال الطلب</h1><p>رقم الطلب: <b>#${r.facility_id}</b>. الطلب الحين عند جمعية ETMA للمراجعة، وتقدر تسجّل دخول وتتابع حالته.</p><a class="btn" href="#login">تسجيل الدخول</a>`);
    } catch (x) { $("#e").textContent = x.message; } };
}

/* ------------------------- shell ------------------------- */
async function loadMe() { try { ME = await api("me"); } catch { ME = null; } }
const IC = {
  home: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></svg>`,
  fac: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 21V9l6 4V9l6 4V5h6v16z"/></svg>`,
  station: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M2 12h4l3-7 4 14 3-7h6"/></svg>`,
  reports: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M6 2h9l5 5v15H6z"/><path d="M9 12h7M9 16h7M14 2v5h5"/></svg>`,
  gov: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M12 2l8 3v6c0 5-3.5 9-8 11-4.5-2-8-6-8-11V5z"/></svg>`,
  chat: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 4h16v12H8l-4 4z"/></svg>`,
  bell: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 21h4"/></svg>`,
  menu: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>`,
};
const facActive = () => isOps() || (ME.facility && ME.facility.status === "active");
function navItems() {
  const r = role();
  if (OPS.includes(r)) return [["home", "نظرة عامة", IC.home], ["facilities", "المنشآت", IC.fac], ["station", "محطة الرصد", IC.station], ["reports", "التقارير والتحليلات", IC.reports], ["grp", "الإدارة"], ["governance", "إدارة النظام والحوكمة", IC.gov]];
  if (!facActive()) return [["home", "حالة الطلب", IC.home]];
  return [["home", "نظرة عامة", IC.home], ["facility", "منشأتي", IC.fac], ["station", "محطة الرصد", IC.station], ["reports", "التقارير والتحليلات", IC.reports]];
}
/* demo clock = latest device reading the account can see (the same MAX(last_seen) the AI uses) */
async function demoClock() {
  try { const fs = await get("facilities"); let t = null; fs.forEach(f => (f.sensors || []).forEach(s => { if (s.last_seen && (!t || s.last_seen > t)) t = s.last_seen; })); CLOCK = t; } catch { CLOCK = null; }
  return CLOCK;
}
/* shell(active, title, inner, opt): opt = {controls, tabs, crumbs, sim:false} */
async function shell(active, title, inner, opt = {}) {
  let unread = 0, openN = 0;
  const [n, cs] = await Promise.all([get("notifications").catch(() => []), facActive() ? get("cases").catch(() => []) : []]);
  unread = n.filter(x => !x.read).length; openN = cs.filter(c => c.status !== "closed").length;
  if (facActive()) await demoClock();
  const f = ME.facility, u = ME.user;
  const showSim = opt.sim !== false && facActive();
  $("#app").innerHTML = `<div class="app">
  <aside class="rail" id="rail" aria-label="القائمة الرئيسية"><a class="brand" href="#home">${LOGO}<span><b>مِسبار</b><small>التحقق من أجهزة معالجة الهواء</small></span></a>
  <nav class="side">${navItems().map(([h, t, ic]) => h === "grp" ? `<div class="grp">${t}</div>` : `<a href="#${h}" class="${active === h ? "on" : ""}" ${active === h ? 'aria-current="page"' : ""} title="${t}">${ic}<span class="lb">${t}</span>${h === "home" && openN && facActive() ? `<span class="cnt" aria-label="${openN} بلاغ مفتوح">${openN}</span>` : ""}</a>`).join("")}</nav>
  <div class="sp"></div>
  ${facActive() ? `<button type="button" class="rail-btn" id="rail-chat" title="مساعد مِسبار">${IC.chat}<span class="lb">مساعد مِسبار</span></button>` : ""}
  <div class="acct"><button type="button" id="acct-btn" aria-haspopup="menu" aria-expanded="false" title="${esc(u.name)}"><span class="av" aria-hidden="true">${esc((u.name || "؟").trim().charAt(0))}</span>
  <span class="who"><b>${esc(u.name)}</b><small>${ROLE[u.role]}${f && f.name ? ` · ${esc(f.name.split(" — ")[0])}` : ""}</small></span></button>
  <div class="acct-menu" id="acct-menu" role="menu" hidden><button type="button" role="menuitem" id="acct-pw">تغيير كلمة المرور</button><button type="button" role="menuitem" id="acct-out">تسجيل الخروج</button></div></div></aside>
  <div class="work"><header class="top"><button type="button" class="iconbtn menu-btn" id="menu-btn" aria-label="القائمة" aria-controls="rail" aria-expanded="false">${IC.menu}</button>
  <div class="ttl">${opt.crumbs ? `<nav class="crumbs" aria-label="مسار التنقل">${opt.crumbs}</nav>` : ""}<h1>${title}</h1></div>
  ${opt.controls ? `<div class="ctl">${opt.controls}</div>` : ""}<span class="sp"></span>
  ${showSim ? `<span class="simchip" title="قراءات أجهزة مِسبار في هذا النموذج الأولي محاكاة">قراءات الأجهزة: محاكاة</span>` : ""}
  ${CLOCK ? `<span class="clock">ساعة العرض ${vu(`<b>${dt(CLOCK)}</b>`)}</span>` : ""}
  <button type="button" class="iconbtn" id="bell" aria-label="التنبيهات${unread ? ` (${unread} غير مقروءة)` : ""}" title="التنبيهات">${IC.bell}${unread ? `<span class="dot">${unread}</span>` : ""}</button></header>
  ${opt.tabs ? `<nav class="tabsbar" aria-label="أقسام الصفحة">${opt.tabs}</nav>` : ""}
  <main class="main" id="main">${inner}</main></div></div>`;
  $("#bell").onclick = () => showNotifications();
  const mb = $("#menu-btn"), rail = $("#rail");
  mb.onclick = () => { const o = !rail.classList.contains("open"); rail.classList.toggle("open", o); mb.setAttribute("aria-expanded", o); };
  rail.querySelectorAll(".side a").forEach(a => a.addEventListener("click", () => rail.classList.remove("open")));
  if ($("#rail-chat")) $("#rail-chat").onclick = () => { const fab = document.getElementById("mc-fab"); if (fab) fab.click(); };
  const ab = $("#acct-btn"), am = $("#acct-menu");
  ab.onclick = e => { e.stopPropagation(); am.hidden = !am.hidden; ab.setAttribute("aria-expanded", !am.hidden); if (!am.hidden) $("#acct-pw").focus(); };
  am.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); am.hidden = true; ab.setAttribute("aria-expanded", "false"); ab.focus(); } });
  $("#acct-out").onclick = async () => { await api("logout", {method: "POST", body: {}}); ME = null; go("login"); };
  $("#acct-pw").onclick = () => { am.hidden = true; modal(`<h2>تغيير كلمة المرور</h2><form id="pf"><label>كلمة المرور الحالية<input type="password" name="old" required autocomplete="current-password"></label><label>كلمة المرور الجديدة (8 خانات على الأقل)<input type="password" name="new" minlength="8" required autocomplete="new-password"></label><div class="err" id="pe"></div><div class="row"><button class="btn">حفظ</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#pf").onsubmit = async e => { e.preventDefault(); try { await api("password", {body: form(e.target)}); closeModal(); toast("تم تغيير كلمة المرور"); } catch (x) { $("#pe").textContent = x.message; } }; };
}
document.addEventListener("click", e => { const am = $("#acct-menu"); if (am && !am.hidden && !e.target.closest(".acct")) { am.hidden = true; const b = $("#acct-btn"); if (b) b.setAttribute("aria-expanded", "false"); } });
/* bell → notifications side panel (same data and same mark-as-read call as the old page) */
async function showNotifications() {
  const n = await api("notifications").catch(e => { toast(e.message); return null; }); if (!n) return;
  modal(`<h2>التنبيهات</h2><p class="sub">الأحدث أولًا · ${n.filter(x => !x.read).length} غير مقروءة</p>
  ${n.map(x => `<div class="notif ${x.read ? "" : "unread"}">${tag(x.level)}<div class="tx"><div>${esc(x.text)}</div><small class="mut">${dv(x.ts)}${x.case_id ? ` · <a href="#case-${x.case_id}" data-close>فتح البلاغ</a>` : ""}</small></div></div>`).join("") || empty("لا توجد تنبيهات.")}`);
  $$("#modal-body a[data-close]").forEach(a => a.addEventListener("click", () => closeModal()));
  const ids = n.filter(x => !x.read).map(x => x.id);
  if (ids.length) api("notifications/read", {body: {ids}}).then(() => { const d = $("#bell .dot"); if (d) d.remove(); CACHE.delete("notifications"); }).catch(() => {});
}

/* ------------------------- charts (SVG, no libraries) ------------------------- */
function niceMax(v) { if (!(v > 0)) return 1; const p = Math.pow(10, Math.floor(Math.log10(v))), m = v / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p; }
const tms = t => Date.parse(String(t).slice(0, 16).replace(" ", "T") + ":00Z");
const tlab = t => String(t).slice(5, 16).replace("T", " ");
const fmtTick = v => v === 0 ? "0" : v >= 100 ? num(v) : v >= 10 ? num(v, 0) : v >= 1 ? num(v, 1) : num(v, 2);
let CHARTS = [];
function drawCharts() { CHARTS.forEach(c => { const el = document.getElementById(c.id); if (el) { el._c = c; c.fn(el, c.data, c.opt); } }); CHARTS = []; }
function mount(id, fn, data, opt = {}) { CHARTS.push({id, fn, data, opt}); return id; }
function observe(el, draw) { draw(); if (!el._ro) { el._ro = new ResizeObserver(() => el._draw && el._draw()); el._ro.observe(el); } el._draw = draw; }
/* Device monitor: P0 and P1 in two stacked panels with their own y-scales, shared time axis, hourly status ribbon under the axis.
   rows: [{t, b0, b1, status}]; opt: {stepMin: 60, markers: [{i, label, color}], play: index, cap} */
function devChart(el, rows, opt = {}) {
  const draw = () => {
    const W = el.clientWidth, H = el.clientHeight; if (!W || !H) return;
    if (!rows || !rows.length) { el.innerHTML = `<div class="empty" style="height:100%;display:grid;place-items:center">لا توجد قراءات في هذه الفترة.</div>`; return; }
    const p = {l: 52, r: 14, t: 6}, axisH = 20, ribH = 10, gap = 22;
    const avail = H - p.t - axisH - ribH - gap - 8, h0 = Math.round(avail * 0.42), h1 = avail - h0;
    const y0top = p.t, y1top = p.t + h0 + gap, ribY = y1top + h1 + 6, axY = ribY + ribH + 14;
    const stepMs = (opt.stepMin || 60) * 60000, T0 = tms(rows[0].t), TN = tms(rows[rows.length - 1].t) + stepMs;
    const X = t => p.l + (tms(t) - T0) / Math.max(1, TN - T0) * (W - p.l - p.r), cw = Math.max(1, stepMs / Math.max(1, TN - T0) * (W - p.l - p.r));
    const m0 = niceMax(Math.max(...rows.map(r => r.b0 || 0)) * 1.05), m1 = niceMax(Math.max(...rows.map(r => r.b1 || 0)) * 1.08);
    const Y0 = v => y0top + h0 - v / m0 * h0, Y1 = v => y1top + h1 - v / m1 * h1;
    let s = `<defs><pattern id="hx-${el.id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#C5CAC4" stroke-width="2"/></pattern></defs>`;
    const grid = (Y, m, top, hh, label, col) => { let g = ""; [0, .5, 1].forEach(f => { const v = m * f, y = Y(v); g += `<line x1="${p.l}" x2="${W - p.r}" y1="${y}" y2="${y}" stroke="${f ? "#E6E8E4" : "#C5CAC4"}"/><text x="${p.l - 6}" y="${y + 4}" font-size="10.5" fill="#5F6B74" text-anchor="end">${fmtTick(v)}</text>`; });
      return g + `<text x="${W - p.r}" y="${top + 11}" font-size="11" font-weight="600" fill="${col}" text-anchor="start" direction="rtl">${label}</text>`; };
    s += grid(Y0, m0, y0top, h0, "بنزين قبل الجهاز P0 · ppb", "#46545E") + grid(Y1, m1, y1top, h1, "بنزين بعد الجهاز P1 · ppb", "#0E6B7A");
    // gaps (missing data): hatched, lines break across them
    let gaps = "";
    for (let i = 1; i < rows.length; i++) if (tms(rows[i].t) - tms(rows[i - 1].t) > stepMs * 1.5) {
      const a = X(rows[i - 1].t) + cw, b = X(rows[i].t);
      gaps += `<rect x="${a}" y="${y0top}" width="${b - a}" height="${h0}" fill="url(#hx-${el.id})"/><rect x="${a}" y="${y1top}" width="${b - a}" height="${h1}" fill="url(#hx-${el.id})"/>`;
    }
    const line = (k, Y) => { let d = "", prev = null; rows.forEach(r => { const v = r[k]; if (v == null) { prev = null; return; } const brk = prev && tms(r.t) - tms(prev.t) > stepMs * 1.5; d += (!prev || brk ? "M" : "L") + (X(r.t) + cw / 2).toFixed(1) + "," + Y(v).toFixed(1); prev = r; }); return d; };
    s += gaps + `<path d="${line("b0", Y0)}" fill="none" stroke="#8A9BAA" stroke-width="1.8"/><path d="${line("b1", Y1)}" fill="none" stroke="#0E6B7A" stroke-width="2.2"/>`;
    rows.forEach(r => { s += `<rect x="${X(r.t).toFixed(1)}" y="${ribY}" width="${(cw + .4).toFixed(1)}" height="${ribH}" fill="${STC[r.status] || "#DCDFDA"}"/>`; });
    const nl = Math.max(2, Math.min(7, Math.floor((W - p.l) / 110)));
    for (let k = 0; k < nl; k++) { const i = Math.round(k * (rows.length - 1) / (nl - 1)); s += `<text x="${X(rows[i].t) + cw / 2}" y="${axY}" font-size="10.5" fill="#5F6B74" text-anchor="${k === 0 ? "start" : k === nl - 1 ? "end" : "middle"}">${esc(tlab(rows[i].t))}</text>`; }
    (opt.markers || []).forEach(m => { if (m.i == null || !rows[m.i]) return; const x = X(rows[m.i].t) + cw / 2;
      s += `<line x1="${x}" x2="${x}" y1="${y0top}" y2="${ribY + ribH}" stroke="${m.color}" stroke-width="1.5" stroke-dasharray="4 3"/><text x="${x - 4}" y="${y1top - 6}" font-size="10.5" font-weight="600" fill="${m.color}" direction="rtl" text-anchor="start">${esc(m.label)}</text>`; });
    if (opt.play != null && rows[opt.play]) { const r = rows[opt.play], x = X(r.t) + cw / 2;
      s += `<line x1="${x}" x2="${x}" y1="${y0top}" y2="${ribY + ribH + 2}" stroke="#13222D" stroke-width="2"/><circle cx="${x}" cy="${Y0(r.b0)}" r="4" fill="#8A9BAA" stroke="#fff"/><circle cx="${x}" cy="${Y1(r.b1)}" r="4.5" fill="#0E6B7A" stroke="#fff"/>`; }
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="direction:ltr" role="img" aria-label="${esc(opt.aria || "بنزين قبل الجهاز وبعده: لوحتان بمقياسين منفصلين وشريط حالة كل ساعة")}">${s}</svg>`;
  };
  observe(el, draw);
}
/* small inline P1 trend + ribbon for the status board */
function sparkSvg(rows) {
  if (!rows || !rows.length) return "";
  const W = 150, H = 30, m = Math.max(...rows.map(r => r.b1 || 0)) || 1, n = rows.length;
  const d = rows.map((r, i) => (i ? "L" : "M") + (i / Math.max(1, n - 1) * W).toFixed(1) + "," + (H - 2 - (r.b1 || 0) / m * (H - 4)).toFixed(1)).join("");
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="direction:ltr" aria-hidden="true"><path d="${d}" fill="none" stroke="#0E6B7A" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>`;
}
const ribbon = rows => rows && rows.length ? `<div class="ribbon" style="direction:ltr" aria-hidden="true">${rows.map(r => `<i style="background:${STC[r.status] || "#DCDFDA"}"></i>`).join("")}</div>` : `<div class="ribbon empty" aria-hidden="true"></div>`;
const LEG_DEV = `<div class="legend"><span><i style="--c:#8A9BAA"></i>P0 · قبل الجهاز</span><span><i style="--c:#0E6B7A"></i>P1 · بعد الجهاز</span>
  <span class="mut">الشريط = حكم كل ساعة:</span>${["green", "yellow", "red", "purple", "inconclusive", "maintenance"].map(k => `<span><i class="sq" style="--c:${STC[k]}"></i>${{green: "سليم", yellow: "إنذار مبكر", red: "بلاغ", purple: "طوارئ", inconclusive: "غير حاسم", maintenance: "صيانة"}[k]}</span>`).join("")}<span><i class="hatch"></i>لا بيانات</span></div>`;
/* first index of the trailing run with status st */
function sinceIdx(rows, st) { if (!rows.length || rows[rows.length - 1].status !== st) return -1; let i = rows.length - 1; while (i > 0 && rows[i - 1].status === st) i--; return i; }

/* ------------------------- cases: path, deadlines, actions (shared) ------------------------- */
const CSTEP = {open: 0, acknowledged: 1, action: 2, verifying: 2, closed: 4};
function casePath(c) {
  let cur = CSTEP[c.status] ?? 0; if (c.verified_ts && c.status !== "closed") cur = 3;
  const L = ["التأكيد", "الإجراء", "تحقق 24س", "الإغلاق"];
  return `<div class="path" role="img" aria-label="مسار البلاغ: ${L.slice(0, cur).join("، ") || "لم يبدأ"}">${L.map((l, i) => {
    const late = i === 0 && i === cur && c.esc_manager && !c.ack_ts;
    return `<span class="${i < cur ? "done" : late ? "late" : i === cur ? "cur" : ""}">${l}${late ? " · متأخر" : ""}</span>`; }).join("")}</div>`;
}
const escTxt = c => c.esc_regulator ? `<span class="bad">جاهز للجهة الرقابية</span>` : c.esc_manager ? `<span class="bad">صُعّد للمدير</span>` : "—";
function nextStep(c) {
  if (c.status === "open") return {txt: "مطلوب تأكيد الاستلام", late: c.esc_manager ? "تجاوز مهلة الساعة وصُعّد لمدير المنشأة" : "", btn: can.ack() ? ["ack", "تأكيد الاستلام"] : null};
  if (c.status === "acknowledged") return {txt: "مطلوب تسجيل الإجراء خلال 24 ساعة من الفتح", btn: can.ack() ? ["act", "تسجيل الإجراء"] : null};
  if (c.verified_ts) return {txt: "اكتمل التحقق 24 ساعة. بانتظار إغلاق ETMA", btn: can.close() ? ["close", "إغلاق البلاغ"] : null};
  if (c.status === "verifying") return {txt: `قيد التحقق: ${num(c.green_run)} من 288 دورة سليمة`, btn: null};
  return {txt: CST[c.status] || c.status, btn: null};
}
/* buttons and handlers for one case (same endpoints and role rules as v5) */
function caseButtons(c, opt = {}) {
  const b = [];
  if (can.ack() && c.status === "open") b.push(`<button class="btn" data-cact="ack" data-cid="${c.id}">تأكيد الاستلام</button>`);
  if (can.ack() && ["open", "acknowledged"].includes(c.status)) b.push(`<button class="btn ${c.status === "open" ? "sec" : ""}" data-cact="act" data-cid="${c.id}">تسجيل الإجراء</button>`);
  if (can.close() && c.status !== "closed") b.push(`<button class="btn ${c.verified_ts ? "" : "crit"}" data-cact="close" data-cid="${c.id}">${c.verified_ts ? "إغلاق البلاغ" : "إغلاق استثنائي…"}</button>`);
  if (!opt.noNote) b.push(`<button class="btn sec" data-cact="note" data-cid="${c.id}">إضافة ملاحظة</button>`);
  if (!opt.noReport) b.push(`<a class="btn sec" href="#incident-${c.id}">تقرير الحادثة</a>`);
  return b.join("");
}
function wireCaseActs(root, cases) {
  const post = async (id, p, b) => { try { await api(`cases/${id}/${p}`, {body: b}); route(); } catch (x) { toast(x.message); } };
  $$("[data-cact]", root).forEach(btn => btn.onclick = () => {
    const id = +btn.dataset.cid, c = cases.find(x => x.id === id) || {}, a = btn.dataset.cact;
    if (a === "ack") { btn.disabled = true; return post(id, "ack", {}); }
    if (a === "act") { modal(`<h2>تسجيل الإجراء</h2><p class="sub">لو الإجراء تبديل كربون، استخدموا زر "بدء/إنهاء تبديل الكربون" في لوحة الجهاز عشان مِسبار يوقف التنبيهات وقت الصيانة.</p><form id="xf"><label>وش سويتوا؟<textarea name="note" required rows="3"></textarea></label><div class="row"><button class="btn">حفظ</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
      $("#xf").onsubmit = e => { e.preventDefault(); const f = form(e.target); closeModal(); post(id, "action", f); }; return; }
    if (a === "note") { modal(`<h2>ملاحظة على البلاغ ${esc(c.code || "")}</h2><form id="nf"><label>الملاحظة<textarea name="note" required rows="3"></textarea></label><div class="row"><button class="btn">حفظ</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
      $("#nf").onsubmit = e => { e.preventDefault(); const f = form(e.target); closeModal(); post(id, "note", f); }; return; }
    if (a === "close") { modal(`<h2>${c.verified_ts ? "إغلاق البلاغ" : "إغلاق استثنائي"}</h2>${c.verified_ts ? "" : `<p class="sub">التحقق 24 ساعة ما اكتمل. الإغلاق الاستثنائي يحتاج سببًا ويُسجَّل في سجل البلاغ.</p>`}<form id="cf"><label>ملاحظة الإغلاق${c.verified_ts ? "" : " (سبب الإغلاق الاستثنائي)"}<textarea name="note" ${c.verified_ts ? "" : "required"} rows="3"></textarea></label><div class="row"><button class="btn ${c.verified_ts ? "" : "crit fill"}">إغلاق</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
      $("#cf").onsubmit = e => { e.preventDefault(); const f = form(e.target); closeModal(); f.force = !c.verified_ts; post(id, "close", f); }; }
  });
}

/* ------------------------- side panels: root cause, what-if, inspector brief, maintenance ------------------------- */
const CONF = {high: "ثقة عالية", medium: "ثقة متوسطة", low: "ثقة منخفضة"};
const YN = {need_data: "يحتاج بيانات أكثر", healthy: "سليم: ما فيه اختراق", early_breakthrough: "بدأ الاختراق", breakthrough: "وصل حد التبديل (10%)", fitted: "منحنى الاختراق واضح"};
async function showWhy(fid) {
  const r = await api(`ai/root_cause?facility=${fid}`);
  modal(`<h2>السبب المحتمل والتوصيات</h2><p class="sub">من قواعد المحرك وقراءات الجهاز. الذكاء الاصطناعي ما يخترع أرقام. ${prov("rule")}</p>
  ${r.sensors.map(s => `${r.sensors.length > 1 ? `<h3 class="mono">${esc(s.sensor)}</h3>` : ""}${s.causes.map((c, i) => `<div class="cause ${i ? "" : "top"}"><div class="row"><b>${i + 1} · ${esc(c.title_ar)}</b><span class="tag plain">${CONF[c.confidence] || esc(c.confidence)}</span></div>
  <div class="lbl mt8">الدليل</div><ul>${c.evidence.map(e => `<li>${esc(e)}</li>`).join("")}</ul><div class="lbl">المطلوب</div><ul>${c.recommendations.map(x => `<li>${esc(x.text_ar)}</li>`).join("")}</ul></div>`).join("") || empty("لا توجد أسباب مرجّحة الآن.")}`).join("") || empty("لا توجد أجهزة.")}`);
}
async function showWhatIf(fid) {
  modal(`<h2>ماذا لو؟ ${prov("model", "◇ تقدير")}</h2><p class="sub">نفس معادلات المحرك على آخر ساعة. تقدير، مو قياس.</p><form id="wf">
  <label>نزول كفاءة الإزالة (%)<input name="removal_drop_pct" inputmode="decimal" placeholder="20"></label>
  <label>تغير الحمل الداخل (%)<input name="inlet_change_pct" inputmode="decimal" placeholder="50"></label>
  <label>تأخير تبديل الكربون (ساعة)<input name="delay_h" inputmode="decimal" placeholder="24"></label>
  <button class="btn">احسب</button></form><div id="wo" class="mt" aria-live="polite"></div>`);
  $("#wf").onsubmit = async e => { e.preventDefault(); const f = form(e.target); const q = Object.entries(f).filter(([k, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
    try {
    const r = await api(`ai/what_if?facility=${fid}&${q}`);
    const row = (l, a, b) => `<tr><td>${l}</td><td class="n">${a}</td><td class="n"><b>${b}</b></td></tr>`;
    $("#wo").innerHTML = r.sensors.map(s => `<h3><span class="mono">${esc(s.sensor)}</span> ${prov("model", "◇ تقدير")}</h3><ul>${s.assumptions_ar.map(x => `<li>${esc(x)}</li>`).join("")}</ul>
    <table><thead><tr><th></th><th class="n">الحين</th><th class="n">ماذا لو</th></tr></thead><tbody>${row("بنزين بعد الجهاز (ppb)", vu(num(s.now.benzene_out_ppb, 1)), vu(num(s.what_if.benzene_out_ppb, 1)))}
    ${row("إزالة البنزين", vu(pct(s.now.removal_benzene, 1)), vu(pct(s.what_if.removal_benzene, 1)))}
    ${row("المدخنة mg/m³ (الحد " + num(s.now.permit_voc_mg_m3) + ")", vu("≥ " + num(s.now.stack_voc_out_mg_m3_min, 1)), vu("≥ " + num(s.what_if.stack_voc_out_mg_m3_min, 1)))}
    ${row("الحكم", esc(s.now.status_ar), esc(s.what_if.status_ar))}${row("اختبار المجموع (FID) يقول", s.now.totals_test_says_pass ? "ناجح" : "فاشل", s.what_if.totals_test_says_pass ? "ناجح" : "فاشل")}</tbody></table>
    ${s.now.totals_test_says_pass !== s.what_if.totals_test_says_pass ? `<p class="mt8"><b>في هذا السيناريو يتحول اختبار المجموع من «${s.now.totals_test_says_pass ? "ناجح" : "فاشل"}» إلى «${s.what_if.totals_test_says_pass ? "ناجح" : "فاشل"}».</b></p>` : ""}`).join("") || empty("ما فيه بيانات كافية.");
    } catch (x) { $("#wo").innerHTML = `<div class="errbox">${esc(x.message)}</div>`; } };
}
async function showBrief(fid) {
  const b = await api(`ai/inspector_brief?facility=${fid}`), f = b.facility, h = b.history || {};
  modal(`<h2>موجز المفتش ${prov("derived")}</h2><div class="row"><b>${esc(f.name)}</b><span class="mono">${esc(f.code || "")}</span></div><p class="sub">${esc(f.city)} · ${esc(f.ftype)} · ${esc(f.regulator)}</p>
  ${(b.status_now || []).map(s => `<div class="verdict mt8"><span class="tag plain">${esc(s.status_ar)}</span><div class="vt"><b class="mono">${esc(s.sensor)}</b><span class="why">${esc(s.reason_ar || "")}</span></div></div>`).join("")}
  ${Object.entries(b.top_risks || {}).map(([k, v]) => `<h3 class="mt">أهم المخاطر · <span class="mono">${esc(k)}</span></h3><ol>${v.map(x => `<li>${esc(x)}</li>`).join("")}</ol>`).join("")}
  <table class="kv mt"><tbody><tr><td>بلاغات (الكل · 90 يومًا)</td><td>${vu(num(h.cases_total) + " · " + num(h.cases_90d))}</td></tr><tr><td>إنذارات مبكرة أُرسلت</td><td>${vu(num(h.early_warnings_sent))}</td></tr><tr><td>متوسط زمن التأكيد</td><td>${h.mean_ack_h == null ? "—" : vu(num(h.mean_ack_h, 1), "ساعة")}</td></tr>
  ${(b.open_cases || []).map(c => `<tr><td>بلاغ مفتوح</td><td><a href="#case-${c.id}" class="mono" data-close>${esc(c.code)}</a></td></tr>`).join("")}</tbody></table>
  <h3 class="mt">قائمة التحقق للزيارة</h3><ul>${(b.checklist_ar || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
  <button type="button" class="btn sec mt8" id="brief-ask">اسأل المساعد عن هذه الزيارة</button>`);
  $$("#modal-body a[data-close]").forEach(a => a.addEventListener("click", () => closeModal()));
  $("#brief-ask").onclick = () => { closeModal(); const fab = document.getElementById("mc-fab"); if (fab) fab.click(); };
}
function wireSensor(root = document) {
  $$("[data-why]", root).forEach(b => b.onclick = () => showWhy(b.dataset.why).catch(e => toast(e.message)));
  $$("[data-wif]", root).forEach(b => b.onclick = () => showWhatIf(b.dataset.wif));
  $$("[data-brief]", root).forEach(b => b.onclick = () => showBrief(b.dataset.brief).catch(e => toast(e.message)));
  $$("[data-mstart]", root).forEach(b => b.onclick = () => {
    modal(`<h2>بدء تبديل الكربون</h2><p>التنبيهات بتتوقف لين تنهي التبديل. حوّلوا على الفلتر الاحتياطي أو أوقفوا التعبئة على الخط حسب إجراءاتكم.</p><form id="mf"><label>ملاحظة<input name="note" placeholder="مثال: تحويل على الفلتر الاحتياطي"></label><div class="row"><button class="btn">بدء</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#mf").onsubmit = async e => { e.preventDefault(); try { await api(`sensors/${b.dataset.mstart}/maintenance/start`, {body: form(e.target)}); closeModal(); toast("بدأ وضع الصيانة"); route(); } catch (x) { toast(x.message); } }; });
  $$("[data-mend]", root).forEach(b => b.onclick = () => {
    modal(`<h2>إنهاء تبديل الكربون</h2><p>مِسبار بيراقب 24 ساعة يتأكد إن البنزين بعد الجهاز رجع طبيعي، وأي بلاغ مفتوح ينتقل لمرحلة التحقق.</p><form id="mf"><label>كمية الكربون الجديد (رطل)<input name="carbon_lb" inputmode="decimal" value="5000"></label><label>ملاحظة<input name="note"></label><div class="row"><button class="btn">إنهاء</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#mf").onsubmit = async e => { e.preventDefault(); const f = form(e.target); f.carbon_lb = parseFloat(f.carbon_lb) || null; try { await api(`sensors/${b.dataset.mend}/maintenance/end`, {body: f}); closeModal(); toast("تم تسجيل التبديل"); route(); } catch (x) { toast(x.message); } }; });
  drawCharts();
}

/* ------------------------- single-facility view (4.2) ------------------------- */
async function facMonitor(fid, hours) {
  const fac = await get(`facilities/${fid}`);
  const allCases = await get("cases").catch(() => []);
  const open = allCases.filter(c => c.facility_id === fid && c.status !== "closed").sort((a, b) => (b.level === "purple") - (a.level === "purple") || a.id - b.id);
  const series = await Promise.all(fac.sensors.map(s => api(`sensors/${s.id}/series?hours=${hours}`)));
  const rc = fac.sensors.length ? await api(`ai/root_cause?facility=${fid}`).catch(() => null) : null;
  let out = open.map(c => { const n = nextStep(c);
    return `<div class="actbar ${c.level === "purple" ? "purple" : ""}">${tag(c.level)}<span class="mono"><b>${esc(c.code)}</b></span><span class="tx">${esc(n.txt)}${n.late ? ` — <span class="late">${esc(n.late)}</span>` : ""}</span>
    <div class="row sticky-act">${n.btn ? `<button class="btn" data-cact="${n.btn[0]}" data-cid="${c.id}">${n.btn[1]}</button>` : ""}<a class="btn sec" href="#case-${c.id}">فتح البلاغ</a></div></div>`; }).join("");
  if (!series.length) out += empty(`ما فيه أجهزة مِسبار مركبة بعد. التركيب يتم عن طريق فريق مِسبار وETMA.${can.sensors() && fac.status === "active" ? ` <a href="#fac-${fid}/file">تسجيل جهاز</a>` : ""}`);
  series.forEach(d => {
    const sid = d.sensor.id, L = d.last || {}, S = d.state || {}, st = S.last_status || "none", T = d.thresholds, LH = d.last_hours || [], yn = S.yn || {}, an = S.anomalies || [];
    const H = LH.find(h => h.hint !== "inconclusive") || {}, hints = LH.slice(0, 4).map(h => h.hint), nRed = hints.filter(h => h === "added" || h === "over_limit").length;
    const qcTxt = L.qc_reason === "ok" ? "القراءة صالحة" : (L.qc_reason || "").split(",").map(f => d.flag_ar[f] || f).join("، ") || "—";
    const si = sinceIdx(d.hourly, st);
    const since = si < 0 ? "" : si === 0 ? `طوال الفترة المعروضة (منذ ${dv(d.hourly[0].t)} على الأقل)` : `منذ ${dv(d.hourly[si].t)}`;
    const mbtn = can.maint() ? (S.maintenance ? `<button class="btn" data-mend="${sid}">إنهاء تبديل الكربون</button>` : `<button class="btn sec" data-mstart="${sid}">بدء تبديل الكربون</button>`) : "";
    const causes = ((rc && rc.sensors.find(x => x.sensor === d.sensor.code)) || {}).causes || [], c0 = causes[0];
    const cid = mount(`ch${sid}`, devChart, d.hourly);
    const res = (ok, a, b, ka = "green", kb = "red") => tag(ok ? ka : kb, {[ka]: a, [kb]: b});
    out += `<section class="stack mt" aria-label="الجهاز ${esc(d.sensor.code)}">
    <div class="devhead"><h2>الجهاز <span class="mono" style="font-size:16px">${esc(d.sensor.code)}</span></h2>${d.unit ? `<span class="mut">يراقب <span class="mono">${esc(d.unit.code)}</span> ${esc(d.unit.name)} (${esc(META.utypes[d.unit.utype] || d.unit.utype)})</span>` : ""}
    <span class="mut">آخر قراءة ${dv(d.sensor.last_seen)} · التخفيف ${vu("1:" + num(d.sensor.dilution))}</span><span class="right noprint">${mbtn}</span></div>
    ${verdictStrip(st, MSG[st], S.ai_reason && st !== "green" ? `<b>السبب:</b> ${esc(S.ai_reason)}` : "", since)}
    ${panel(`البنزين قبل الجهاز وبعده · آخر ${(PERIODS.find(p => p[0] * 24 === hours) || [0, `${hours} ساعة`])[1]}`, `${LEG_DEV}<div class="fig h-lg mt8" id="${cid}"></div>
      <p class="cap mt8">متوسط كل ساعة، جزء بالمليار عند الحساس. قيمة المدخنة = القيمة × ${num(d.sensor.dilution)}. لوحتان بمقياسين منفصلين لأن قيمة ما قبل الجهاز أكبر بكثير.</p>`,
      {meta: "ppb عند الحساس", act: prov("sim"), foot: `المصدر: <code>/api/sensors/${sid}/series?hours=${hours}</code> · قراءات محاكاة، قواعد المحرك حقيقية`})}
    ${panel(`كيف صدر الحكم ${H.ts ? `· ساعة ${dv(H.ts)}` : ""}`, `<div class="tbl-wrap"><table><thead><tr><th>المعيار</th><th>القيمة</th><th>الحد</th><th>النتيجة</th></tr></thead><tbody>
      <tr><td>1 · جودة القراءة</td><td>${esc(qcTxt)}</td><td>—</td><td>${res(L.qc_reason === "ok", "صالحة", "غير صالحة", "green", "inconclusive")}</td></tr>
      <tr><td>2 · هل أضاف الجهاز بنزين؟</td><td>${vu("z = " + num(H.z, 1))}</td><td>${vu(num(T.z))} <span class="cap">أكبر من تشويش الحساس</span></td><td>${tag(H.z > T.z ? "red" : "green", {red: "أضاف", green: "لا"})}</td></tr>
      <tr><td>3 · إزالة البنزين</td><td>${vu(pct(H.rem_b, 1))} <span class="cap">التولوين ${vu(pct(H.rem_t, 1))}</span></td><td>${vu(pct(T.removal_warn))}</td><td>${tag(H.rem_b < T.removal_warn ? "yellow" : "green", {yellow: "ضعيفة", green: "سليمة"})}</td></tr>
      <tr><td>4 · حد التصريح</td><td>${vu("≥ " + num(H.voc_mg, 1), "mg/m³")}</td><td>${vu(num(T.permit_voc_mg_m3), "mg/m³")}</td><td>${tag(H.voc_mg > T.permit_voc_mg_m3 ? "red" : "green", {red: "فوق الحد", green: "تحت الحد"})}</td></tr>
      <tr><td>5 · التكرار</td><td>${nRed} من آخر 4 ساعات</td><td>الأحمر من ${T.red_hours}</td><td>${tag(st)}</td></tr></tbody></table></div>
      ${H.totals_pass != null ? `<p class="mt12">ما يقوله اختبار المجموع (FID) لهذه الساعة: <b>«${H.totals_pass ? "ناجح" : "فاشل"}»</b>${H.rem_t != null && H.rem_b != null ? ` · إزالة التولوين ${vu(pct(H.rem_t, 1))} مقابل إزالة البنزين ${vu(pct(H.rem_b, 1))}. مِسبار يقيس البنزين وحده.` : ""}</p>` : ""}
      ${H.z < 0 ? `<p class="cap">z السالب يعني أن البنزين بعد الجهاز أقل من قبله.</p>` : ""}`, {act: prov("rule"), foot: "نفس الخطوات التي يمشي عليها المحرك كل ساعة"})}
    <div class="g3">
    ${panel("حالة الكربون", `<div class="metric"><div class="v">${vu(yn.ratio_now == null ? "—" : pct(yn.ratio_now, 1))}</div><div class="l">البنزين الخارج من الداخل (اختراق الكربون)</div></div>
      <div class="mt8">${tmeter(yn.ratio_now, 0.5, [0.05, T.yn_target], "حد التبديل · المقياس 0–50%")}</div>
      <table class="kv mt8"><tbody><tr><td>الحالة</td><td>${YN[yn.status] || "—"}</td></tr>
      <tr><td>Yoon–Nelson</td><td>${yn.hours_left != null ? `باقي تقريبًا <b>${yn.hours_left < 1 ? "أقل من ساعة" : vu(num(yn.hours_left), "ساعة")}</b> لين 10%` : "ما فيه منحنى اختراق كافي بعد (الكربون سليم)"}${yn.fit ? ` · ${vu("R² = " + num(yn.fit.r2, 2))}` : ""}</td></tr>
      <tr><td>منذ آخر تبديل</td><td>${yn.hours_since_change != null ? vu(num(yn.hours_since_change), "ساعة") : "—"}${S.last_change ? ` · ${dv(S.last_change)}` : ""}</td></tr></tbody></table>`, {act: prov("derived")})}
    ${panel("السبب المحتمل", c0 ? `<b>${esc(c0.title_ar)}</b> <span class="tag plain">${CONF[c0.confidence] || esc(c0.confidence)}</span><ul class="mt8">${c0.evidence.map(e => `<li>${esc(e)}</li>`).join("")}</ul>
      ${c0.recommendations[0] ? `<p><b>المطلوب:</b> ${esc(c0.recommendations[0].text_ar)}</p>` : ""}` : empty("لا توجد أسباب مرجّحة الآن.", true),
      {act: prov("rule"), foot: `<div class="row noprint"><button class="btn sm sec" data-why="${d.sensor.facility_id}">كل الأسباب والتوصيات (${causes.length})</button><button class="btn sm sec" data-wif="${d.sensor.facility_id}">ماذا لو؟</button></div>`})}
    ${panel(`حالات غير طبيعية (${an.length})`, an.length ? `<div class="gap8">${an.slice().reverse().map(a => `<div><div class="row"><b>${esc(a.type_ar)}</b>${sevTag(a.severity, SEV[a.severity] || a.severity)}</div>
      <div class="cap">${vu(num(a.hours), "ساعة")} حتى ${dv(a.end)}${a.benzene_max_ppb != null ? ` · أعلى ${vu(num(a.benzene_max_ppb, 1), "ppb")}` : ""}${a.robust_z != null ? ` · ${vu("z=" + num(a.robust_z, 1))}` : ""}</div></div>`).join("")}</div>` : empty("ما فيه شي غير طبيعي.", true),
      {act: prov("model", "◇ اكتشاف بالذكاء الاصطناعي")})}
    </div>
    <div class="strip">
      <div class="it"><span class="l">بنزين قبل الجهاز · آخر دورة ${L.ts ? vu(L.ts.slice(11, 16)) : ""}</span><span class="v">${vu(num(L.b0, 1), "ppb")}</span></div>
      <div class="it"><span class="l">بنزين بعد الجهاز · آخر دورة ${L.ts ? vu(L.ts.slice(11, 16)) : ""}</span><span class="v">${vu(num(L.b1, 1), "ppb")}</span></div>
      <div class="it"><span class="l">إزالة البنزين · متوسط 24 ساعة</span><span class="v">${vu(pct(L.benz_rem24, 1))}</span><small>حد الإنذار ${vu(pct(T.removal_warn))}</small></div>
      <div class="it"><span class="l">إزالة التولوين · آخر دورة</span><span class="v">${vu(pct(L.tol_removal, 1))}</span><small>ما يراه اختبار المجموع</small></div></div>
    ${panel("سجل تبديل الكربون", d.maintenance.length ? `<div class="tbl-wrap"><table><thead><tr><th>البداية</th><th>النهاية</th><th class="n">الكربون (رطل)</th><th>ملاحظة</th></tr></thead><tbody>${d.maintenance.map(m => `<tr><td>${dv(m.start_ts)}</td><td>${dv(m.end_ts)}</td><td class="n">${num(m.carbon_lb)}</td><td>${esc(m.note)}</td></tr>`).join("")}</tbody></table></div>`
      : empty(`لا توجد عمليات تبديل مسجّلة في مِسبار لهذا الجهاز.${d.unit && d.unit.last_change ? ` آخر تبديل في بيانات الوحدة: ${dv(d.unit.last_change)}${d.unit.carbon_lb ? ` · ${vu(num(d.unit.carbon_lb), "رطل")}` : ""}${d.unit.change_days ? ` · جدول التبديل كل ${num(d.unit.change_days)} يومًا` : ""}` : ""}`),
      {meta: `الجهاز ${esc(d.sensor.code)}${d.unit ? ` · الوحدة ${esc(d.unit.code)}` : ""}`, act: mbtn ? `<span class="noprint">${mbtn}</span>` : "", foot: "بعد «إنهاء تبديل الكربون» يراقب مِسبار 24 ساعة، وأي بلاغ مفتوح ينتقل لمرحلة التحقق"})}
    </section>`;
  });
  return {html: out, fac, open};
}

/* ------------------------- pages: home / overview ------------------------- */
const PERIODS = [[1, "24 ساعة"], [3, "72 ساعة"], [7, "7 أيام"], [30, "30 يومًا"]];
const OV = {fac: "all", days: 7, perf: null}, FV = {days: 3};
async function pageHome() {
  const r = role();
  if (OPS.includes(r)) return pageOverview();
  const f = ME.facility;
  if (!f || f.status !== "active") {
    const rej = f && f.status === "rejected";
    return shell("home", "حالة الطلب", `<div class="g84"><section class="panel"><div class="ph"><h2>طلب الانضمام</h2><span class="act">${tag(f ? f.status : "pending", FST)}</span></div><div class="pb">
    <p>منشأتك: <b>${esc(f && f.name)}</b>${f ? ` · رقم الطلب ${vu("#" + f.id)}` : ""}</p>
    ${rej ? `<div class="errbox"><b>سبب الرفض:</b> ${esc(f.reject_reason)}</div>` : `<p class="mut">جمعية ETMA تراجع الطلب. بعد القبول يصير لمنشأتك رقم، ويتجدول مسح الموقع وتركيب مِسبار.</p>`}
    <ol class="tracker mt">${["مراجعة الطلب والاتفاق", "مسح الموقع وفتحات العينات", "التركيب والمعايرة والمقارنة بالمختبر", "أسبوع الأساس ثم التشغيل"].map((s, i) => `<li class="${i === 0 && !rej ? "cur" : ""}">${s}${i === 0 && !rej ? ` <span class="tag t-pending">الخطوة الحالية</span>` : ""}</li>`).join("")}</ol></div></section></div>`, {sim: false});
  }
  const fid = f.id, hours = FV.days * 24;
  const m = await facMonitor(fid, hours);
  await shell("home", "نظرة عامة", m.html, {controls: `<span class="inl"><span class="lbl">المنشأة</span> <b>${esc(m.fac.name.split(" — ")[0])}</b> <span class="mono">${esc(m.fac.code || "")}</span></span>${segm("fv-per", PERIODS, FV.days, "الفترة")}`});
  wireSensor(); wireCaseActs($("#main"), m.open);
  onSeg("fv-per", v => { FV.days = +v; route(); });
  autoRefresh();
}
async function pageOverview() {
  const [o, pri, rep, notes] = await Promise.all([get("overview"), get("ai/prioritize").catch(() => null), get(`ai/report?days=${OV.days}`).catch(() => null), get("notifications").catch(() => [])]);
  const r = role();
  if (OV.fac !== "all" && !o.facilities.find(f => f.id === +OV.fac)) OV.fac = "all";
  const controls = `<label class="inl"><span class="lbl">المنشأة</span><select id="ov-fac" aria-label="المنشأة"><option value="all">كل المنشآت (${o.facilities.length})</option>${o.facilities.map(f => `<option value="${f.id}" ${String(OV.fac) === String(f.id) ? "selected" : ""}>${esc(f.name.split(" — ")[0])} — ${esc(f.code || "")}</option>`).join("")}</select></label>${segm("ov-per", PERIODS, OV.days, "الفترة")}`;
  const wireCtl = () => { $("#ov-fac").onchange = e => { OV.fac = e.target.value; route(); }; onSeg("ov-per", v => { OV.days = +v; route(); }); };
  if (OV.fac !== "all") {
    const m = await facMonitor(+OV.fac, OV.days * 24);
    await shell("home", "نظرة عامة", m.html, {controls});
    wireCtl(); wireSensor(); wireCaseActs($("#main"), m.open); autoRefresh(); return;
  }
  const repF = {}; ((rep && rep.facilities) || []).forEach(x => repF[x.facility.id] = x);
  const sens = []; o.facilities.forEach(f => f.sensors.forEach(s => { const rs = ((repF[f.id] || {}).sensors || []).find(x => x.sensor === s.code); sens.push({f, s, rs}); }));
  const withDev = o.facilities.filter(f => f.sensors.length).length;
  // most urgent SLA state among open cases
  const oc = o.open_cases, urg = oc.some(c => c.esc_regulator) ? "جاهز للجهة الرقابية" : oc.some(c => c.esc_manager && !c.ack_ts) ? "تجاوز مهلة التأكيد · صُعّد للمدير" : oc.some(c => c.status === "open") ? "بانتظار تأكيد الاستلام" : oc.length ? "قيد المعالجة" : "لا بلاغات مفتوحة";
  const strip = `<div class="strip" role="list">
    <a class="it" role="listitem" href="#facilities"><span class="l">منشآت مفعّلة</span><span class="v">${o.counts.active}</span><small>${withDev} بجهاز مِسبار · ${o.counts.active - withDev} بانتظار التركيب</small></a>
    <a class="it ${o.counts.open ? "alert" : ""}" role="listitem" href="#cases"><span class="l">بلاغات مفتوحة</span><span class="v">${o.counts.open}</span><small>${urg}</small></a>
    <div class="it ${o.counts.warn ? "warn" : ""}" role="listitem"><span class="l">إنذارات مبكرة الآن</span><span class="v">${o.counts.warn}</span><small>منشآت في الحالة الصفراء</small></div>
    <a class="it" role="listitem" href="#facilities"><span class="l">طلبات انضمام</span><span class="v">${o.counts.pending}</span><small>${o.counts.pending ? "تنتظر المراجعة" : "لا طلبات تنتظر المراجعة"}</small></a>
    <div class="it" role="listitem"><span class="l">متوسط زمن إغلاق البلاغ</span><span class="v">${o.mean_close_h != null ? vu(num(o.mean_close_h, 1), "ساعة") : "—"}</span><small>${o.mean_close_h != null ? "" : "لا بلاغات مغلقة بعد · "}مهلة الرفع للجهة الرقابية 72 ساعة</small></div></div>`;
  const board = panel("حالة المنشآت", `<div class="tbl-wrap"><table class="board cards"><thead><tr><th>المنشأة</th><th class="wrap">الحالة الآن</th><th class="wrap">اختراق الكربون</th><th class="wrap n">إزالة البنزين 24س</th><th class="n">بلاغات</th><th class="wrap">الحالة كل ساعة · بنزين بعد الجهاز (P1)</th></tr></thead><tbody>
    ${o.facilities.map(f => { const s = f.sensors[0], rs = s && ((repF[f.id] || {}).sensors || []).find(x => x.sensor === s.code); const ch = rs && rs.chart_hourly || [];
      return `<tr class="${f.worst === "red" || f.worst === "purple" ? "hl" : ""}"><td class="fname" data-l="المنشأة"><b><a href="#fac-${f.id}">${esc(f.name)}</a></b><small><span class="mono">${esc(f.code || "—")}</span> · ${esc(f.city)} · ${esc(f.ftype)}${s ? ` · <span class="mono">${esc(s.code)}</span>` : ""}</small></td>
      <td data-l="الحالة الآن">${tag(s ? s.status : f.worst)}${rs && rs.reason_ar ? `<span class="why">${esc(rs.reason_ar)}</span>` : ""}</td>
      <td data-l="اختراق الكربون">${s ? `<b>${vu(pct(s.ai_p, 1))}</b>${rs && rs.yn ? ` <span class="cap">${YN[rs.yn.status] || ""}</span>` : ""}${tmeter(s.ai_p, 0.5, [0.05, 0.10], "المقياس 0–50%")}` : "—"}</td>
      <td class="n" data-l="إزالة البنزين 24س">${s ? vu(pct(s.benz_rem24, 1)) : "—"}</td>
      <td class="n" data-l="بلاغات">${f.open_cases ? `<a href="#cases" class="bad"><b>${f.open_cases}</b></a>` : "0"}</td>
      <td data-l="الحالة كل ساعة">${s ? `${ribbon(ch)}${sparkSvg(ch)}${ch.length ? `<div class="axis" style="width:150px"><span>${esc(tlab(ch[0].t))}</span><span>${esc(tlab(ch[ch.length - 1].t))}</span></div>` : ""}`
        : `${ribbon(null)}<div class="cap">لم يُركّب جهاز مِسبار بعد${can.sensors() ? ` · <a href="#fac-${f.id}/file">تسجيل جهاز</a>` : ""}</div>`}</td></tr>`; }).join("") || `<tr><td colspan="6">${empty("لا توجد منشآت مفعّلة.")}</td></tr>`}</tbody></table></div>`,
    {pad: false, meta: "كل خانة في الشريط = ساعة", act: `<a href="#facilities" class="btn sm sec">كل المنشآت</a>`, foot: `المصدر: <code>/api/overview</code> و <code>/api/ai/report?days=${OV.days}</code> · قراءات محاكاة، قواعد حقيقية · نسبة الاختراق بمتوسط 6 ساعات`});
  // operating performance (selected device)
  const perfList = sens.filter(x => x.rs), cur = perfList.find(x => x.s.code === OV.perf) || perfList[0];
  let perf = "";
  if (cur) {
    const rs = cur.rs, [ser, hist] = await Promise.all([get(`sensors/${cur.s.id}/series?hours=1`).catch(() => null), get(`ai/history?facility=${cur.f.id}`).catch(() => null)]);
    const T = ser ? ser.thresholds : {}, hb = rs.hours_by_status || {}, tot = rs.hours_total || 0;
    const order = ["green", "yellow", "red", "purple", "inconclusive", "maintenance"].filter(k => hb[k]);
    const NM = {green: "سليم", yellow: "إنذار مبكر", red: "بلاغ", purple: "طوارئ", inconclusive: "غير حاسم", maintenance: "صيانة"};
    const pid = mount("perfch", devChart, rs.chart_hourly || []);
    const types = [...new Set((rs.anomalies_now || []).map(a => a.type_ar))];
    perf = panel(`أداء التشغيل <span class="mut" style="font-weight:400;font-size:13px">آخر ${PERIODS.find(p => p[0] === OV.days)[1]} · الجهاز <span class="mono">${esc(rs.sensor)}</span> · ${vu(num(tot))} ساعة مقيّمة</span>`,
      `<div class="g84" style="gap:16px"><div>${LEG_DEV}<div class="fig h-md mt8" id="${pid}"></div></div><div class="gap8">
      <div><div class="lbl">توزيع الساعات حسب الحالة</div><div class="stackbar mt8" role="img" aria-label="توزيع الساعات">${order.map(k => `<i style="width:${hb[k] / tot * 100}%;background:${STC[k]}" title="${NM[k]}"></i>`).join("")}</div>
      <div class="legend mt8">${order.map(k => `<span><i class="sq" style="--c:${STC[k]}"></i>${NM[k]} ${vu(num(hb[k]))} س · ${vu(pct(hb[k] / tot, 1))}</span>`).join("")}</div></div>
      <div class="g2" style="gap:12px">
      <div class="metric"><div class="l">متوسط إزالة البنزين</div><div class="v" style="font-size:22px">${vu(pct(rs.removal_benzene_mean, 1))}</div><div class="cap">أدنى ساعة ${vu(pct(rs.removal_benzene_min, 1))}${T.removal_warn != null ? ` · الإنذار تحت ${vu(pct(T.removal_warn))}` : ""}</div></div>
      <div class="metric"><div class="l">أعلى قيمة للمدخنة</div><div class="v" style="font-size:22px;${T.permit_voc_mg_m3 != null && rs.stack_voc_max_mg_m3 > T.permit_voc_mg_m3 ? "color:var(--st-red)" : ""}">${vu("≥ " + num(rs.stack_voc_max_mg_m3, 1), "mg/m³")}</div><div class="cap">${T.permit_voc_mg_m3 != null ? `حد التصريح ${vu(num(T.permit_voc_mg_m3), "mg/m³")}` : ""}</div></div>
      <div class="metric"><div class="l">حالات غير طبيعية نشطة</div><div class="v" style="font-size:22px">${(rs.anomalies_now || []).length}</div><div class="cap">${esc(types.join(" · ")) || "—"}</div></div>
      <div class="metric"><div class="l">إنذارات مبكرة أُرسلت</div><div class="v" style="font-size:22px">${hist ? num(hist.early_warnings_sent) : "—"}</div><div class="cap">من سجل المنشأة</div></div></div></div></div>`,
      {act: `${perfList.length > 1 ? `<select id="ov-perf" aria-label="الجهاز" style="width:auto;margin:0">${perfList.map(x => `<option ${x === cur ? "selected" : ""}>${esc(x.s.code)}</option>`).join("")}</select>` : ""}${prov("sim")}`,
       foot: `المصدر: <code>/api/ai/report?days=${OV.days}</code> و <code>/api/ai/history</code> · قيمة المدخنة حد أدنى من البنزين والتولوين × التخفيف ${num(ser ? ser.sensor.dilution : null)}`});
  }
  const NMs = {green: "أخضر", yellow: "أصفر", red: "أحمر", purple: "طوارئ", inconclusive: "غير حاسم", maintenance: "صيانة", none: "—"};
  const PC = ["#0B2233", "#0E6B7A", "#5C8F96", "#8A9BAA", "#C5CAC4"];
  const prio = pri && pri.order.length ? `<p class="cap">${esc(pri.method_ar)}</p>${pri.order.map(x => { const P = x.parts || {};
    const parts = [["status", `الحالة (${NMs[x.status] || x.status})`], ["breakthrough", "اختراق الكربون"], ["anomalies", "حالات غير طبيعية"], ["repeat_cases_90d", "تكرار البلاغات (90 يومًا)"], ["slow_response", "بطء الاستجابة"]];
    return `<div class="mt12" style="border-top:1px solid var(--line-soft);padding-top:12px"><div class="row"><span class="tag plain" style="background:var(--navy-900);color:#fff">${x.rank}</span><b>${esc(x.facility.name.split(" — ")[0])}</b><span class="right">${vu(`<b style="font-size:20px">${x.risk_score}</b> / 100`)}</span></div>
    <div class="row mt8"><span class="mono">${esc(x.sensor)}</span>${tag(x.status)}</div>
    <div class="parts mt8" role="img" aria-label="درجة الخطر ${x.risk_score} من 100">${parts.map(([k], i) => P[k] ? `<i style="width:${P[k]}%;background:${PC[i]}"></i>` : "").join("")}<i style="flex:1;background:var(--sunken)"></i></div>
    <div class="cap mt8">${parts.map(([k, l], i) => `<span style="display:inline-flex;gap:4px;align-items:center;margin-inline-end:10px"><i style="width:8px;height:8px;background:${PC[i]};display:inline-block"></i>${l} ${vu(num(P[k] || 0))}</span>`).join("")}</div>
    <p class="mt8" style="font-size:13px"><b>السبب:</b> ${esc(x.reason_ar || "—")}</p>
    <p class="cap">الاختراق ${vu(pct(x.breakthrough_ratio, 1))} · Yoon–Nelson: ${x.hours_left_to_10pct != null ? `باقٍ ${vu(num(x.hours_left_to_10pct, 1), "ساعة")} حتى 10%` : "لا تقدير"}</p>
    <div class="row noprint"><button class="btn sm sec" data-brief="${x.facility.id}">موجز المفتش</button><button class="btn sm sec" data-why="${x.facility.id}">السبب والتوصيات</button></div></div>`; }).join("")}`
    : empty("لا توجد أجهزة للترتيب.");
  const casesP = oc.length ? oc.map(c => `<div style="border-bottom:1px solid var(--line-soft);padding:10px 0"><div class="row"><a class="mono" href="#case-${c.id}"><b>${esc(c.code)}</b></a>${tag(c.level)}${tag(c.status, CST)}</div>
    <div class="cap">${esc((c.fname || "").split(" — ")[0])}</div><p style="font-size:13px;margin:6px 0">${esc(c.summary)}</p>${casePath(c)}
    <div class="cap mt8">فُتح ${dv(c.opened_ts)} · التصعيد: ${escTxt(c)}${c.esc_regulator ? "" : ` · الرفع للجهة الرقابية ${dv(addH(c.opened_ts, 72))}${CLOCK ? ` (بعد ${vu(dur(hDiff(addH(c.opened_ts, 72), CLOCK)))})` : ""}`}</div></div>`).join("") : empty("لا توجد بلاغات مفتوحة.");
  const events = notes.length ? `<ul class="timeline">${notes.slice(0, 5).map(n => `<li>${tag(n.level)} <span style="font-size:13px">${esc(n.text)}</span><small>${dv(n.ts)}${n.case_id ? ` · <a href="#case-${n.case_id}">البلاغ</a>` : ""}</small></li>`).join("")}</ul>` : empty("لا توجد أحداث.");
  const joins = panel("طلبات الانضمام", o.pending.length ? `<div class="tbl-wrap"><table class="cards"><thead><tr><th>المنشأة</th><th>السجل التجاري</th><th>المدينة</th><th>النشاط</th><th>الجهة الرقابية</th><th>التاريخ</th><th></th></tr></thead><tbody>
    ${o.pending.map(f => `<tr><td data-l="المنشأة"><b>${esc(f.name)}</b></td><td data-l="السجل التجاري" class="mono">${esc(f.cr_number)}</td><td data-l="المدينة">${esc(f.city)}</td><td data-l="النشاط">${esc(f.ftype)}</td><td data-l="الجهة الرقابية">${esc(f.regulator)}</td><td data-l="التاريخ">${dv(f.created_at)}</td>
    <td>${can.approve() ? `<div class="row"><button class="btn sm" data-appr="${f.id}">قبول</button><button class="btn sm crit" data-rej="${f.id}">رفض</button></div>` : ""}</td></tr>`).join("")}</tbody></table></div>`
    : empty(`لا توجد طلبات تنتظر المراجعة. تظهر الطلبات هنا مع القبول والرفض${can.approve() ? "" : " (ETMA والمدير)"}.`), {pad: !o.pending.length, act: `<a href="#facilities" class="btn sm sec">سجل الطلبات في المنشآت</a>`});
  await shell("home", "نظرة عامة", `${strip}<div class="g84 mt"><div class="stack">${board}${perf}</div><div class="stack">
    ${panel("أولويات التفتيش", prio, {act: prov("model", "◇ ترتيب بالذكاء الاصطناعي")})}
    ${panel(`البلاغات المفتوحة (${oc.length})`, casesP, {act: `<a href="#cases" class="btn sm sec">إدارة البلاغات</a>`})}
    ${panel("آخر الأحداث", events, {act: `<button type="button" class="btn sm link" id="ov-notes">كل الإشعارات</button>`})}</div></div>
    <div class="mt">${joins}</div>`, {controls});
  wireCtl(); wireSensor(); wireApprovals();
  if ($("#ov-perf")) $("#ov-perf").onchange = e => { OV.perf = e.target.value; route(); };
  $("#ov-notes").onclick = () => showNotifications();
  autoRefresh();
}
function wireApprovals(root = document) {
  $$("[data-appr]", root).forEach(b => b.onclick = async () => { b.disabled = true; try { const x = await api(`facilities/${b.dataset.appr}/approve`, {body: {}}); toast("تم القبول: " + x.code); route(); } catch (e) { toast(e.message); b.disabled = false; } });
  $$("[data-rej]", root).forEach(b => b.onclick = () => { modal(`<h2>رفض الطلب</h2><p class="sub">يظهر السبب لمقدّم الطلب في صفحة حالة الطلب.</p><form id="rf"><label>السبب<input name="reason" required></label><div class="row"><button class="btn crit fill">رفض</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#rf").onsubmit = async e => { e.preventDefault(); try { await api(`facilities/${b.dataset.rej}/reject`, {body: form(e.target)}); closeModal(); route(); } catch (x) { toast(x.message); } }; });
}
/* ------------------------- EPA station (real data) + AI ------------------------- */
/* Station chart: benzene (solid), toluene (muted), spike threshold (dashed red), station-hour line, 6 h forecast (dashed indigo + 80% range + ◆),
   later validation (hollow ring, clipped with an arrow when above the axis), hatched gaps, wind lane (arrows every 3 h, speed bars). */
function stChart(el, d, opt = {}) {
  const draw = () => {
    const W = el.clientWidth, H = el.clientHeight; if (!W || !H) return;
    const S = d.series || [], f = d.forecast || {}, thr = d.spike_threshold_ppb, fc = f.forecast_6h_ppb, truth = d.truth_next_6h_max_ppb;
    if (!S.length) { el.innerHTML = `<div class="empty">لا توجد قراءات.</div>`; return; }
    const p = {l: 44, r: 16, t: 14}, windH = 46, axisH = 18, ch = H - p.t - axisH - windH - 10;
    const T0 = tms(S[0].t), TS = tms(d.station_time), TN = TS + 6 * 3600000;
    const X = t => p.l + (t - T0) / Math.max(1, TN - T0) * (W - p.l - p.r), hw = (W - p.l - p.r) / Math.max(1, (TN - T0) / 3600000);
    const vals = S.map(s => s.benzene).filter(v => v != null);
    const ymax = niceMax(Math.max(thr * 1.4, ...vals, fc ? fc.range_80pct[1] : 0) * 1.08);
    const Y = v => p.t + ch - Math.min(v, ymax) / ymax * ch;
    let s = `<defs><pattern id="hx-${el.id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#C5CAC4" stroke-width="2"/></pattern></defs>`;
    [0, .25, .5, .75, 1].forEach(k => { const v = ymax * k; s += `<line x1="${p.l}" x2="${W - p.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="${k ? "#E6E8E4" : "#C5CAC4"}"/><text x="${p.l - 6}" y="${Y(v) + 4}" font-size="10.5" fill="#5F6B74" text-anchor="end">${fmtTick(v)}</text>`; });
    s += `<rect x="${X(TS)}" y="${p.t}" width="${X(TN) - X(TS)}" height="${ch}" fill="#F1F1FA"/><text x="${(X(TS) + X(TN)) / 2}" y="${p.t + 12}" font-size="10.5" fill="#4B4FA3" text-anchor="middle" direction="rtl">◇ توقع</text>`;
    // gaps: runs of missing benzene
    for (let i = 0; i < S.length; i++) if (S[i].benzene == null) { let j = i; while (j + 1 < S.length && S[j + 1].benzene == null) j++;
      const a = X(tms(S[i].t)) - hw / 2, b = X(tms(S[j].t)) + hw / 2; s += `<rect x="${Math.max(p.l, a)}" y="${p.t}" width="${Math.min(X(TS), b) - Math.max(p.l, a)}" height="${ch}" fill="url(#hx-${el.id})"/>`; i = j; }
    const path = k => { let d2 = "", pen = false; S.forEach(r => { const v = r[k]; if (v == null) { pen = false; return; } d2 += (pen ? "L" : "M") + X(tms(r.t)).toFixed(1) + "," + Y(v).toFixed(1); pen = true; }); return d2; };
    s += `<line x1="${p.l}" x2="${W - p.r}" y1="${Y(thr)}" y2="${Y(thr)}" stroke="#B23A2F" stroke-width="1.4" stroke-dasharray="6 4"/><text x="${p.l + 4}" y="${Y(thr) - 5}" font-size="10.5" font-weight="600" fill="#B23A2F" direction="rtl" text-anchor="end">حد الارتفاع ${num(thr, 2)}</text>`;
    s += `<path d="${path("toluene")}" fill="none" stroke="#A3AB86" stroke-width="1.4"/><path d="${path("benzene")}" fill="none" stroke="#0E6B7A" stroke-width="2.4"/>`;
    const last = S[S.length - 1], x0 = X(TS), x6 = X(TN);
    if (fc) { const y0 = last.benzene != null ? Y(last.benzene) : Y(fc.value);
      s += `<polygon points="${x0},${y0} ${x6},${Y(fc.range_80pct[1])} ${x6},${Y(fc.range_80pct[0])}" fill="#4B4FA3" fill-opacity=".14"/>
      <line x1="${x0}" y1="${y0}" x2="${x6}" y2="${Y(fc.value)}" stroke="#4B4FA3" stroke-width="2" stroke-dasharray="5 4"/>
      <rect x="${x6 - 5}" y="${Y(fc.value) - 5}" width="10" height="10" fill="#4B4FA3" transform="rotate(45 ${x6} ${Y(fc.value)})"/>`; }
    if (opt.truth && truth != null) { const xr = x6 - 14;
      if (truth > ymax) s += `<circle cx="${xr}" cy="${p.t + 7}" r="6" fill="#fff" stroke="#13222D" stroke-width="2"/><path d="M${xr - 4} ${p.t + 22} L${xr} ${p.t + 16} L${xr + 4} ${p.t + 22}" fill="none" stroke="#13222D" stroke-width="1.6"/><text x="${xr - 10}" y="${p.t + 11}" font-size="10.5" font-weight="600" fill="#13222D" text-anchor="end">${num(truth, 2)} ↑</text>`;
      else s += `<circle cx="${xr}" cy="${Y(truth)}" r="6" fill="#fff" stroke="#13222D" stroke-width="2"/><text x="${xr - 10}" y="${Y(truth) + 4}" font-size="10.5" font-weight="600" fill="#13222D" text-anchor="end">${num(truth, 2)}</text>`; }
    s += `<line x1="${x0}" x2="${x0}" y1="${p.t - 6}" y2="${p.t + ch + windH + axisH}" stroke="#13222D" stroke-width="1.5"/>`;
    // x labels
    for (let k = 0; k <= 6; k++) { const t = T0 + k * (TS - T0) / 6; const lab = new Date(t).toISOString().slice(5, 16).replace("T", " ");
      s += `<text x="${X(t)}" y="${p.t + ch + 14}" font-size="10.5" fill="#5F6B74" text-anchor="${k === 0 ? "start" : "middle"}">${lab}</text>`; }
    s += `<text x="${x6}" y="${p.t + ch + 14}" font-size="10.5" fill="#4B4FA3" text-anchor="end">+6h</text>`;
    // wind lane
    const wy = p.t + ch + axisH + 6, ws = S.map(r => r.wind_speed).filter(v => v != null), wmax = Math.max(1, ...ws);
    s += `<line x1="${p.l}" x2="${X(TS)}" y1="${wy + windH - 8}" y2="${wy + windH - 8}" stroke="#E6E8E4"/><text x="${p.l - 6}" y="${wy + 14}" font-size="10" fill="#5F6B74" text-anchor="end">m/s</text>`;
    S.forEach((r, i) => { const x = X(tms(r.t)); if (r.wind_speed != null) { const h = r.wind_speed / wmax * 16; s += `<rect x="${x - hw * .3}" y="${wy + windH - 8 - h}" width="${Math.max(1, hw * .6)}" height="${h}" fill="#C5CAC4"/>`; }
      if (i % 3 === 0 && r.wind_dir != null) s += `<g transform="translate(${x},${wy + 10}) rotate(${(r.wind_dir + 180) % 360})"><path d="M0 -7 L0 7 M-3.5 3 L0 7 L3.5 3" fill="none" stroke="#46545E" stroke-width="1.5"/></g>`; });
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="direction:ltr" role="img" aria-label="البنزين في المحطة آخر 72 ساعة مع توقع 6 ساعات وحد الارتفاع وشريط الرياح">${s}</svg>`;
  };
  observe(el, draw);
}
let STATION_AT = null;   // hour picked on the slider (null = follow the demo clock)
const H0 = Date.UTC(2025, 0, 1);
const hIdx = iso => Math.round((Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10), +iso.slice(11, 13)) - H0) / 3600000);
const hIso = i => new Date(H0 + i * 3600000).toISOString().slice(0, 13) + ":00:00";
const SECS = ["N-NE", "NE-E", "E-SE", "SE-S", "S-SW", "SW-W", "W-NW", "NW-N"];
const secOf = deg => deg == null ? null : SECS[Math.floor(((deg % 360) + 360) % 360 / 45)];
const ATYPE = {spike: "قفزة مفاجئة", drift: "ارتفاع تدريجي", stuck: "قراءة متجمدة", zero_run: "أصفار متتالية", ratio: "نسبة بنزين/تولوين غير معتادة", missing: "بيانات ناقصة", pattern: "نمط غير معتاد"};
const AHINT = {spike: "البنزين أعلى بكثير من المعتاد لنفس الساعة", drift: "صعود بطيء على مدى أيام", ratio: "بصمة مختلفة: مصدر آخر أو مشكلة في قناة التولوين", pattern: "مجموعة القراءات غير مألوفة مقارنة بالسجل",
  missing: "3 ساعات أو أكثر بلا قراءات", stuck: "نفس القيمة تتكرر 3 ساعات أو أكثر", zero_run: "6 ساعات أو أكثر من الصفر بالضبط"};
const AGROUP = {pol: ["spike", "drift", "ratio", "pattern"], dq: ["missing", "stuck", "zero_run"]};
const HZ = {"3h": "3 ساعات", "6h": "6 ساعات", "12h": "12 ساعة"};
const WIF = {sector: null, calm: false};
const sevColor = s => s === "high" ? "#B23A2F" : s === "medium" ? "#D9A400" : "#8C969D";
async function pageStation(tab = "monitor") {
  if (tab === "sim" && !can.demo()) tab = "monitor";
  if (!["monitor", "anomalies", "model", "sim"].includes(tab)) tab = "monitor";
  const q = STATION_AT ? `?at=${STATION_AT}` : "";
  const [d, mc] = await Promise.all([get("ai/station" + q), get("ai/model_card").catch(() => ({}))]);
  const tabs = [["monitor", "المراقبة"], ["anomalies", "الحالات غير الطبيعية"], ["model", "أداء النموذج والتحقق"], ...(can.demo() ? [["sim", "محاكاة التشغيل"]] : [])]
    .map(([k, l]) => `<a class="tab ${k === tab ? "on" : ""}" ${k === tab ? 'aria-current="page"' : ""} href="#station${k === "monitor" ? "" : "/" + k}">${l}${k === "anomalies" ? ` <span class="cnt">${d.anomalies_7d.length}</span>` : ""}${k === "sim" ? ` <span class="note">(المدير وETMA)</span>` : ""}</a>`).join("");
  const body = tab === "anomalies" ? stAnomalies(d, mc) : tab === "model" ? stModel(mc) : tab === "sim" ? await stSim(d) : stMonitor(d);
  await shell("station", "محطة الرصد", body, {tabs, sim: tab === "sim"});
  if (tab === "monitor") wireMonitor(d);
  if (tab === "sim") wireSim();
  drawCharts();
  autoRefresh();
}
function stMonitor(d) {
  const f = d.forecast || {}, R = f.risk || {}, S = d.series || [], last = S[S.length - 1] || {};
  const stTxt = {quiet: f.warning ? "إنذار مبكر: الذكاء الاصطناعي يتوقع ارتفاع البنزين" : "هادئ: ما فيه ارتفاع متوقع", spike_now: "البنزين مرتفع الحين", recent_spike: "صار ارتفاع خلال آخر 6 ساعات", no_data: "ما فيه قراءة هالساعة"}[f.state];
  const lvl = f.state === "spike_now" ? "red" : f.warning ? "yellow" : f.state === "no_data" ? "inconclusive" : "green";
  const LVS = {green: "هادئ", yellow: "إنذار مبكر", red: "ارتفاع", inconclusive: "لا بيانات"};
  const a = hIdx(d.range.start), b = hIdx(d.range.end), cur = hIdx(d.station_time);
  const months = [0, 3, 6, 9].map(m => { const i = hIdx(new Date(Date.UTC(+d.range.start.slice(0, 4), m, 1)).toISOString()); return `<span style="position:absolute;left:${(i - a) / (b - a) * 100}%">${["Jan", "Apr", "Jul", "Oct"][m / 3]}${m ? "" : " " + d.range.start.slice(0, 4)}</span>`; }).join("");
  const sec = secOf(last.wind_dir), maxLift = Math.max(1, ...(f.reasons || []).map(r => r.lift || 0));
  const nav = `<section class="panel tnav noprint" aria-label="التنقل في الوقت"><div class="pb"><div class="row" style="align-items:flex-end;gap:16px">
    <div><div class="lbl">ساعة المحطة</div><div class="hour" id="tslv">${dt(d.station_time)}</div><div class="cap">${STATION_AT ? `مثبّتة يدويًا · <button type="button" class="btn link" id="tnow">العودة لساعة العرض</button>` : "متزامنة مع ساعة العرض"}</div></div>
    <div style="flex:1;min-width:260px"><input type="range" id="tsl" min="${a}" max="${b}" step="1" value="${cur}" aria-label="ساعة المحطة" aria-valuetext="${dt(d.station_time)}">
    <div style="position:relative;height:14px;direction:ltr" class="cap">${months}<span style="position:absolute;right:0">${d.range.end.slice(5, 10)}</span></div></div>
    <div class="row" style="direction:ltr"><button class="btn sm sec" id="tdayb">− يوم</button><button class="btn sm sec" id="thb">− ساعة</button><button class="btn sm sec" id="thf">+ ساعة</button><button class="btn sm sec" id="tdayf">+ يوم</button></div>
    <label class="inl" style="margin:0">انتقال إلى تاريخ<input type="date" id="tdate" min="${d.range.start.slice(0, 10)}" max="${d.range.end.slice(0, 10)}" value="${d.station_time.slice(0, 10)}"></label></div></div></section>`;
  const verdict = verdictStrip(lvl, stTxt || "—", f.benzene_now_ppb != null ? `البنزين الآن ${vu(num(f.benzene_now_ppb, 2), "ppb")} · حد الارتفاع ${vu(num(d.spike_threshold_ppb, 2), "ppb")} (أعلى 5% في 2024)` : "", "", tag(lvl, LVS), prov("real"));
  const conds = `<div class="conds"><div><span class="lbl">بنزين · قياس</span><b>${vu(num(f.benzene_now_ppb, 3), "ppb")}</b><span class="cap">حد الارتفاع ${vu(num(d.spike_threshold_ppb, 3))}</span></div>
    <div><span class="lbl">تولوين · قياس</span><b>${vu(num(last.toluene, 3), "ppb")}</b><span class="cap">autoGC كل ساعة</span></div>
    <div><span class="lbl">الرياح</span><b>${last.wind_dir != null ? `${vu(num(last.wind_dir) + "°")} من <span class="mono">${sec}</span>` : "—"}</b><span class="cap">${last.wind_speed != null ? vu(num(last.wind_speed, 2), "m/s") : "—"}</span></div>
    <div><span class="lbl">نطاق الإعادة</span><b style="font-size:14px">${vu(d.range.start.slice(0, 10) + " → " + d.range.end.slice(0, 10))}</b><span class="cap">${vu(num(b - a + 1))} ساعة حقيقية</span></div>
    <div><span class="lbl">النموذج</span><b class="mono" style="font-size:14px">${esc(f.model || "—")}</b><span class="cap">تدرّب على 2024 · اختُبر على 2025</span></div></div>`;
  const cid = mount("stch", stChart, d, {truth: !!localStorage.getItem("misbar_show_truth")});
  const chart = panel("البنزين · آخر 72 ساعة وتوقع 6 ساعات", `<div class="legend"><span><i style="--c:#0E6B7A"></i>بنزين · قياس</span><span><i style="--c:#A3AB86"></i>تولوين · قياس</span><span><i class="dash" style="--c:#B23A2F"></i>حد الارتفاع ${vu(num(d.spike_threshold_ppb, 2))} (أعلى 5% في 2024)</span>
    <span><i class="dash" style="--c:#4B4FA3"></i>◆ توقع ومدى 80%</span><span><i class="ring" style="--c:#13222D"></i>أعلى قراءة فعلية لاحقًا (لم يرها النموذج)</span><span><i class="hatch"></i>لا بيانات</span></div>
    <div class="fig h-lg mt8" id="${cid}"></div><p class="cap mt8">الرياح: الأسهم = اتجاه هبوب الرياح كل 3 ساعات · الأعمدة = السرعة · الخط العمودي = ساعة المحطة</p>`,
    {meta: "ppb · متوسط كل ساعة · autoGC", act: `<label class="inl noprint"><input type="checkbox" id="tvalid" ${localStorage.getItem("misbar_show_truth") ? "checked" : ""}> إظهار ما حدث فعلًا (للتحقق)</label><a class="btn sm sec" href="#station/anomalies">الحالات غير الطبيعية · 7 أيام (${d.anomalies_7d.length})</a>`,
     foot: `المصدر: <code>/api/ai/station${STATION_AT ? "?at=" + esc(STATION_AT) : ""}</code> · قياس حقيقي من محطة EPA، والتوقع من النموذج`});
  const fcp = panel(`توقع الذكاء الاصطناعي`, `${f.state === "quiet" ? `<div class="lbl">احتمال ارتفاع جديد فوق الحد</div>${["3h", "6h", "12h"].map(k => `<div class="mt12"><div class="row"><span>خلال ${HZ[k]}</span><b class="right">${vu(pct(R[k].probability, 1))}</b>${R[k].alarm ? `<span class="tag t-red">إنذار</span>` : ""}</div>
      <div class="pbar mt8" role="img" aria-label="الاحتمال ${pct(R[k].probability, 1)} وحد الإنذار ${pct(R[k].alarm_threshold, 1)}"><i class="${R[k].alarm ? "alarm" : ""}" style="width:${Math.min(100, R[k].probability * 100)}%"></i><b style="inset-inline-start:${R[k].alarm_threshold * 100}%"></b></div>
      <div class="cap">حد الإنذار ${vu(pct(R[k].alarm_threshold, 1))}</div></div>`).join("")}<p class="cap mt8">الخط الأسود = حد الإنذار، مضبوط على 2024 بإنذار كاذب 5%.</p>`
      : `<p class="mut">التوقع للارتفاع الجديد يشتغل لما البنزين هادئ.</p>`}
    ${f.forecast_6h_ppb ? `<div class="mt" style="border-top:1px solid var(--line-soft);padding-top:12px"><div class="lbl">البنزين المتوقع بعد 6 ساعات</div><div class="metric"><div class="v" style="color:var(--model)">${vu(num(f.forecast_6h_ppb.value, 2), "ppb")}</div></div>
      <div class="cap">المدى 80%: ${vu(num(f.forecast_6h_ppb.range_80pct[0], 2) + "–" + num(f.forecast_6h_ppb.range_80pct[1], 2))}</div><p class="cap mt8">القيمة الوسطى تقدير للمستوى، واحتمال القفزة خطر تجاوز الحد؛ لذلك قد تكون الأولى منخفضة والثاني مرتفعًا.</p></div>` : ""}
    ${(f.reasons || []).length ? `<div class="mt" style="border-top:1px solid var(--line-soft);padding-top:12px"><div class="lbl">لماذا؟ · كم مرة يرفع كل عامل الاحتمال عن المعتاد</div><div class="mt8">${f.reasons.map(r => `<div class="lift"><span>${esc(r.text_ar)}</span><div class="pbar"><i style="width:${(r.lift || 0) / maxLift * 100}%"></i></div><b>${vu(num(r.lift, 2) + "×")}</b></div>`).join("")}</div></div>` : ""}
    ${d.truth_next_6h_max_ppb != null ? `<div class="mt" style="border:1px solid var(--line);border-radius:6px;padding:10px 12px"><div class="lbl">○ للتحقق — ما حدث فعلًا</div><p style="margin:4px 0 0;font-size:13px">أعلى قراءة فعلية في الـ6 ساعات التالية كانت <b>${vu(num(d.truth_next_6h_max_ppb, 2), "ppb")}</b>، ${d.truth_next_6h_max_ppb > d.spike_threshold_ppb ? "أي فوق حد الارتفاع" : "أي تحت حد الارتفاع"}. النموذج لم يرَ هذه القراءة.</p></div>` : ""}`,
    {act: prov("model", "◇ تقدير، ليس قياسًا"), id: "fcpanel"});
  const wif = panel("ماذا لو تغيرت الرياح؟", `<p class="cap">يعيد تشغيل النموذج نفسه بعد تغيير الرياح فقط. هذا تقدير، مو قياس.</p><div class="lbl mt8">اتجاه الرياح (من أين تهب)</div>
    <div class="sectors mt8" role="group" aria-label="اتجاه الرياح">${SECS.map(x => `<button type="button" data-sec="${x}" class="${x === sec ? "cur" : ""}" aria-pressed="${x === WIF.sector}">${x}</button>`).join("")}</div>
    <label class="inl mt12"><input type="checkbox" id="wcalm" ${WIF.calm ? "checked" : ""}> رياح هادئة (0.5 m/s)</label><div id="swo" class="mt12" aria-live="polite">${WIF.sector || WIF.calm ? `<div class="loading">جاري الحساب…</div>` : `<p class="cap">اختر جهة أو فعّل الرياح الهادئة لعرض النتيجة.</p>`}</div>`, {act: prov("model", "◇ تقدير")});
  return `<div class="stack">${nav}${verdict}${conds}<div class="g84"><div class="stack">${chart}${wif}</div><div class="stack">${fcp}</div></div></div>`;
}
function wireMonitor(d) {
  const sl = $("#tsl"), go2 = i => { i = Math.max(+sl.min, Math.min(+sl.max, i)); STATION_AT = hIso(i); const y = scrollY; route(true).then(() => scrollTo(0, y)); };
  const paint = () => { const p = (sl.value - sl.min) / (sl.max - sl.min) * 100; sl.style.setProperty("--p", p + "%"); };
  paint();
  sl.oninput = () => { $("#tslv").textContent = dt(hIso(+sl.value)); sl.setAttribute("aria-valuetext", dt(hIso(+sl.value))); paint(); };
  sl.onchange = () => go2(+sl.value);
  $("#thb").onclick = () => go2(+sl.value - 1); $("#thf").onclick = () => go2(+sl.value + 1);
  $("#tdayb").onclick = () => go2(+sl.value - 24); $("#tdayf").onclick = () => go2(+sl.value + 24);
  $("#tdate").onchange = e => { if (e.target.value) go2(hIdx(e.target.value + "T" + d.station_time.slice(11, 13) + ":00")); };
  if ($("#tnow")) $("#tnow").onclick = () => { STATION_AT = null; const y = scrollY; route(true).then(() => scrollTo(0, y)); };
  $("#tvalid").onchange = e => { if (e.target.checked) localStorage.setItem("misbar_show_truth", "1"); else localStorage.removeItem("misbar_show_truth"); const el = $("#stch"); stChart(el, d, {truth: e.target.checked}); };
  const run = async () => {
    if (!WIF.sector && !WIF.calm) { $("#swo").innerHTML = `<p class="cap">اختر جهة أو فعّل الرياح الهادئة لعرض النتيجة.</p>`; return; }
    $("#swo").innerHTML = `<div class="loading">جاري الحساب…</div>`;
    try {
      const r = await api(`ai/station_what_if?${WIF.sector ? "sector=" + WIF.sector : ""}${WIF.calm ? "&wind_speed=0.5" : ""}${STATION_AT ? "&at=" + STATION_AT : ""}`);
      if (!r.now.risk || !r.what_if.risk) { $("#swo").innerHTML = `<p class="mut">التوقع للارتفاع الجديد يشتغل لما البنزين هادئ.</p><p class="cap">${esc(r.note_ar)}</p>`; return; }
      const nowR = (d.forecast.reasons || []).map(x => x.code), wiR = (r.what_if.reasons || []), gone = (d.forecast.reasons || []).filter(x => !wiR.find(y => y.code === x.code)), added = wiR.filter(y => !nowR.includes(y.code));
      const lbl = (WIF.sector || "") + (WIF.calm ? (WIF.sector ? " · " : "") + "رياح هادئة" : "");
      $("#swo").innerHTML = `<div class="tbl-wrap"><table><thead><tr><th>الأفق</th><th style="width:45%"><span class="mono">○</span> الحين · <span style="color:var(--model)">◆</span> ماذا لو (${esc(lbl)})</th><th class="n">التغيّر</th></tr></thead><tbody>
      ${["3h", "6h", "12h"].map(k => { const a = r.now.risk[k], b = r.what_if.risk[k], x1 = a.probability * 100, x2 = b.probability * 100;
        return `<tr><td>${HZ[k]}</td><td><div class="dumb" style="direction:ltr"><span class="ln" style="left:${Math.min(x1, x2)}%;width:${Math.abs(x2 - x1)}%"></span><span class="tk" style="left:${a.alarm_threshold * 100}%" title="حد الإنذار"></span><span class="now" style="left:${x1}%"></span><span class="wi" style="left:${x2}%"></span></div></td>
        <td class="n">${vu(pct(a.probability, 1) + " → " + pct(b.probability, 1))}${b.alarm ? ` <span class="tag t-red">إنذار</span>` : ""}</td></tr>`; }).join("")}
      ${r.now.forecast_6h_ppb ? `<tr><td>البنزين بعد 6س</td><td class="cap">الوسيط المتوقع</td><td class="n">${vu(num(r.now.forecast_6h_ppb.value, 2) + " → " + num(r.what_if.forecast_6h_ppb.value, 2), "ppb")}</td></tr>` : ""}</tbody></table></div>
      <p class="cap">المقياس 0–100% · الخط الأسود = حد الإنذار</p>
      ${gone.length ? `<p style="font-size:13px">يختفي من قائمة الأسباب: ${gone.map(x => `«${esc(x.text_ar)}»`).join("، ")}</p>` : ""}${added.length ? `<p style="font-size:13px">يظهر في قائمة الأسباب: ${added.map(x => `«${esc(x.text_ar)}»`).join("، ")}</p>` : ""}
      <p class="cap">${esc(r.note_ar)}</p>`;
    } catch (x) { $("#swo").innerHTML = `<div class="errbox">${esc(x.message)}</div>`; }
  };
  $$(".sectors button").forEach(bt => bt.onclick = () => { WIF.sector = WIF.sector === bt.dataset.sec ? null : bt.dataset.sec; $$(".sectors button").forEach(x => x.setAttribute("aria-pressed", x.dataset.sec === WIF.sector)); run(); });
  $("#wcalm").onchange = e => { WIF.calm = e.target.checked; run(); };
  if (WIF.sector || WIF.calm) run();
}
function stAnomalies(d, mc) {
  const A = d.anomalies_7d || [], am = mc.anomaly_metrics || {}, rf = am.real_findings_without_injection || {}, fa = am.false_alarm_rate_on_real_2025_hours || {};
  const end = tms(d.station_time), start = end - 7 * 24 * 3600000, span = end - start;
  const grp = k => AGROUP.pol.includes(k) ? "pol" : "dq";
  const sum = g => { const L = A.filter(a => grp(a.type) === g); return {n: L.length, h: L.reduce((s, a) => s + (a.hours || 0), 0), types: [...new Set(L.map(a => a.type_ar || ATYPE[a.type]))]}; };
  const sp = sum("pol"), sd = sum("dq");
  const card = (g, s, title, none, c) => `<div class="sumcard" style="--c:${s.n ? c : "var(--line)"}"><span class="lbl">${title}</span><b>${s.n ? `${s.n} ${s.n === 1 ? "حدث" : "أحداث"} · ${vu(num(s.h))} ساعة` : none}</b><span class="cap">${s.n ? esc(s.types.join(" · ")) : "خلال الفترة المعروضة"}</span></div>`;
  const lane = k => { const L = A.filter(a => a.type === k);
    return `<div class="lane"><div class="nm"><b>${ATYPE[k]}</b><small>${AHINT[k]}</small></div><div class="trk">${L.length ? L.map(a => { const s0 = Math.max(start, tms(a.start)), e0 = Math.min(end, tms(a.end) + 3600000);
      const l = (s0 - start) / span * 100, w = Math.max(.6, (e0 - s0) / span * 100); return `<i style="left:${l}%;width:${w}%;background:${sevColor(a.severity)}" title="${esc(a.type_ar)} · ${a.hours} ساعة">${w > 4 ? a.hours + "س" : ""}</i>`; }).join("") : `<span class="none">لم يُرصد</span>`}<span class="now"></span></div></div>`; };
  const fmtD = t => new Date(t).toISOString().slice(5, 16).replace("T", " ");
  const lanes = `<div class="lanes"><div class="lane" style="border:0;min-height:0"><span></span><div class="axis"><span>${fmtD(start)}</span><span>${fmtD(start + span / 2)}</span><span>${fmtD(end)} · ساعة المحطة</span></div></div>
    <div class="lanehd">مؤشرات تلوث محتملة</div>${AGROUP.pol.map(lane).join("")}<div class="lanehd">مشكلات في البيانات أو الجهاز</div>${AGROUP.dq.map(lane).join("")}</div>
    <div class="legend mt12"><span>لون الشريط = الشدة:</span><span><i class="sq" style="--c:#B23A2F"></i>مرتفعة</span><span><i class="sq" style="--c:#D9A400"></i>متوسطة</span><span><i class="sq" style="--c:#8C969D"></i>منخفضة</span><span>· الرقم = عدد الساعات · الخط الداكن في اليمين = ساعة المحطة</span></div>`;
  const table = A.length ? `<div class="tbl-wrap"><table class="cards"><thead><tr><th>النوع</th><th>المجموعة</th><th>من</th><th>إلى</th><th class="n">المدة</th><th>الشدة</th><th>ماذا يعني</th></tr></thead><tbody>
    ${A.slice().reverse().map(a => `<tr><td data-l="النوع">${sevTag(a.severity, a.type_ar || ATYPE[a.type])}</td><td data-l="المجموعة">${grp(a.type) === "pol" ? "مؤشر تلوث محتمل" : "خلل في البيانات"}</td><td data-l="من">${dv(a.start)}</td><td data-l="إلى">${dv(a.end)}</td><td class="n" data-l="المدة">${vu(num(a.hours))} ساعة</td><td data-l="الشدة">${SEV[a.severity] || esc(a.severity)}</td><td data-l="ماذا يعني" style="min-width:240px">${esc(a.explain_ar)}</td></tr>`).join("")}</tbody></table></div>` : empty("لم يُرصد شيء غير معتاد خلال آخر 7 أيام.");
  const pt = am.per_type || {}, fx = String(am.baseline || "").match(/=\s*([\d.]+)\s*ppb/);
  const det = panel("ماذا يكتشف كل نوع وكم مرة نجح", `<div class="tbl-wrap"><table><thead><tr><th>النوع</th><th>المعنى</th><th class="n">مِسبار</th><th class="n">حد ثابت</th><th class="n">إنذار كاذب على 2025</th></tr></thead><tbody>
    ${["spike", "drift", "stuck", "ratio", "missing", "pattern", "zero_run"].map(k => { const v = pt[k]; const far = (fa.per_type || {})[k];
      return `<tr><td>${ATYPE[k]}</td><td class="cap" style="font-size:12px">${AHINT[k]}</td><td class="n"><b>${v ? vu(pct(v.caught_MISBAR)) : "—"}</b></td><td class="n">${v ? vu(pct(v.caught_fixed_limit)) : "—"}</td><td class="n">${far != null ? vu(pct(far, 1)) : "—"}</td></tr>`; }).join("")}</tbody></table></div>
    <p class="cap mt8">${fx ? `الحد الثابت: البنزين &gt; ${vu(fx[1], "ppb")} (أعلى 1% في 2024) · ` : ""}الإنذار الكاذب على ساعات 2025 الحقيقية: ${vu(pct(fa.MISBAR_all_types_except_zero_run, 1))} لمِسبار (كل الأنواع عدا الأصفار المتتالية) مقابل ${vu(pct(fa.fixed_limit, 1))} للحد الثابت، وهو حد أعلى لأن بعض التنبيهات أحداث غير معتادة فعلًا.</p>`,
    {meta: "اختبار بحالات مزروعة في بيانات 2025 الحقيقية · 40 من كل نوع", act: prov("valid", "○ تحقق"), foot: "المصدر: <code>/api/ai/model_card</code> · anomaly_metrics"});
  const z = rf.share_exact_zero || {}, ev = Object.entries(rf.events_2025 || {}).sort((a, b) => b[1] - a[1]);
  const find = panel("ما اكتشفه النموذج بنفسه", `<div class="g2"><div><div class="lbl">نسبة الساعات المسجّلة صفرًا بالضبط</div><div class="row mt8" style="gap:24px"><div class="metric"><div class="l">2024</div><div class="v">${vu(pct(z["2024"], 1))}</div></div><div class="metric"><div class="l">2025</div><div class="v">${vu(pct(z["2025"], 1))}</div></div></div>
    <p class="cap mt8">أحداث «أصفار متتالية» في 2025: ${vu(num((rf.events_2025 || {}).zero_run))} مقابل ${vu(num((rf.events_2024 || {}).zero_run))} في 2024. المحطة صارت تسجّل أصفارًا أكثر بكثير، والكاشف أظهر هذا التغيّر في التسجيل وحده.</p></div>
    <div><div class="lbl">أحداث 2025 حسب النوع</div><div class="mt8">${ev.map(([k, n]) => `<div class="lift" style="grid-template-columns:minmax(0,1fr) 120px 44px"><span>${ATYPE[k] || esc(k)}</span><div class="pbar"><i style="width:${n / ev[0][1] * 100}%"></i></div><b>${vu(num(n))}</b></div>`).join("")}</div></div></div>`, {act: prov("real", "بيانات حقيقية")});
  return `<div class="stack">${panel("ماذا رصد الذكاء الاصطناعي في قراءات المحطة؟", `<p class="mut">آخر 7 أيام حتى ساعة المحطة (${dv(new Date(start).toISOString())} ← ${dv(d.station_time)}). الذكاء الاصطناعي يراجع كل قراءة ويصنّف ما هو غير معتاد في مجموعتين: ما قد يدل على تلوث فعلي، وما يدل على مشكلة في البيانات أو الجهاز.</p>
    <div class="g2 mt12">${card("pol", sp, "مؤشرات التلوث", "لم يُرصد أي مؤشر تلوث غير معتاد", "#B23A2F")}${card("dq", sd, "جودة البيانات", "لم تُرصد مشكلات في البيانات أو الجهاز", "#8C969D")}</div>
    <div class="mt">${lanes}</div>`, {act: prov("model", "◇ اكتشاف بالذكاء الاصطناعي")})}
    ${panel("التفاصيل", table, {pad: !A.length, foot: "قياس حقيقي من محطة EPA · المصدر <code>/api/ai/station</code> · نص «ماذا يعني» كما يرجعه النظام"})}
    <div class="g2">${det}${find}</div></div>`;
}
function stModel(mc) {
  const fm = mc.forecast_metrics || {}, ne = fm.new_episode_warning || {}, mae = fm.forecast_6h_MAE_ppb || {}, rp = mc.replay_2025, lifts = (fm.explanation_lifts_2024 || {}).sector || {}, drv = fm.top_drivers_6h_warning || {};
  if (!fm.new_episode_warning) return empty("بطاقة النموذج غير متاحة.");
  const X = v => (v - 0.5) / 0.5 * 100;
  const roc = `<div class="gap8">${["3h", "6h", "12h"].filter(k => ne[k]).map(k => { const a = ne[k].AI.ROC_AUC, b = ne[k]["baseline: benzene now"].ROC_AUC;
    return `<div style="display:grid;grid-template-columns:80px minmax(0,1fr) 110px;gap:12px;align-items:center"><span>${HZ[k]}</span><div class="dumb" style="direction:ltr"><span class="ln" style="left:${X(Math.min(a, b))}%;width:${Math.abs(X(a) - X(b))}%"></span><span class="bs" style="left:${X(b)}%"></span><span class="wi" style="left:${X(a)}%"></span></div><span class="cap">${vu(`<b style="color:var(--model)">${num(a, 3)}</b> · ${num(b, 3)}`)}</span></div>`; }).join("")}
    <div style="display:grid;grid-template-columns:80px minmax(0,1fr) 110px;gap:12px"><span></span><div class="axis"><span>0.5 (عشوائي)</span><span>0.75</span><span>1.0</span></div><span></span></div></div>`;
  const mx = Math.max(mae.AI || 0, mae.same_hour_yesterday || 0, mae.persistence || 0) || 1;
  const maeB = [["النموذج", mae.AI, "var(--model)"], ["نفس ساعة الأمس", mae.same_hour_yesterday, "var(--p0)"], ["القراءة الحالية (ثبات)", mae.persistence, "var(--p0)"]].map(([l, v, c]) => `<div class="lift" style="grid-template-columns:150px minmax(0,1fr) 76px"><span>${l}</span><div class="pbar"><i style="width:${(v || 0) / mx * 100}%;background:${c}"></i></div><b>${vu(num(v, 2), "ppb")}</b></div>`).join("");
  const det = `<details class="more"><summary>تفاصيل التنبؤ لكل أفق</summary><div class="tbl-wrap"><table><thead><tr><th>الأفق</th><th class="n wrap">PR-AUC النموذج</th><th class="n wrap">PR-AUC البسيطة</th><th class="n wrap">الاكتشاف عند 5% إنذار كاذب (النموذج · البسيطة)</th><th class="n wrap">بحد 2024: الاكتشاف · الإنذار الكاذب</th><th class="n wrap">ساعات هادئة مقيّمة</th><th class="n wrap">نسبة النوبات الجديدة</th><th class="n wrap">حد الإنذار</th></tr></thead><tbody>
    ${["3h", "6h", "12h"].filter(k => ne[k]).map(k => { const e = ne[k], A = e.AI, B = e["baseline: benzene now"], W = A.with_2024_threshold || {};
      return `<tr><td>${HZ[k]}</td><td class="n">${vu(num(A.PR_AUC, 3))}</td><td class="n">${vu(num(B.PR_AUC, 3))}</td><td class="n">${vu(pct(A.recall_at_5pct_false_alarms, 1) + " · " + pct(B.recall_at_5pct_false_alarms, 1))}</td><td class="n">${vu(pct(W.recall, 1) + " · " + pct(W.false_alarm_rate, 1))}</td><td class="n">${vu(num(e.quiet_hours_scored_2025))}</td><td class="n">${vu(pct(e.new_episode_rate, 1))}</td><td class="n">${vu(pct(e.alarm_threshold_from_2024_cv, 1))}</td></tr>`; }).join("")}</tbody></table></div></details>`;
  const q = a => a ? ` (${vu(num(a[0]) + "–" + num(a[1]))})` : "";
  const rep = rp ? panel("إعادة 2025 كاملة ساعة بساعة", `<div class="tbl-wrap"><table><thead><tr><th>بنفس وقت الإنذار</th><th class="n">نوبات جاءها إنذار قبلها</th><th class="n">المهلة الوسيطة (الربعيات)</th><th class="n">إنذار كاذب/أسبوع</th><th class="n">ساعات في حالة إنذار</th></tr></thead><tbody>
    <tr><td><b>الذكاء الاصطناعي</b></td><td class="n"><b>${vu(pct(rp.episodes_warned_before_start, 1))}</b></td><td class="n">${vu(num(rp.median_lead_h))} س${q(rp.lead_h_quartiles)}</td><td class="n">${vu(num(rp.false_warnings_per_week, 2))}</td><td class="n">${vu(pct(rp.share_of_hours_in_warning, 1))}</td></tr>
    <tr><td>الطريقة البسيطة (البنزين الحين)</td><td class="n">${vu(pct(rp.baseline_benzene_now_same_warning_time.episodes_warned_before_start, 1))}</td><td class="n">${vu(num(rp.baseline_benzene_now_same_warning_time.median_lead_h))} س${q(rp.baseline_benzene_now_same_warning_time.lead_h_quartiles)}</td><td class="n">${vu(num(rp.baseline_benzene_now_same_warning_time.false_warnings_per_week, 2))}</td><td class="n">${vu(pct(rp.baseline_benzene_now_same_warning_time.share_of_hours_in_warning, 1))}</td></tr>
    <tr><td>إنذار عشوائي (متوسط 20 مرة)</td><td class="n">${vu(pct(rp.baseline_random_same_warning_time.episodes_warned_before_start_mean_of_20, 1))}</td><td class="n">—</td><td class="n">—</td><td class="n">—</td></tr></tbody></table></div>
    <div class="honest mt12">بصراحة: الذكاء الاصطناعي أفضل بوضوح من العشوائي وأفضل شوي من الطريقة البسيطة، وبإنذارات كاذبة أقل. هذي محطة هواء خارجي، ودقته داخل المصنع تنثبت بعد التجربة الميدانية.</div>`,
    {meta: `${vu(num(rp.hours_replayed))} ساعة · ${vu(num(rp.episodes))} نوبة ارتفاع حقيقية · الإنذار يُحسب فقط إذا جاء قبل الارتفاع`, act: prov("valid", "○ للتحقق")}) : "";
  const lmax = Math.max(1, ...Object.values(lifts));
  const wind = panel("اتجاه الرياح وخطر الارتفاع", `<div style="display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:8px;align-items:end;height:150px;position:relative;direction:ltr">
    <div style="position:absolute;left:0;right:0;bottom:${1 / lmax * 120 + 30}px;border-top:1px dashed var(--ink)" title="المعتاد 1×"></div>
    ${SECS.map(k => `<div style="display:grid;gap:4px;justify-items:center"><b style="font-size:12px">${vu(num(lifts[k], 2) + "×")}</b><div style="width:70%;height:${(lifts[k] || 0) / lmax * 120}px;background:${lifts[k] >= 1 ? "var(--derived)" : "var(--p0)"};border-radius:2px 2px 0 0"></div><span class="mono" style="font-size:11px">${k}</span></div>`).join("")}</div>
    <p class="cap mt8">كم مرة يرتفع احتمال ارتفاع البنزين خلال 6 ساعات حسب جهة الرياح · الخط المتقطع = المعتاد (1×) · بيانات 2024.${Object.keys(drv).length ? ` أهم عوامل إنذار 6 ساعات: ${Object.entries(drv).slice(0, 3).map(([k, v]) => `${{wind_speed: "سرعة الرياح", wind_cos: "اتجاه الرياح", wind_speed_mean6: "متوسط السرعة 6 ساعات", hour_cos: "ساعة اليوم", toluene: "التولوين", benzene_mean24: "متوسط البنزين 24 ساعة", dow: "يوم الأسبوع", benzene: "البنزين"}[k] || k} (${vu(num(v, 3))})`).join("، ")}.` : ""}</p>`, {act: prov("derived")});
  return `<div class="stack"><p class="mut" style="margin:0">كل الأرقام هنا من <code>/api/ai/model_card</code>: بيانات EPA الحقيقية، تدريب على 2024 واختبار على 2025 التي لم يرها النموذج. المقارنة دائمًا بطريقة بسيطة.</p>
    <div class="g2">${panel("التنبؤ بارتفاع جديد · ROC-AUC", roc + `<div class="legend mt12"><span><span style="color:var(--model)">◆</span> النموذج</span><span>○ الطريقة البسيطة (البنزين الحين)</span></div>`, {meta: "المقياس 0.5 (عشوائي) → 1.0", act: prov("valid", "○ تحقق")})}
    ${panel("خطأ توقع البنزين بعد 6 ساعات", maeB, {meta: "MAE · الأقل أفضل", act: prov("valid", "○ تحقق")})}</div>
    <section class="panel"><div class="pb" style="padding-top:4px">${det}</div></section>${rep}${wind}</div>`;
}
/* ---- simulation tab (moved from the overview; same endpoints and behaviour) ---- */
let SIMP = {i: null, playing: false};
async function stSim(d) {
  await demoClock(); const [demo, fs] = await Promise.all([api("demo/status").catch(() => ({})), get("facilities")]);
  let sim = null; fs.forEach(f => (f.sensors || []).forEach(s => { if (s.code === "MSB-001") sim = {f, s}; }));
  const ser = sim ? await api(`sensors/${sim.s.id}/series?hours=72`).catch(() => null) : null;
  const rows = ser ? ser.hourly : [], cs = (await get("cases").catch(() => [])).filter(c => sim && c.facility_id === sim.f.id && c.status !== "closed");
  const iY = rows.findIndex(r => r.status === "yellow"), iR = rows.findIndex(r => r.status === "red" || r.status === "purple");
  if (demo.running || SIMP.i == null || SIMP.i >= rows.length) SIMP.i = rows.length - 1;
  STSIM = {rows, demo, markers: [iY >= 0 ? {i: iY, label: "أول إنذار مبكر", color: "#8A5D00"} : null, iR >= 0 ? {i: iR, label: "أول ساعة حمراء", color: "#B23A2F"} : null].filter(Boolean)};
  const cid = mount("simch", devChart, rows, {markers: STSIM.markers, play: SIMP.i});
  const live = panel("معاينة حية: كيف ترتفع المستويات حتى البلاغ", rows.length ? `<div class="g84" style="gap:16px"><div>${LEG_DEV}<div class="fig h-lg mt8" id="${cid}"></div>
    <div class="row mt8 noprint">${demo.running ? `<span class="cap">ساعة العرض تعمل: الرسم يتحدث مع كل تحديث.</span>` : `<button class="btn sm" id="sp-play">${SIMP.playing ? "إيقاف مؤقت" : "تشغيل الإعادة"}</button><button class="btn sm sec" id="sp-restart">من البداية</button><span class="cap">إعادة عرض السلسلة المحمّلة (آخر 72 ساعة).</span>`}</div></div>
    <div id="sp-read" aria-live="polite">${simReadout(rows, SIMP.i)}</div></div>` : empty("لا توجد قراءات للجهاز المحاكى."),
    {act: prov("sim"), foot: `الشريط تحت الرسم = حكم الجهاز كل ساعة. المصدر <code>/api/sensors/${sim ? sim.s.id : "—"}/series?hours=72</code> ونفس قواعد المحرك؛ لا حدود جديدة.`});
  const clockG = panel("ساعة العرض", `<table class="kv"><tbody><tr><td>الحالة</td><td><b>${demo.running ? "تشتغل" : "متوقفة"}</b></td></tr><tr><td>ساعة العرض</td><td>${dv(CLOCK)}</td></tr><tr><td>ساعة المحطة المتزامنة</td><td>${dv(d.range.demo_synced)}</td></tr><tr><td>الدورة</td><td>كل 5 دقائق</td></tr></tbody></table>
    <div class="row mt12">${demo.running ? `<button class="btn sec" id="dstop" data-demo>إيقاف</button>` : `<button class="btn" id="dstart" data-demo>تشغيل</button>`}
    <label class="inl">السرعة <select id="spd">${[1, 5, 12, 30].map(s => `<option value="${s}" ${demo.speed == s ? "selected" : ""}>${s} دورة/ثانية</option>`).join("")}</select></label></div>
    <div class="row mt8"><button class="btn sec" id="djump" data-demo>تقديم 6 ساعات (72 دورة)</button><button class="btn sec" id="djump24" data-demo>تقديم يوم (288 دورة)</button></div>
    <p class="cap mt8">أثناء التشغيل تتحدث كل الصفحات تلقائيًا كل 6 ثوانٍ، ما عدا عند فتح لوحة جانبية.</p>`, {act: `<span class="cap">المدير وETMA</span>`});
  const byp = can.bypass() ? panel("محاكاة سيناريو طارئ: عطل تحويل", `<p>الجهاز يتوقف عن معالجة الهواء لمدة <b>ساعتين</b>. عندما تقل إزالة البنزين والتولوين عن 10% لمدة 30 دقيقة يصبح الحكم «طوارئ».</p>
    <button class="btn crit" id="dbyp">محاكاة عطل تحويل…</button>
    <div class="confirm mt12" id="byp-confirm" hidden><b>قبل التأكيد، سيحدث التالي:</b><ul><li>بلاغ طوارئ (بنفسجي) يُفتح عند المنشأة وETMA</li><li>رسائل نصية واتصال آلي وإشارة ضوئية عند منصة التعبئة (كلها محاكاة، تُسجَّل في سجل التواصل)</li><li>يُسجَّل في سجل التدقيق باسمك</li></ul>
    <div class="row"><button class="btn crit fill" id="byp-ok">تأكيد بدء العطل</button><button class="btn sec" id="byp-no">إلغاء</button></div></div>`, {act: `${tag("purple")}<span class="cap">المدير فقط</span>`}) : "";
  const st = sim ? panel("حالة الجهاز المحاكى الآن", `<div class="row"><span class="mono"><b>${esc(sim.s.code)}</b></span>${tag(sim.s.status)}</div><table class="kv mt8"><tbody><tr><td>آخر قراءة</td><td>${dv(sim.s.last_seen)}</td></tr>
    <tr><td>البلاغات المفتوحة</td><td>${cs.length ? cs.map(c => `<a class="mono" href="#case-${c.id}">${esc(c.code)}</a>`).join(" · ") : "—"}</td></tr><tr><td>اختراق الكربون</td><td>${vu(pct(sim.s.ai_p, 1))}</td></tr></tbody></table>`) : "";
  const roles = panel("من يرى هذا التبويب", `<table><thead><tr><th>الدور</th><th class="n">ساعة العرض</th><th class="n">عطل التحويل</th></tr></thead><tbody><tr><td>مدير النظام</td><td class="n ok">✓</td><td class="n ok">✓</td></tr><tr><td>منسق ETMA</td><td class="n ok">✓</td><td class="n">—</td></tr><tr><td>المدقق والمنشآت</td><td class="n">—</td><td class="n">—</td></tr></tbody></table>`);
  return `<div class="simframe stack"><div class="row"><span class="prov sim">محاكاة</span><b>يتحكم بالجهاز المحاكى MSB-001 وساعة العرض.</b></div>
    <p class="mut" style="margin:0">لا يغيّر بيانات EPA الحقيقية؛ المحطة تعيد ساعة 2025 المقابلة لساعة العرض. القراءات تمر بنفس مسار الجهاز الحقيقي: المحرك والذكاء الاصطناعي والتنبيهات.</p>
    ${live}<div class="g3">${clockG}${byp || st}${byp ? st : roles}</div>${byp ? roles : ""}</div>`;
}
let STSIM = null;
function simReadout(rows, i) {
  const r = rows[i]; if (!r) return "";
  return `<div class="gap8"><div><div class="lbl">الساعة</div><b>${dv(r.t)}</b></div><div class="metric"><div class="l">بنزين بعد الجهاز</div><div class="v" style="color:var(--p1)">${vu(num(r.b1, 1), "ppb")}</div><div class="cap">قبل الجهاز ${vu(num(r.b0, 1), "ppb")}</div></div>
    <div><div class="lbl">حكم الجهاز</div>${tag(r.status)}<p style="font-size:13px;margin-top:6px">${MSG[r.status] || ""}</p></div></div>`;
}
function wireSim() {
  const busy = on => $$("[data-demo]").forEach(b => b.disabled = on);
  const sp = () => parseFloat($("#spd").value);
  if ($("#dstart")) $("#dstart").onclick = safe(async () => { busy(true); await api("demo/start", {body: {speed: sp()}}); toast("بدأت المحاكاة"); route(true); });
  if ($("#dstop")) $("#dstop").onclick = safe(async () => { busy(true); await api("demo/stop", {body: {}}); route(true); });
  $("#djump").onclick = safe(async () => { busy(true); toast("جاري تقديم 6 ساعات…"); try { await api("demo/jump", {body: {hours: 6}}); toast("تقدمنا 6 ساعات"); } finally { route(true); } });
  $("#djump24").onclick = safe(async () => { busy(true); toast("جاري تقديم 24 ساعة…"); try { await api("demo/jump", {body: {hours: 24}}); toast("تقدمنا يوم"); } finally { route(true); } });
  if ($("#dbyp")) { $("#dbyp").onclick = () => { $("#byp-confirm").hidden = false; $("#byp-ok").focus(); }; $("#byp-no").onclick = () => { $("#byp-confirm").hidden = true; $("#dbyp").focus(); };
    $("#byp-ok").onclick = safe(async () => { $("#byp-ok").disabled = true; await api("demo/bypass", {body: {hours: 2}}); $("#byp-confirm").hidden = true; toast("بدأ عطل التحويل: الجهاز ما يعالج لمدة ساعتين"); }); }
  const el = $("#simch"); if (!el || !STSIM) return;
  const show = () => { const c = el._c; if (c) { c.opt.play = SIMP.i; devChart(el, STSIM.rows, c.opt); } $("#sp-read").innerHTML = simReadout(STSIM.rows, SIMP.i); };
  const stop = () => { clearInterval(ANIM); SIMP.playing = false; if ($("#sp-play")) $("#sp-play").textContent = "تشغيل الإعادة"; };
  const play = () => { if (SIMP.i >= STSIM.rows.length - 1) SIMP.i = 0; SIMP.playing = true; $("#sp-play").textContent = "إيقاف مؤقت";
    clearInterval(ANIM); ANIM = setInterval(() => { if (!document.contains(el)) return clearInterval(ANIM); SIMP.i++; if (SIMP.i >= STSIM.rows.length - 1) { SIMP.i = STSIM.rows.length - 1; show(); return stop(); } show(); }, 220); };
  if ($("#sp-play")) $("#sp-play").onclick = () => SIMP.playing ? stop() : play();
  if ($("#sp-restart")) $("#sp-restart").onclick = () => { stop(); SIMP.i = 0; show(); };
  SIMP.playing = false;
}
/* ------------------------- cases (4.4) ------------------------- */
const caseAge = c => c.status === "closed" ? (c.closed_ts ? dur(hDiff(c.closed_ts, c.opened_ts)) : "—") : CLOCK ? dur(hDiff(CLOCK, c.opened_ts)) : "—";
function caseRows(cs, opt = {}) {
  return cs.map(c => `<tr class="click ${c.status !== "closed" && (c.esc_manager || c.esc_regulator) ? "hl" : ""}" data-case="${c.id}"><td data-l="البلاغ"><a class="mono" href="#case-${c.id}"><b>${esc(c.code)}</b></a></td>
    ${opt.noFac ? "" : `<td data-l="المنشأة">${esc((c.fname || "").split(" — ")[0])}<div class="cap mono">${esc(c.fcode || "")}</div></td>`}<td data-l="الجهاز" class="mono">${esc(c.scode || "")}</td>
    <td data-l="المستوى">${tag(c.level)}</td><td data-l="الحالة">${tag(c.status, CST)}</td><td data-l="الملخص" style="min-width:200px;font-size:12.5px">${esc(c.summary)}</td><td data-l="فُتح">${dv(c.opened_ts)}</td>
    <td data-l="المسار">${casePath(c)}</td><td data-l="تصعيد">${escTxt(c)}</td><td data-l="العمر" class="n">${vu(caseAge(c))}</td></tr>`).join("");
}
const caseHead = (noFac) => `<thead><tr><th>البلاغ</th>${noFac ? "" : "<th>المنشأة</th>"}<th>الجهاز</th><th>المستوى</th><th>الحالة</th><th>الملخص</th><th>فُتح</th><th>المسار</th><th>تصعيد</th><th class="n">العمر</th></tr></thead>`;
function casesTable(cs, opt = {}) { return cs.length ? `<div class="tbl-wrap"><table class="cards">${caseHead(opt.noFac)}<tbody>${caseRows(cs, opt)}</tbody></table></div>` : empty("لا توجد بلاغات."); }
function wireCases(root = document) { $$("tr[data-case]", root).forEach(t => t.onclick = e => { if (!e.target.closest("a,button")) go("case-" + t.dataset.case); }); }
const CF = {st: "active", lvl: "", fac: "", esc: false};
async function pageCases() {
  const cs = await get("cases"), ov = isOps() ? await get("overview").catch(() => null) : null;
  await demoClock();
  const notClosed = cs.filter(c => c.status !== "closed");
  const n = k => cs.filter(c => k === "active" ? c.status !== "closed" : k === "all" ? true : c.status === k).length;
  const facs = [...new Map(cs.map(c => [c.facility_id, c])).values()];
  const strip = `<div class="strip"><div class="it ${notClosed.length ? "alert" : ""}"><span class="l">مفتوحة</span><span class="v">${notClosed.length}</span><small>غير مغلقة بكل مراحلها</small></div>
    <div class="it"><span class="l">صُعّدت للمدير</span><span class="v">${notClosed.filter(c => c.esc_manager).length}</span><small>لم تؤكَّد خلال ساعة</small></div>
    <div class="it"><span class="l">جاهزة للجهة الرقابية</span><span class="v">${notClosed.filter(c => c.esc_regulator).length}</span><small>72 ساعة بدون إغلاق</small></div>
    <div class="it"><span class="l">مغلقة</span><span class="v">${cs.length - notClosed.length}</span><small>من آخر ${cs.length} بلاغ</small></div>
    ${ov ? `<div class="it"><span class="l">متوسط زمن الإغلاق</span><span class="v">${ov.mean_close_h != null ? vu(num(ov.mean_close_h, 1), "ساعة") : "—"}</span><small>مهلة الرفع للجهة الرقابية 72 ساعة</small></div>` : ""}</div>`;
  const filters = `<div class="filters noprint">${segm("cf-st", [["active", `غير المغلقة <span class="cnt">${n("active")}</span>`], ["open", `مفتوح <span class="cnt">${n("open")}</span>`], ["acknowledged", `تم التأكيد <span class="cnt">${n("acknowledged")}</span>`], ["action", `تم الإجراء <span class="cnt">${n("action")}</span>`], ["verifying", `قيد التحقق <span class="cnt">${n("verifying")}</span>`], ["closed", `مغلق <span class="cnt">${n("closed")}</span>`], ["all", `الكل <span class="cnt">${n("all")}</span>`]], CF.st, "حالة البلاغ")}
    <select id="cf-lvl" aria-label="المستوى"><option value="">كل المستويات</option><option value="red" ${CF.lvl === "red" ? "selected" : ""}>أحمر</option><option value="purple" ${CF.lvl === "purple" ? "selected" : ""}>طوارئ</option></select>
    ${isOps() ? `<select id="cf-fac" aria-label="المنشأة"><option value="">كل المنشآت</option>${facs.map(c => `<option value="${c.facility_id}" ${String(CF.fac) === String(c.facility_id) ? "selected" : ""}>${esc((c.fname || "").split(" — ")[0])}</option>`).join("")}</select>` : ""}
    <label class="inl"><input type="checkbox" id="cf-esc" ${CF.esc ? "checked" : ""}> المصعّدة فقط</label></div>`;
  await shell("home", "البلاغات", `<div class="stack">${strip}${panel("قائمة البلاغات", `${filters}<div id="cf-list" class="mt12"></div>`, {foot: "المصدر: <code>/api/cases</code> · البلاغ يُفتح تلقائيًا عند الأحمر أو الطوارئ · التأكيد خلال ساعة وإلا يُصعَّد للمدير · الإجراء خلال 24 ساعة · التحقق 24 ساعة سليمة · الرفع للجهة الرقابية بعد 72 ساعة بدون إغلاق"})}</div>`,
    {crumbs: `<a href="#home">نظرة عامة</a> › البلاغات`});
  const draw = () => { const L = cs.filter(c => (CF.st === "all" || (CF.st === "active" ? c.status !== "closed" : c.status === CF.st)) && (!CF.lvl || c.level === CF.lvl) && (!CF.fac || String(c.facility_id) === String(CF.fac)) && (!CF.esc || c.esc_manager || c.esc_regulator));
    $("#cf-list").innerHTML = L.length ? casesTable(L, {noFac: !isOps()}) : empty(CF.st === "closed" ? "لا توجد بلاغات مغلقة. عند وجودها تظهر بزمن التأكيد والإجراء والإغلاق، ورابط تقرير الحادثة." : "لا توجد بلاغات تطابق التصفية."); wireCases($("#cf-list")); };
  onSeg("cf-st", v => { CF.st = v; $$("#cf-st button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === v)); draw(); });
  $("#cf-lvl").onchange = e => { CF.lvl = e.target.value; draw(); };
  if ($("#cf-fac")) $("#cf-fac").onchange = e => { CF.fac = e.target.value; draw(); };
  $("#cf-esc").onchange = e => { CF.esc = e.target.checked; draw(); };
  draw(); autoRefresh();
}
async function pageCase(id) {
  const c = await api(`cases/${id}`);
  await demoClock();
  const dlRow = (title, sub, when, state, cls) => `<div class="d"><div><b>${title}</b>${sub ? `<small>${sub}</small>` : ""}</div><div>${when || "—"}</div><div class="${cls}">${state}</div></div>`;
  const left = (dl) => { if (!CLOCK) return ""; const h = hDiff(dl, CLOCK); return h >= 0 ? `متبقٍ ${vu(dur(h))}` : `متأخر ${vu(dur(-h))}`; };
  const ackDl = addH(c.opened_ts, 1), actDl = addH(c.opened_ts, 24), regDl = addH(c.opened_ts, 72);
  const dls = [
    dlRow(`فتح البلاغ تلقائيًا · المستوى ${LV[c.level] || c.level}`, "", dv(c.opened_ts), "تم", "st-done"),
    dlRow("تأكيد الاستلام · خلال ساعة", "مدير المنشأة أو المهندس أو المدير", `المهلة ${dv(ackDl)}`, c.ack_ts ? `تم ${dv(c.ack_ts)}` : c.esc_manager ? "متأخر · صُعّد للمدير" : c.status === "closed" ? "—" : left(ackDl), c.ack_ts ? "st-done" : c.esc_manager ? "st-late" : "st-wait"),
    dlRow("تسجيل الإجراء · خلال 24 ساعة", "تبديل الكربون يُسجَّل من «بدء/إنهاء تبديل الكربون»", `المهلة ${dv(actDl)}`, c.action_ts ? `تم ${dv(c.action_ts)}${c.action_note ? ` · ${esc(c.action_note)}` : ""}` : c.status === "closed" || c.status === "verifying" ? "—" : left(actDl), c.action_ts ? "st-done" : CLOCK && hDiff(actDl, CLOCK) < 0 && !["closed", "verifying"].includes(c.status) ? "st-late" : "st-wait"),
    dlRow("التحقق · 24 ساعة سليمة", "يبدأ بعد الإجراء أو انتهاء تبديل الكربون", c.verified_ts ? dv(c.verified_ts) : "", c.verified_ts ? "اكتمل" : c.status === "verifying" ? `جاري: ${vu(num(c.green_run))} من 288 دورة` : `${vu(num(c.green_run || 0))} من 288 دورة · لم يبدأ`, c.verified_ts ? "st-done" : c.status === "verifying" ? "st-run" : "st-wait"),
    dlRow("الإغلاق · ETMA", "إغلاق عادي بعد التحقق، أو استثنائي مع سبب", c.closed_ts ? dv(c.closed_ts) : "", c.closed_ts ? "مغلق" : "لم يُغلق", c.closed_ts ? "st-done" : "st-wait"),
    dlRow("الرفع للجهة الرقابية · 72 ساعة", "إذا لم يُغلق البلاغ حسب الاتفاق", dv(regDl), c.status === "closed" ? "—" : c.esc_regulator ? "جاهز للرفع حسب الاتفاق" : CLOCK ? `بعد ${vu(dur(hDiff(regDl, CLOCK)))}` : "—", c.esc_regulator && c.status !== "closed" ? "st-late" : "st-wait")].join("");
  const peak = `<p class="mt12"><b>أعلى فرق بنزين (بعد − قبل):</b> ${vu(num(c.peak_dB, 1), "ppb")} عند الحساس (≈ ${vu(num(c.peak_dB * c.dilution / 1000, 1), "ppm")} في المدخنة)</p>${c.peak_dB < 0 ? `<p class="cap">قيمة سالبة: البنزين بعد الجهاز أقل من قبله.</p>` : ""}`;
  const rows = c.window.map(w => ({t: w.ts, b0: w.b0, b1: w.b1, status: w.status}));
  const cid = mount("casech", devChart, rows, {stepMin: 5});
  const btns = caseButtons(c);
  await shell("home", `البلاغ <span class="mono">${esc(c.code)}</span>`, `<div class="stack"><p class="mut" style="margin:0">${esc(c.fname)} <span class="mono">${esc(c.fcode)}</span> · <span class="mono">${esc(c.scode)}</span> · ${esc(c.regulator)}</p>
    ${verdictStrip(c.level === "purple" ? "purple" : c.status === "closed" ? "green" : "red", esc(c.summary), "", "", `${tag(c.level)} ${tag(c.status, CST)}`)}
    <div class="row noprint sticky-act" id="case-acts">${btns}</div><p class="cap" style="margin-top:-12px">الأزرار حسب الدور: التأكيد والإجراء للمنشأة والمدير · الإغلاق لـ ETMA والمدير، ويصبح «إغلاق البلاغ» بعد اكتمال التحقق.</p>
    <div class="g84"><div class="stack">${panel("المهل حسب اتفاق البرنامج", `<div class="dl">${dls}</div>${peak}`, {act: prov("rule")})}
    ${panel("أول ساعة بعد فتح البلاغ", `${LEG_DEV}<div class="fig h-md mt8" id="${cid}"></div><div class="tbl-wrap mt12"><table><thead><tr><th>الوقت</th><th class="n">بنزين قبل</th><th class="n">بنزين بعد</th><th class="n">الفرق</th><th class="n">تولوين قبل</th><th class="n">تولوين بعد</th><th>الحالة</th></tr></thead><tbody>
      ${c.window.map(w => `<tr><td>${dv(w.ts)}</td><td class="n">${num(w.b0, 1)}</td><td class="n">${num(w.b1, 1)}</td><td class="n">${vu(num(w.dB, 1))}</td><td class="n">${num(w.t0, 1)}</td><td class="n">${num(w.t1, 1)}</td><td>${tag(w.status)}</td></tr>`).join("")}</tbody></table></div>`,
      {meta: "كل 5 دقائق · ppb عند الحساس", act: prov("sim")})}</div>
    <div class="stack">${panel("سجل البلاغ", `<ul class="timeline">${c.events.map(e => `<li><b>${esc(e.event)}</b> — ${esc(e.actor)}<small>${dv(e.ts)}${e.note ? " · " + esc(e.note) : ""}</small></li>`).join("")}</ul>`)}</div></div></div>`,
    {crumbs: `<a href="#home">نظرة عامة</a> › <a href="#cases">البلاغات</a> › <span class="mono">${esc(c.code)}</span>`});
  wireCaseActs($("#main"), [c]); drawCharts(); autoRefresh();
}
function incidentDoc(c) {
  return `<article class="doc"><div class="dh">${LOGO.replace(/#F3EFE6/g, "#0B2233")}<div><h1>تقرير حادثة انبعاثات</h1><div class="cap">مُعد آليًا من مِسبار لتقديمه للجهة الرقابية. البيانات من حساس قياس مقارن قبل جهاز المعالجة وبعده.</div></div><span class="right mono"><b>${esc(c.code)}</b></span></div>
  <table class="kv"><tbody><tr><td>المنشأة</td><td>${esc(c.fname)} (<span class="mono">${esc(c.fcode)}</span>)</td></tr><tr><td>السجل التجاري</td><td class="mono">${esc(c.cr_number)}</td></tr><tr><td>الترخيص البيئي</td><td class="mono">${esc(c.env_license || "—")}</td></tr>
  <tr><td>الموقع</td><td>${esc(c.city)} · ${esc(c.address || "")}</td></tr><tr><td>الجهة الرقابية</td><td>${esc(c.regulator)}</td></tr>
  <tr><td>الجهاز</td><td><span class="mono">${esc(c.scode)}</span> · نسبة التخفيف ${vu("1:" + num(c.dilution))}</td></tr><tr><td>المستوى</td><td>${LV[c.level]}</td></tr>
  <tr><td>بداية الحادثة</td><td>${dv(c.opened_ts)}</td></tr><tr><td>الحالة</td><td>${CST[c.status]} ${c.closed_ts ? "· أُغلق " + dv(c.closed_ts) : ""}</td></tr>
  <tr><td>الوصف</td><td>${esc(c.summary)}</td></tr><tr><td>أعلى فرق بنزين</td><td>${vu(num(c.peak_dB, 1), "ppb")} عند الحساس ≈ ${vu(num(c.peak_dB * c.dilution / 1000, 1), "ppm")} في المدخنة</td></tr></tbody></table>
  <h2>القراءات (أول 6 ساعات)</h2><table><thead><tr><th>الوقت</th><th class="n">بنزين قبل</th><th class="n">بنزين بعد</th><th class="n">تولوين قبل</th><th class="n">تولوين بعد</th><th>الحالة</th></tr></thead><tbody>
  ${c.window.map(w => `<tr><td>${dv(w.ts)}</td><td class="n">${num(w.b0, 1)}</td><td class="n">${num(w.b1, 1)}</td><td class="n">${num(w.t0, 1)}</td><td class="n">${num(w.t1, 1)}</td><td>${LV[w.status]}</td></tr>`).join("")}</tbody></table>
  <h2>الإجراءات</h2><ul>${c.events.map(e => `<li>${dv(e.ts)} — ${esc(e.event)} (${esc(e.actor)}) ${esc(e.note || "")}</li>`).join("")}</ul>
  <p class="cap">القيم بالأجزاء في المليار عند الحساس بعد التخفيف. الأرقام الحالية من بيانات محاكاة.</p></article>`;
}
async function pageIncident(id) {
  const c = await api(`reports/incident/${id}`);
  await shell("reports", `تقرير الحادثة <span class="mono">${esc(c.code)}</span>`, `<div class="noprint row" style="margin-bottom:16px"><button class="btn" id="inc-print">طباعة / حفظ PDF</button><button class="btn sec" id="inc-pdf">تنزيل PDF</button><a class="btn sec" href="#case-${c.id}">رجوع للبلاغ</a></div>${incidentDoc(c)}`,
    {crumbs: `<a href="#reports">التقارير والتحليلات</a> › تقرير حادثة`});
  $("#inc-print").onclick = () => window.print();
  $("#inc-pdf").onclick = () => downloadPdf($("#inc-pdf"), "incident", {case: c.id});
}

/* ------------------------- facilities: directory + profile (4.5) ------------------------- */
const FD = {q: "", city: "", ftype: "", reg: "", st: "all", sel: new Set()};
async function pageFacilities() {
  if (!isOps()) return pageFacility(null);
  const fs = await get("facilities");
  const cnt = k => k === "all" ? fs.length : fs.filter(f => f.status === k).length;
  const opt = (arr, cur, all) => `<option value="">${all}</option>${arr.map(v => `<option ${v === cur ? "selected" : ""}>${esc(v)}</option>`).join("")}`;
  const uniq = k => [...new Set(fs.map(f => f[k]).filter(Boolean))];
  const filters = `<div class="filters"><input type="search" id="fd-q" placeholder="بحث بالاسم أو الرقم أو السجل التجاري" aria-label="بحث" value="${esc(FD.q)}">
    <select id="fd-city" aria-label="المدينة">${opt(uniq("city"), FD.city, "كل المدن")}</select><select id="fd-ftype" aria-label="النشاط">${opt(uniq("ftype"), FD.ftype, "كل الأنشطة")}</select><select id="fd-reg" aria-label="الجهة الرقابية">${opt(uniq("regulator"), FD.reg, "كل الجهات الرقابية")}</select></div>
    <div class="mt12">${segm("fd-st", [["all", `الكل <span class="cnt">${cnt("all")}</span>`], ["active", `مفعّلة <span class="cnt">${cnt("active")}</span>`], ["pending", `قيد المراجعة <span class="cnt">${cnt("pending")}</span>`], ["rejected", `مرفوضة <span class="cnt">${cnt("rejected")}</span>`], ["suspended", `موقوفة <span class="cnt">${cnt("suspended")}</span>`]], FD.st, "حالة المنشأة")}</div>`;
  await shell("facilities", "المنشآت", `<div class="stack">${panel("دليل المنشآت", `${filters}<div id="fd-list" class="mt12"></div>`, {act: can.users() ? `<button class="btn" id="fd-add">+ إضافة منشأة</button>` : "", foot: "حالة الرصد لكل منشأة تظهر في «نظرة عامة» وفي ملفها"})}<div id="fd-cmp"></div></div>`);
  const draw = () => {
    const q = FD.q.toLowerCase(), L = fs.filter(f => (FD.st === "all" || f.status === FD.st) && (!FD.city || f.city === FD.city) && (!FD.ftype || f.ftype === FD.ftype) && (!FD.reg || f.regulator === FD.reg)
      && (!q || [f.name, f.code, f.cr_number].some(v => String(v || "").toLowerCase().includes(q))));
    $("#fd-list").innerHTML = (L.length ? `<div class="tbl-wrap"><table class="cards"><thead><tr><th><span class="sr">تحديد</span></th><th>المنشأة</th><th>الرقم</th><th>السجل التجاري</th><th>المدينة</th><th>النشاط</th><th>الجهة الرقابية</th><th>حالة الطلب</th><th class="n">أجهزة</th><th class="n">بلاغات مفتوحة</th><th>قُبلت</th>${FD.st === "pending" ? "<th></th>" : ""}</tr></thead><tbody>
      ${L.map(f => `<tr><td><input type="checkbox" data-sel="${f.id}" aria-label="تحديد ${esc(f.name)}" ${FD.sel.has(f.id) ? "checked" : ""}></td><td data-l="المنشأة"><a href="#fac-${f.id}"><b>${esc(f.name)}</b></a></td><td data-l="الرقم" class="mono">${esc(f.code || "—")}</td><td data-l="السجل التجاري" class="mono">${esc(f.cr_number)}</td>
      <td data-l="المدينة">${esc(f.city)}</td><td data-l="النشاط">${esc(f.ftype)}</td><td data-l="الجهة الرقابية" style="font-size:12px">${esc(f.regulator)}</td><td data-l="حالة الطلب">${tag(f.status, FST)}</td><td class="n" data-l="أجهزة">${f.sensors.length}</td><td class="n" data-l="بلاغات مفتوحة">${f.open_cases}</td><td data-l="قُبلت">${f.approved_at ? dv(f.approved_at) : "—"}</td>
      ${FD.st === "pending" ? `<td>${can.approve() ? `<div class="row"><button class="btn sm" data-appr="${f.id}">قبول</button><button class="btn sm crit" data-rej="${f.id}">رفض</button></div>` : ""}</td>` : ""}</tr>`).join("")}</tbody></table></div>`
      : empty(FD.st === "pending" ? "لا توجد طلبات قيد المراجعة الآن." : FD.st === "suspended" ? "لا توجد منشآت موقوفة. (الإيقاف غير متاح في الخادم الحالي.)" : "لا توجد منشآت تطابق التصفية."))
      + `<div class="row mt12 noprint"><span class="cap">محدد: ${FD.sel.size}</span><button class="btn sm sec" id="fd-cmp-btn" ${FD.sel.size ? "" : "disabled"}>قارن المحدد</button></div>`;
    $$("[data-sel]").forEach(c => c.onchange = () => { const i = +c.dataset.sel; c.checked ? FD.sel.add(i) : FD.sel.delete(i); draw(); });
    $("#fd-cmp-btn").onclick = compare; wireApprovals($("#fd-list"));
  };
  const compare = safe(async () => {
    const ids = [...FD.sel]; const r = await api(`ai/compare?ids=${ids.join(",")}`);
    const missing = ids.filter(i => { const f = fs.find(x => x.id === i); return f && !r.rows.find(x => x.code === f.code); }).map(i => fs.find(x => x.id === i));
    $("#fd-cmp").innerHTML = panel("مقارنة المنشآت المحددة", `<div class="tbl-wrap"><table class="cards"><thead><tr><th>المنشأة</th><th>الجهاز</th><th>الحالة الآن</th><th class="n wrap">إزالة البنزين 30 يومًا (متوسط · أدنى)</th><th class="n wrap">أعلى قيمة للمدخنة 30 يومًا</th><th class="n wrap">ساعات أحمر · أصفر (30 يومًا)</th><th class="n wrap">بلاغات 90 يومًا</th><th class="n wrap">متوسط زمن التأكيد</th></tr></thead><tbody>
      ${r.rows.map(x => `<tr><td data-l="المنشأة"><b>${esc(x.facility.split(" — ")[0])}</b> <span class="mono">${esc(x.code)}</span></td><td class="mono" data-l="الجهاز">${esc(x.sensor)}</td><td data-l="الحالة الآن">${tag(x.status_now)}</td><td class="n" data-l="الإزالة">${vu(pct(x.removal_benzene_mean_30d, 1) + " · " + pct(x.removal_benzene_min_30d, 1))}</td>
      <td class="n" data-l="المدخنة">${vu(num(x.stack_voc_max_mg_m3_30d, 1), "mg/m³")}</td><td class="n" data-l="ساعات">${vu(num(x.hours_red_30d) + " · " + num(x.hours_yellow_30d))}</td><td class="n" data-l="بلاغات">${num(x.cases_90d)}</td><td class="n" data-l="التأكيد">${x.mean_ack_h == null ? "—" : vu(num(x.mean_ack_h, 1), "ساعة")}</td></tr>`).join("")}
      ${missing.map(f => `<tr><td><b>${esc(f.name.split(" — ")[0])}</b> <span class="mono">${esc(f.code || "")}</span></td><td colspan="7" class="cap">لا جهاز · لا ترجع بيانات مقارنة</td></tr>`).join("")}</tbody></table></div>`,
      {pad: false, meta: `<code>/api/ai/compare?ids=${ids.join(",")}</code>`, act: prov("derived", "مشتق من قراءات الأجهزة"), foot: "المنشأة بدون جهاز مِسبار لا ترجع لها بيانات مقارنة. القيم من قراءات محاكاة."});
    $("#fd-cmp").scrollIntoView({behavior: "smooth", block: "start"});
  });
  let qt; $("#fd-q").oninput = e => { clearTimeout(qt); qt = setTimeout(() => { FD.q = e.target.value; draw(); }, 150); };
  ["city", "ftype", "reg"].forEach(k => $("#fd-" + k).onchange = e => { FD[k] = e.target.value; draw(); });
  onSeg("fd-st", v => { FD.st = v; $$("#fd-st button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === v)); draw(); });
  if ($("#fd-add")) $("#fd-add").onclick = addFacilityPanel;
  draw();
}
function regFields() {
  const opt = a => a.map(v => `<option>${esc(v)}</option>`).join("");
  return `<h3>بيانات المنشأة</h3><label>اسم المنشأة<input name="name" required maxlength="120"></label>
  <div class="g2" style="gap:12px"><label>رقم السجل التجاري (10 أرقام)<input name="cr_number" required pattern="\\d{10}" inputmode="numeric"></label><label>رقم الترخيص البيئي<input name="env_license" maxlength="40"></label></div>
  <div class="g2" style="gap:12px"><label>المدينة<select name="city">${opt(META.cities)}</select></label><label>نوع النشاط<select name="ftype">${opt(META.ftypes)}</select></label></div>
  <label>الجهة الرقابية<select name="regulator">${opt(META.regulators)}</select></label><label>العنوان<input name="address" maxlength="200"></label>
  <div class="g2" style="gap:12px"><label>خط العرض (اختياري)<input name="lat" inputmode="decimal"></label><label>خط الطول (اختياري)<input name="lon" inputmode="decimal"></label></div>
  <h3>حساب مدير المنشأة</h3><div class="g2" style="gap:12px"><label>الاسم<input name="mgr_name" required></label><label>الجوال<input name="mgr_phone" required inputmode="tel"></label></div>
  <label>البريد الإلكتروني<input name="mgr_email" type="email" required></label><label>كلمة المرور (8 خانات على الأقل)<input name="password" type="password" minlength="8" required autocomplete="new-password"></label>
  <label class="chk"><input type="checkbox" name="agree"><span>أوافق على اتفاق برنامج التحقق: بيانات القياس ملك المنشأة، وETMA تشوف نتائج الدورات والبلاغات فقط، والبلاغ اللي ما ينقفل خلال 72 ساعة يُرفع للجهة الرقابية، وفي الطوارئ تبلّغ المنشأة المركز الوطني فورًا.</span></label>`;
}
function addFacilityPanel() {
  modal(`<h2>إضافة منشأة</h2><p class="sub">نفس نموذج التسجيل: يُرسل الطلب ثم يتبع مسار القبول المعتاد.</p><form id="af">${regFields()}<div id="ae" class="err"></div><div class="row"><button class="btn">إرسال الطلب</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
  $("#af").onsubmit = async e => { e.preventDefault(); $("#ae").textContent = ""; try { const r = await api("register", {body: form(e.target)}); closeModal(); toast(`تم إرسال الطلب #${r.facility_id}`); route(); } catch (x) { $("#ae").textContent = x.message; } };
}
async function pageFacility(fid, tab) {
  const own = !fid; fid = fid || (ME.facility && ME.facility.id);
  if (!fid) return pageHome();
  const f = await get(`facilities/${fid}`), active = f.status === "active";
  const base = own ? "#facility" : `#fac-${fid}`;
  const T = [...(active ? [["monitor", "الرصد"]] : []), ["file", "الملف"], ["carbon", "الصيانة والكربون"], ["cases", "البلاغات"], ["reports", "التقارير"]];
  const def = own || !active ? "file" : "monitor";
  if (!T.find(t => t[0] === tab)) tab = def;
  const cs = (await get("cases").catch(() => [])).filter(c => c.facility_id === fid), open = cs.filter(c => c.status !== "closed");
  const tabs = T.map(([k, l]) => `<a class="tab ${k === tab ? "on" : ""}" ${k === tab ? 'aria-current="page"' : ""} href="${base}${k === def ? "" : "/" + k}">${l}${k === "cases" && open.length ? ` <span class="cnt">${open.length}</span>` : ""}</a>`).join("");
  const head = `<div class="row" style="gap:8px 16px">${tag(f.status, FST)}<span>رقم المنشأة <b class="mono">${esc(f.code || "لم يُعيّن")}</b></span><span class="mut">${esc(f.city)} · ${esc(f.ftype)}</span>
    ${active ? `<span>الحالة الآن ${tag(f.worst)}</span>` : ""}${open.map(c => `<a class="tag t-open" href="#case-${c.id}">بلاغ مفتوح <span class="mono">${esc(c.code)}</span></a>`).join(" ")}</div>`;
  let body = "", after = () => {};
  if (tab === "monitor") { const m = await facMonitor(fid, 72); body = m.html; after = () => { wireSensor(); wireCaseActs($("#main"), m.open); }; }
  else if (tab === "file") { body = facFile(f); after = () => wireFile(f); }
  else if (tab === "carbon") { const r = await facCarbon(f); body = r; after = () => wireSensor(); }
  else if (tab === "cases") { body = panel(`بلاغات المنشأة (${cs.length})`, casesTable(cs, {noFac: true}), {pad: !cs.length}); after = () => wireCases(); }
  else { body = panel("التقارير", `<p class="mut">التقارير تُجهَّز من مساحة «التقارير والتحليلات» لهذه المنشأة.</p><div class="row">
    <button class="btn sec" data-rep="monthly">التقرير الشهري</button><button class="btn sec" data-rep="report">التقرير التحليلي</button>${can.notice() ? `<button class="btn sec" data-rep="notice">مسودة إشعار تحذيري</button>` : ""}</div>`);
    after = () => $$("[data-rep]").forEach(b => b.onclick = () => { REP.type = b.dataset.rep; REP.fac = fid; go("reports"); }); }
  await shell(own ? "facility" : "facilities", esc(f.name), `<div class="stack">${head}${body}</div>`, {tabs, crumbs: own ? "" : `<a href="#facilities">المنشآت</a> › ${esc(f.name.split(" — ")[0])}`});
  after(); if (tab === "monitor") autoRefresh();
}
function facFile(f) {
  const ed = can.editFac(), ops = can.sensors();
  const units = f.units.length ? `<div class="tbl-wrap"><table><thead><tr><th>الرمز</th><th>الاسم</th><th>النوع</th><th class="n">الكربون</th><th class="n">جدول التبديل</th><th>آخر تبديل</th></tr></thead><tbody>${f.units.map(u => `<tr><td class="mono">${esc(u.code)}</td><td>${esc(u.name)}</td><td>${esc(META.utypes[u.utype] || u.utype)}</td><td class="n">${u.carbon_lb != null ? vu(num(u.carbon_lb)) + " رطل" : "—"}</td><td class="n">${u.change_days != null ? num(u.change_days) + " يومًا" : "—"}</td><td>${dv(u.last_change)}</td></tr>`).join("")}</tbody></table></div>` : empty("لا توجد أجهزة معالجة.", true);
  const sens = f.sensor_rows.length ? `<div class="tbl-wrap"><table><thead><tr><th>الرمز</th><th>يراقب</th><th>المفتاح</th><th>التخفيف</th><th>آخر قراءة</th><th>الحالة الآن</th><th></th></tr></thead><tbody>${f.sensor_rows.map(s => { const sm = f.sensors.find(x => x.id === s.id) || {};
    return `<tr><td class="mono">${esc(s.code)}</td><td class="mono">${esc((f.units.find(u => u.id === s.unit_id) || {}).code || "—")}</td><td class="mono">…${esc(s.key_last4)}</td><td>${vu("1:" + num(s.dilution))}</td><td>${dv(s.last_seen)}</td><td>${tag(sm.status || "none")}</td><td>${ops ? `<button class="btn sm sec" data-rot="${s.id}" data-code="${esc(s.code)}">مفتاح جديد</button>` : ""}</td></tr>`; }).join("")}</tbody></table></div>` : empty("لا توجد أجهزة مِسبار مسجّلة.", true);
  const contacts = f.contacts.length ? `<div class="tbl-wrap"><table class="cards"><thead><tr><th>الاسم</th><th>الدور</th><th>الجوال</th><th>البريد</th><th>مناوب</th><th></th></tr></thead><tbody>${f.contacts.map(c => `<tr><td data-l="الاسم">${esc(c.name)}</td><td data-l="الدور">${esc(c.role)}</td><td data-l="الجوال" class="mono">${esc(c.phone)}</td><td data-l="البريد" class="mono">${esc(c.email)}</td><td data-l="مناوب">${c.on_call ? "نعم" : "—"}</td><td>${ed ? `<button class="btn sm crit" data-delc="${c.id}">حذف</button>` : ""}</td></tr>`).join("")}</tbody></table></div>` : empty("لا توجد جهات اتصال.", true);
  const users = `<div class="tbl-wrap"><table><thead><tr><th>الاسم</th><th>البريد</th><th>الدور</th></tr></thead><tbody>${f.users.map(x => `<tr><td>${esc(x.name)}</td><td class="mono">${esc(x.email)}</td><td><span class="role-tag">${ROLE[x.role] || esc(x.role)}</span></td></tr>`).join("")}</tbody></table></div>`;
  const kv = `<table class="kv" id="ff-view"><tbody><tr><td>الاسم</td><td>${esc(f.name)}</td></tr><tr><td>السجل التجاري</td><td class="mono">${esc(f.cr_number)}</td></tr><tr><td>الترخيص البيئي</td><td class="mono">${esc(f.env_license || "—")}</td></tr>
    <tr><td>المدينة</td><td>${esc(f.city)}</td></tr><tr><td>النشاط</td><td>${esc(f.ftype)}</td></tr><tr><td>الجهة الرقابية</td><td>${esc(f.regulator)}</td></tr><tr><td>العنوان</td><td>${esc(f.address || "—")}</td></tr>
    <tr><td>الإحداثيات</td><td>${f.lat != null && f.lon != null ? vu(num(f.lat, 2) + ", " + num(f.lon, 2)) : "—"}</td></tr><tr><td>اتفاق البرنامج</td><td>${dv(f.agreement_at)}</td></tr><tr><td>القبول</td><td>${f.approved_at ? dv(f.approved_at) : "—"}</td></tr></tbody></table>`;
  const frm = ed ? `<form id="ff" hidden><label>الاسم<input name="name" value="${esc(f.name)}"></label>
    <div class="g2" style="gap:12px"><label>المدينة<select name="city">${META.cities.map(c => `<option ${c === f.city ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
    <label>النشاط<select name="ftype">${META.ftypes.map(c => `<option ${c === f.ftype ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label></div>
    <label>الجهة الرقابية<select name="regulator">${META.regulators.map(c => `<option ${c === f.regulator ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
    <label>الترخيص البيئي<input name="env_license" value="${esc(f.env_license || "")}"></label><label>العنوان<input name="address" value="${esc(f.address || "")}"></label>
    <div class="row"><button class="btn">حفظ</button><button type="button" class="btn sec" id="ff-cancel">إلغاء</button></div></form>` : "";
  return `<div class="g2">${panel("بيانات المنشأة", kv + frm, {meta: "تعديل: مدير المنشأة والمدير", act: ed ? `<button class="btn sm sec" id="ff-edit">تعديل</button>` : ""})}
    ${panel("المستخدمون", users, {act: ed ? `<button class="btn sm sec" id="addu">+ إضافة مستخدم</button>` : "", pad: false})}</div>
    ${panel("أجهزة المعالجة", units, {act: ed ? `<button class="btn sm sec" id="addunit">+ إضافة جهاز معالجة</button>` : "", pad: !f.units.length})}
    ${panel("أجهزة مِسبار", sens, {meta: "تسجيل الجهاز وتجديد المفتاح: ETMA والمدير", act: ops && f.status === "active" ? `<button class="btn sm" id="addsens">+ تسجيل جهاز مِسبار</button>` : "", pad: !f.sensor_rows.length,
      foot: "المفتاح يظهر مرة واحدة عند التسجيل، ويُحفظ في البوابة الطرفية · البوابة ترسل إلى <code>POST /api/ingest</code> مع <code>X-Device-Key</code> · تجديد المفتاح يوقف القديم فورًا"})}
    ${panel("جهات الاتصال للتنبيهات", contacts, {act: ed ? `<button class="btn sm sec" id="addc">+ إضافة جهة اتصال</button>` : "", pad: !f.contacts.length, foot: "المناوبون يصلهم الاتصال الآلي والرسائل في الطوارئ"})}`;
}
function wireFile(f) {
  const fid = f.id;
  if ($("#ff-edit")) { $("#ff-edit").onclick = () => { $("#ff").hidden = false; $("#ff-view").hidden = true; $("#ff-edit").hidden = true; $("#ff [name=name]").focus(); };
    $("#ff-cancel").onclick = () => { $("#ff").hidden = true; $("#ff-view").hidden = false; $("#ff-edit").hidden = false; };
    $("#ff").onsubmit = safe(async e => { e.preventDefault(); await api(`facilities/${fid}`, {method: "PUT", body: form(e.target)}); toast("تم الحفظ"); route(); }); }
  if ($("#addunit")) $("#addunit").onclick = () => { modal(`<h2>إضافة جهاز معالجة</h2><form id="uf"><label>الاسم<input name="name" required></label><label>النوع<select name="utype">${Object.entries(META.utypes).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
    <div class="g2" style="gap:12px"><label>كمية الكربون (رطل)<input name="carbon_lb" inputmode="decimal"></label><label>جدول التبديل (يوم)<input name="change_days" inputmode="decimal"></label></div><div class="row"><button class="btn">إضافة</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#uf").onsubmit = safe(async e => { e.preventDefault(); await api(`facilities/${fid}/units`, {body: form(e.target)}); closeModal(); route(); }); };
  if ($("#addsens")) $("#addsens").onclick = () => { modal(`<h2>تسجيل جهاز مِسبار</h2><form id="sf"><label>جهاز المعالجة اللي يراقبه<select name="unit_id">${f.units.map(u => `<option value="${u.id}">${esc(u.code)} — ${esc(u.name)}</option>`).join("")}</select></label><label>نسبة التخفيف<input name="dilution" value="200" inputmode="numeric"></label><div class="row"><button class="btn">تسجيل</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#sf").onsubmit = safe(async e => { e.preventDefault(); const x = await api(`facilities/${fid}/sensors`, {body: form(e.target)});
      modal(`<h2>تم تسجيل <span class="mono">${esc(x.code)}</span></h2><p>هذا مفتاح الجهاز، يظهر <b>مرة وحدة بس</b>. يُحفظ في البوابة الطرفية للجهاز:</p><div class="key">${esc(x.api_key)}</div><p class="sub mt8">البوابة ترسل القراءات إلى <span class="mono">POST /api/ingest</span> مع الترويسة <span class="mono">X-Device-Key</span>.</p><button class="btn" id="key-done">تم</button>`);
      $("#key-done").onclick = () => { closeModal(); route(); }; }); };
  $$("[data-rot]").forEach(b => b.onclick = () => { modal(`<h2>إصدار مفتاح جديد</h2><p>إصدار مفتاح جديد للجهاز <span class="mono">${esc(b.dataset.code)}</span> يوقف المفتاح الحالي فورًا. متأكدين؟</p><div class="row"><button class="btn crit fill" id="rot-ok">إصدار مفتاح جديد</button><button type="button" class="btn sec" data-close>إلغاء</button></div>`);
    $("#rot-ok").onclick = safe(async () => { const x = await api(`sensors/${b.dataset.rot}/rotate-key`, {body: {}}); modal(`<h2>مفتاح جديد</h2><div class="key">${esc(x.api_key)}</div><p class="sub mt8">المفتاح القديم توقف. يظهر هذا المفتاح مرة واحدة.</p><button class="btn" id="key-done">تم</button>`); $("#key-done").onclick = () => { closeModal(); route(); }; }); });
  if ($("#addc")) $("#addc").onclick = () => { modal(`<h2>جهة اتصال</h2><form id="cf"><label>الاسم<input name="name" required></label><label>الدور<input name="role" placeholder="مهندس البيئة / مناوب / السلامة"></label><label>الجوال<input name="phone" required></label><label>البريد<input name="email" type="email"></label><label class="chk"><input type="checkbox" name="on_call"> مناوب (يوصله اتصال الطوارئ)</label><div class="row"><button class="btn">إضافة</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#cf").onsubmit = safe(async e => { e.preventDefault(); await api(`facilities/${fid}/contacts`, {body: form(e.target)}); closeModal(); route(); }); };
  $$("[data-delc]").forEach(b => b.onclick = safe(async () => { b.disabled = true; await api(`contacts/${b.dataset.delc}`, {method: "DELETE"}); route(); }));
  if ($("#addu")) $("#addu").onclick = () => { modal(`<h2>إضافة مستخدم</h2><form id="af"><label>الاسم<input name="name" required></label><label>البريد<input name="email" type="email" required></label><label>الجوال<input name="phone"></label><label>الدور<select name="role"><option value="engineer">مهندس بيئة</option><option value="manager">مدير منشأة</option></select></label><label>كلمة مرور مؤقتة<input name="password" minlength="8" required></label><div class="err" id="ae"></div><div class="row"><button class="btn">إضافة</button><button type="button" class="btn sec" data-close>إلغاء</button></div></form>`);
    $("#af").onsubmit = async e => { e.preventDefault(); try { await api(`facilities/${fid}/users`, {body: form(e.target)}); closeModal(); route(); } catch (x) { $("#ae").textContent = x.message; } }; };
}
async function facCarbon(f) {
  const ser = await Promise.all(f.sensors.map(s => api(`sensors/${s.id}/series?hours=1`).catch(() => null)));
  const units = f.units.length ? `<div class="tbl-wrap"><table><thead><tr><th>الوحدة</th><th>النوع</th><th class="n">الكربون</th><th class="n">جدول التبديل</th><th>آخر تبديل</th></tr></thead><tbody>${f.units.map(u => `<tr><td><span class="mono">${esc(u.code)}</span> ${esc(u.name)}</td><td>${esc(META.utypes[u.utype] || u.utype)}</td><td class="n">${u.carbon_lb != null ? vu(num(u.carbon_lb)) + " رطل" : "—"}</td><td class="n">${u.change_days != null ? num(u.change_days) + " يومًا" : "—"}</td><td>${dv(u.last_change)}</td></tr>`).join("")}</tbody></table></div>` : empty("لا توجد أجهزة معالجة.", true);
  return `<div class="stack">${panel("أجهزة المعالجة والكربون", units, {pad: !f.units.length})}${ser.filter(Boolean).map(d => { const S = d.state || {}, yn = S.yn || {};
    const mbtn = can.maint() ? (S.maintenance ? `<button class="btn" data-mend="${d.sensor.id}">إنهاء تبديل الكربون</button>` : `<button class="btn sec" data-mstart="${d.sensor.id}">بدء تبديل الكربون</button>`) : "";
    return panel(`سجل تبديل الكربون · <span class="mono">${esc(d.sensor.code)}</span>`, `<div class="row" style="margin-bottom:12px">${S.maintenance ? tag("maintenance") : ""}<span>الاختراق الآن ${vu(yn.ratio_now == null ? "—" : pct(yn.ratio_now, 1))}</span><span class="mut">· ${YN[yn.status] || "—"}</span>${yn.hours_left != null ? `<span class="mut">· Yoon–Nelson: باقي تقريبًا ${yn.hours_left < 1 ? "أقل من ساعة" : vu(num(yn.hours_left), "ساعة")} لين 10%</span>` : ""}</div>
      ${d.maintenance.length ? `<div class="tbl-wrap"><table><thead><tr><th>البداية</th><th>النهاية</th><th class="n">الكربون (رطل)</th><th>ملاحظة</th></tr></thead><tbody>${d.maintenance.map(m => `<tr><td>${dv(m.start_ts)}</td><td>${dv(m.end_ts)}</td><td class="n">${num(m.carbon_lb)}</td><td>${esc(m.note)}</td></tr>`).join("")}</tbody></table></div>`
        : empty(`لا توجد عمليات تبديل مسجّلة في مِسبار لهذا الجهاز.${d.unit && d.unit.last_change ? ` آخر تبديل في بيانات الوحدة: ${dv(d.unit.last_change)}` : ""}`)}`,
      {act: mbtn ? `<span class="noprint">${mbtn}</span>` : "", foot: "آخر 5 عمليات · بعد «إنهاء تبديل الكربون» يراقب مِسبار 24 ساعة، وأي بلاغ مفتوح ينتقل لمرحلة التحقق"}); }).join("")}</div>`;
}

/* ------------------------- reports workspace (4.6) ------------------------- */
const REP = {type: "monthly", fac: null, month: null, days: 7, cs: null};
const RKIND = {monthly: "التقرير الشهري", report: "تقرير تحليلي", incident: "تقرير حادثة", notice: "مسودة إشعار تحذيري"};
async function downloadPdf(btn, kind, args) {
  const label = btn.textContent; btn.disabled = true; btn.textContent = "جاري تجهيز PDF…";
  try {
    const r = await fetch("/api/chat/pdf", {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json"}, body: JSON.stringify({kind, args})});
    if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || "تعذر تجهيز الملف"); }
    const blob = await r.blob(), cd = r.headers.get("Content-Disposition") || "", m = cd.match(/filename="([^"]+)"/);
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = m ? m[1] : "misbar.pdf";
    document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
    btn.textContent = "✓ تم التنزيل";
  } catch (e) { btn.textContent = "⚠ " + e.message; }
  finally { setTimeout(() => { btn.disabled = false; btn.textContent = label; }, 2500); }
}
function monthlyDoc(d) {
  return `<article class="doc"><div class="dh">${LOGO.replace(/#F3EFE6/g, "#0B2233")}<div><h1>التقرير الشهري — ${vu(esc(d.month))}</h1><div class="cap">${esc(d.facility.name)} (<span class="mono">${esc(d.facility.code)}</span>) · ${esc(d.facility.regulator)}</div></div><span class="right">${prov("sim", "بيانات محاكاة")}</span></div>
  ${d.sensors.map(s => { const a = s.agg || {}; const n = a.n || 0; const share = k => n ? pct((a[k] || 0) / n, 1) : "—";
    return `<h2>الجهاز <span class="mono">${esc(s.code)}</span></h2><div class="kpis"><div><b>${vu(num(n))}</b><small>دورة قياس</small></div><div><b>${vu(share("g"))}</b><small>أخضر</small></div><div><b>${vu(share("r"))}</b><small>أحمر/طوارئ</small></div><div><b>${vu(a.b0 ? pct(1 - a.b1 / a.b0, 1) : "—")}</b><small>متوسط إزالة البنزين</small></div></div>
    <table><thead><tr><th>المؤشر</th><th>القيمة</th></tr></thead><tbody><tr><td>متوسط البنزين (ppb)</td><td>قبل ${vu(num(a.b0, 1))} · بعد ${vu(num(a.b1, 1))}</td></tr>
    <tr><td>متوسط التولوين (ppb)</td><td>قبل ${vu(num(a.t0, 1))} · بعد ${vu(num(a.t1, 1))}</td></tr><tr><td>دورات الحالات الأخرى</td><td>أصفر ${vu(num(a.y))} · غير حاسم ${vu(num(a.i))} · صيانة ${vu(num(a.m))}</td></tr>
    <tr><td>ساعات roll-up (أحمر)</td><td>${vu(num((a.r || 0) / 12, 1))}</td></tr></tbody></table>
    <h2>البلاغات</h2>${s.cases.length ? `<table><thead><tr><th>البلاغ</th><th>المستوى</th><th>الحالة</th><th>فُتح</th><th>أُغلق</th></tr></thead><tbody>${s.cases.map(c => `<tr><td class="mono">${esc(c.code)}</td><td>${LV[c.level]}</td><td>${CST[c.status]}</td><td>${dv(c.opened_ts)}</td><td>${dv(c.closed_ts)}</td></tr>`).join("")}</tbody></table>` : "<p class='mut'>لا يوجد.</p>"}
    <h2>تبديلات الكربون</h2>${s.maintenance.length ? `<table><thead><tr><th>البداية</th><th>النهاية</th><th class="n">الكمية</th></tr></thead><tbody>${s.maintenance.map(m => `<tr><td>${dv(m.start_ts)}</td><td>${dv(m.end_ts)}</td><td class="n">${vu(num(m.carbon_lb))} رطل</td></tr>`).join("")}</tbody></table>` : "<p class='mut'>لا يوجد.</p>"}`; }).join("") || empty("لا توجد أجهزة لهذه المنشأة.")}
  <p class="cap mt12">بيانات محاكاة. التقرير يُرسل للمنشأة وETMA، وETMA تضمّنه في تقريرها الدوري للجهة الرقابية.</p></article>`;
}
function analyticDoc(r) {
  const NM = {green: "سليم", yellow: "إنذار مبكر", red: "بلاغ", purple: "طوارئ", inconclusive: "غير حاسم", maintenance: "صيانة"};
  return `<article class="doc"><div class="dh">${LOGO.replace(/#F3EFE6/g, "#0B2233")}<div><h1>تقرير تحليلي · آخر ${r.days} ${r.days > 10 ? "يومًا" : "أيام"}</h1><div class="cap">مشتق من قراءات الأجهزة وقواعد المحرك</div></div><span class="right">${prov("sim", "بيانات محاكاة")}</span></div>
  ${r.facilities.map(F => `<h2>${esc(F.facility.name)} <span class="mono">${esc(F.facility.code || "")}</span></h2>${F.sensors.map(s => { const hb = s.hours_by_status || {}, tot = s.hours_total || 0; const cid = mount("ach-" + esc(s.sensor), devChart, s.chart_hourly || []);
    return `<div class="row"><span class="mono"><b>${esc(s.sensor)}</b></span>${tag(s.status_now)}</div>${s.reason_ar ? `<p class="mut mt8">${esc(s.reason_ar)}</p>` : ""}
    <div class="kpis"><div><b>${vu(pct(s.removal_benzene_mean, 1))}</b><small>متوسط إزالة البنزين</small></div><div><b>${vu(pct(s.removal_benzene_min, 1))}</b><small>أدنى ساعة</small></div><div><b>${vu("≥ " + num(s.stack_voc_max_mg_m3, 1))}</b><small>أعلى قيمة للمدخنة mg/m³</small></div><div><b>${vu(num(tot))}</b><small>ساعات مقيّمة</small></div></div>
    <table><thead><tr><th>الحالة</th><th class="n">ساعات</th><th class="n">النسبة</th></tr></thead><tbody>${Object.entries(hb).map(([k, v]) => `<tr><td>${NM[k] || k}</td><td class="n">${num(v)}</td><td class="n">${vu(pct(v / (tot || 1), 1))}</td></tr>`).join("")}</tbody></table>
    ${(s.anomalies_now || []).length ? `<h3 class="mt12">حالات غير طبيعية نشطة</h3><ul>${s.anomalies_now.map(a => `<li>${esc(a.type_ar)} · ${vu(num(a.hours))} ساعة — ${esc(a.explain_ar)}</li>`).join("")}</ul>` : ""}
    <div class="fig h-md mt12" id="${cid}"></div>`; }).join("") || `<p class="mut">لا توجد أجهزة.</p>`}
    ${(F.open_cases || []).length ? `<p><b>بلاغات مفتوحة:</b> ${F.open_cases.map(c => `<span class="mono">${esc(c.code)}</span>`).join("، ")}</p>` : ""}`).join("")}</article>`;
}
function noticeDoc(n) {
  if (!n.needed) return `<article class="doc">${empty(esc(n.note_ar || "لا يوجد ما يستدعي إشعارًا."))}</article>`;
  return `<article class="doc"><span class="draft">مسودة — تحتاج اعتماد ETMA</span><div class="dh">${LOGO.replace(/#F3EFE6/g, "#0B2233")}<div><h1>مسودة إشعار تحذيري</h1><div class="cap">${esc(n.status_ar)}</div></div></div>
  <table class="kv"><tbody><tr><td>إلى</td><td>${esc(n.facility.name)} (<span class="mono">${esc(n.facility.code || "")}</span>)</td></tr><tr><td>الجهاز</td><td class="mono">${esc(n.sensor || "")}</td></tr><tr><td>الدرجة</td><td>${tag(n.severity, {[n.severity]: n.severity_ar})}</td></tr><tr><td>المخالفة</td><td>${esc(n.violation_ar)}</td></tr></tbody></table>
  <h2>الأدلة</h2><ul>${(n.evidence || []).map(e => `<li>${esc(e)}</li>`).join("")}</ul><h2>الإجراءات المطلوبة</h2><ol>${(n.required_actions || []).map(a => `<li>${esc(a.text_ar)}</li>`).join("")}</ol>
  <h2>المهل</h2><ul>${(n.deadlines_ar || []).map(e => `<li>${esc(e)}</li>`).join("")}</ul><p class="mut">${esc(n.inspection_note_ar || "")}</p></article>`;
}
async function pageReports() {
  const ops = isOps();
  await demoClock();
  const fs = ops ? (await get("facilities")).filter(f => f.status === "active") : [await get(`facilities/${ME.facility.id}`)];
  const cases = await get("cases").catch(() => []);
  if (!REP.fac || !fs.find(f => f.id === +REP.fac)) REP.fac = fs[0] && fs[0].id;
  if (!REP.month) REP.month = (CLOCK || new Date().toISOString()).slice(0, 7);
  if (REP.type === "notice" && !can.notice()) REP.type = "monthly";
  if (!REP.cs && cases.length) REP.cs = cases[0].id;
  const types = [["monthly", "التقرير الشهري", "الدورات وتوزيع الحالات والإزالة والبلاغات وتبديلات الكربون"], ["report", "التقرير التحليلي", "7 أو 30 يومًا: ساعات كل حالة، الإزالة، أعلى قيمة للمدخنة، الرسم الساعي"],
    ["incident", "تقرير حادثة", "لبلاغ محدد: الوصف والقراءات والإجراءات"], ...(can.notice() ? [["notice", "مسودة إشعار تحذيري", "الأدلة والإجراءات المطلوبة والمهل · مسودة — تحتاج اعتماد ETMA"]] : [])];
  let audit = null; if (can.audit()) audit = await get("audit").catch(() => null);
  const arch = audit ? audit.filter(a => a.action === "chat_pdf").map(a => { const kind = a.detail.split(" ")[0], args = {}; (a.detail.match(/'(\w+)':\s*'?([^,'}]+)'?/g) || []).forEach(p => { const m = p.match(/'(\w+)':\s*'?([^,'}]+)'?/); args[m[1]] = /^\d+$/.test(m[2].trim()) ? +m[2] : m[2].trim(); }); return {a, kind, args}; }) : null;
  const facCode = id => { const f = fs.find(x => x.id === id); return f ? f.code : id != null ? "#" + id : "—"; };
  const archive = panel("الأرشيف", arch ? (arch.length ? `<div class="tbl-wrap"><table><thead><tr><th>الوقت</th><th>النوع</th><th>المنشأة</th><th>بواسطة</th><th></th></tr></thead><tbody>${arch.map((x, i) => `<tr><td>${dv(x.a.ts)}</td><td>${RKIND[x.kind] || esc(x.kind)}${x.args.days ? ` · ${x.args.days} أيام` : ""}${x.args.month ? ` · ${vu(esc(x.args.month))}` : ""}${x.args.case ? ` · بلاغ #${x.args.case}` : ""}</td><td class="mono">${esc(facCode(x.args.facility))}</td><td class="mono" style="font-size:11.5px">${esc(x.a.email || "")}</td><td><button class="btn sm sec" data-arch="${i}" title="مُعاد توليده من البيانات الحالية">PDF</button></td></tr>`).join("")}</tbody></table></div>`
      : empty("لا توجد تقارير مولّدة بعد.")) : empty("الأرشيف غير محفوظ بعد: الملفات تُولَّد عند الطلب ولا تُخزَّن. يظهر سجل التوليد للمدير والمدقق من سجل التدقيق."),
    {pad: !(arch && arch.length), meta: "التقارير التي وُلّدت سابقًا", foot: arch ? "مأخوذ من سجل التدقيق (<code>chat_pdf</code>). الملفات لا تُحفظ حاليًا: إعادة التنزيل تولّد الملف من البيانات الحالية (مُعاد توليده من البيانات الحالية)." : ""});
  const left = `<div class="stack noprint">${panel("تقرير جديد", `<form id="rf"><fieldset style="border:0;padding:0;margin:0"><legend class="lbl" style="margin-bottom:8px">نوع التقرير</legend><div class="radio-list">${types.map(([k, l, d]) => `<label><input type="radio" name="type" value="${k}" ${REP.type === k ? "checked" : ""}><span><b>${l}</b><small>${d}</small></span></label>`).join("")}</div></fieldset>
    <label id="rf-fac-w">المنشأة<select name="facility">${fs.map(f => `<option value="${f.id}" ${+REP.fac === f.id ? "selected" : ""}>${esc(f.name.split(" — ")[0])} — ${esc(f.code || "")}</option>`).join("")}</select></label>
    <label id="rf-month-w">الشهر<input name="month" type="month" value="${esc(REP.month)}"><span class="cap">الافتراضي = شهر ساعة العرض</span></label>
    <div id="rf-days-w" style="margin-bottom:12px"><div class="lbl" style="margin-bottom:4px">الفترة</div>${segm("rf-days", [[7, "7 أيام"], [30, "30 يومًا"]], REP.days, "الفترة")}</div>
    <label id="rf-case-w">البلاغ<select name="case">${cases.map(c => `<option value="${c.id}" ${+REP.cs === c.id ? "selected" : ""}>${esc(c.code)} — ${esc((c.fname || "").split(" — ")[0])} · ${CST[c.status]}</option>`).join("") || `<option value="">لا توجد بلاغات</option>`}</select></label>
    <div class="row"><button class="btn">معاينة</button><button type="button" class="btn sec" id="rf-pdf">تنزيل PDF</button></div>
    <button type="button" class="btn link mt8" id="rf-ask">اسأل المساعد عن هذا التقرير</button></form>`)}${archive}</div>`;
  await shell("reports", "التقارير والتحليلات", `<div class="g84" style="grid-template-columns:minmax(0,4fr) minmax(0,8fr)">${left}<div id="rep" class="stack"></div></div>`);
  const fm = $("#rf"), sync = () => { const t = fm.type.value; REP.type = t; $("#rf-fac-w").hidden = t === "incident"; $("#rf-month-w").hidden = t !== "monthly"; $("#rf-days-w").hidden = t !== "report"; $("#rf-case-w").hidden = t !== "incident"; };
  const args = () => { const f = form(fm); REP.fac = +f.facility || REP.fac; REP.month = f.month || REP.month; REP.cs = +f.case || null;
    return REP.type === "monthly" ? {facility: REP.fac, month: REP.month} : REP.type === "report" ? {facility: REP.fac, days: REP.days} : REP.type === "incident" ? {case: REP.cs} : {facility: REP.fac}; };
  const preview = async () => {
    const a = args(), el = $("#rep"); el.innerHTML = `<div class="loading">جاري تجهيز المعاينة…</div>`;
    try {
      let doc = "", title = "";
      if (REP.type === "monthly") { const d = await api(`reports/monthly?facility=${a.facility}&month=${a.month}`); doc = monthlyDoc(d); title = `معاينة التقرير الشهري · ${esc(d.facility.code || "")} · ${esc(d.month)}`; }
      else if (REP.type === "report") { const d = await api(`ai/report?facility=${a.facility}&days=${a.days}`); doc = analyticDoc(d); title = `معاينة التقرير التحليلي · ${a.days} ${a.days > 10 ? "يومًا" : "أيام"}`; }
      else if (REP.type === "incident") { if (!a.case) { el.innerHTML = empty("اختر بلاغًا."); return; } const c = await api(`reports/incident/${a.case}`); doc = incidentDoc(c); title = `معاينة تقرير الحادثة · ${esc(c.code)}`; }
      else { const n = await api(`ai/notice_draft?facility=${a.facility}`); doc = noticeDoc(n); title = "معاينة مسودة الإشعار التحذيري"; }
      el.innerHTML = `<div class="row noprint"><b>${title}</b><span class="right row"><button class="btn sm sec" id="rp-print">طباعة</button><button class="btn sm" id="rp-pdf">تنزيل PDF</button></span></div>${doc}`;
      $("#rp-print").onclick = () => window.print(); $("#rp-pdf").onclick = () => downloadPdf($("#rp-pdf"), REP.type, args());
      drawCharts();
    } catch (x) { el.innerHTML = `<div class="errbox">${esc(x.message)}</div>`; }
  };
  $$("input[name=type]", fm).forEach(r => r.onchange = () => { sync(); preview(); });
  onSeg("rf-days", v => { REP.days = +v; $$("#rf-days button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === v)); preview(); });
  fm.onsubmit = e => { e.preventDefault(); preview(); };
  $("#rf-pdf").onclick = () => downloadPdf($("#rf-pdf"), REP.type, args());
  $("#rf-ask").onclick = () => { const fab = document.getElementById("mc-fab"); if (fab) fab.click(); };
  $$("[data-arch]").forEach(b => b.onclick = () => { const x = arch[+b.dataset.arch]; downloadPdf(b, x.kind, x.args); });
  sync(); preview();
}

/* ------------------------- governance (4.7) ------------------------- */
const ACT = {login: "تسجيل دخول", register_facility: "طلب انضمام منشأة", edit_facility: "تعديل بيانات منشأة", approve_facility: "قبول منشأة", reject_facility: "رفض منشأة", add_sensor: "تسجيل جهاز مِسبار", rotate_key: "تجديد مفتاح جهاز",
  add_user: "إضافة مستخدم", maintenance_start: "بدء تبديل الكربون", maintenance_end: "إنهاء تبديل الكربون", close_case: "إغلاق بلاغ", chat_pdf: "توليد ملف PDF"};
const CHN = {sms: "رسالة نصية", email: "بريد", voice: "اتصال آلي", beacon: "إشارة ضوئية"};
const GA = {u: {q: "", role: "", fac: ""}, a: {user: "", act: "", date: ""}, c: {ch: "", fac: "", q: ""}};
async function pageGov(tab) {
  const tabs = GOV_TABS(); if (!tabs.length) return pageHome();
  if (!tabs.find(t => t[0] === tab)) tab = tabs[0][0];
  const NOTE = {users: "المدير", audit: "المدير والمدقق", comms: "المدير وETMA"};
  const tabsH = tabs.map(([k, l]) => `<a class="tab ${k === tab ? "on" : ""}" ${k === tab ? 'aria-current="page"' : ""} href="#governance/${k}">${l} <span class="cap">· ${NOTE[k]}</span></a>`).join("");
  const body = tab === "users" ? await govUsers() : tab === "audit" ? await govAudit() : await govComms();
  await shell("governance", "إدارة النظام والحوكمة", body.html, {tabs: tabsH, sim: false});
  body.wire && body.wire();
}
async function govUsers() {
  const [us, fs] = await Promise.all([get("users"), get("facilities").catch(() => [])]);
  const fname = id => { const f = fs.find(x => x.id === id); return f ? `${esc(f.name.split(" — ")[0])} <span class="mono">${esc(f.code || "")}</span>` : id ? "#" + id : "—"; };
  const M = [["عرض كل المنشآت والبلاغات", "y", "y", "y", "o", "o"], ["قبول/رفض طلبات الانضمام", "y", "y", "x", "x", "x"], ["تعديل بيانات المنشأة وجهات الاتصال والوحدات والمستخدمين", "y", "x", "x", "o", "x"],
    ["تسجيل جهاز مِسبار وتجديد مفتاحه", "y", "y", "x", "x", "x"], ["بدء/إنهاء تبديل الكربون", "y", "x", "x", "o", "o"], ["تأكيد البلاغ وتسجيل الإجراء", "y", "x", "x", "o", "o"], ["إغلاق البلاغ", "y", "y", "x", "x", "x"],
    ["إضافة ملاحظة على البلاغ", "y", "y", "y", "o", "o"], ["مسودة الإشعار التحذيري", "y", "y", "x", "x", "x"], ["سجل التواصل", "y", "y", "x", "x", "x"], ["سجل التدقيق", "y", "x", "y", "x", "x"],
    ["قائمة المستخدمين", "y", "x", "x", "o", "x"], ["ساعة العرض (تشغيل وتقديم)", "y", "y", "x", "x", "x"], ["محاكاة عطل التحويل", "y", "x", "x", "x", "x"]];
  const cell = v => v === "y" ? `<td class="y" aria-label="مسموح">✓</td>` : v === "o" ? `<td class="o">منشأته</td>` : `<td class="x" aria-label="غير مسموح">—</td>`;
  const html = `<div class="stack">${panel("المستخدمون", `<div class="filters"><input type="search" id="gu-q" placeholder="بحث بالاسم أو البريد" aria-label="بحث" value="${esc(GA.u.q)}"><select id="gu-role" aria-label="الدور"><option value="">كل الأدوار</option>${Object.entries(ROLE).map(([k, v]) => `<option value="${k}" ${GA.u.role === k ? "selected" : ""}>${v}</option>`).join("")}</select>
    <select id="gu-fac" aria-label="المنشأة"><option value="">كل المنشآت</option>${fs.map(f => `<option value="${f.id}" ${String(GA.u.fac) === String(f.id) ? "selected" : ""}>${esc(f.name.split(" — ")[0])}</option>`).join("")}</select></div><div id="gu-list" class="mt12"></div>`,
    {foot: "المصدر: <code>/api/users</code> · إضافة مستخدمي المنشأة من «ملف المنشأة» (مدير المنشأة والمدير) · تعديل الدور أو إيقاف الحساب غير متاح في الخادم الحالي"})}
    ${panel("ماذا يستطيع كل دور", `<div class="tbl-wrap"><table class="matrix"><thead><tr><th>الصلاحية</th><th>مدير النظام</th><th>منسق ETMA</th><th>مدقق</th><th>مدير المنشأة</th><th>مهندس البيئة</th></tr></thead><tbody>${M.map(r => `<tr><td>${r[0]}</td>${r.slice(1).map(cell).join("")}</tr>`).join("")}</tbody></table></div>`,
      {pad: false, meta: "للقراءة · لا يُعدَّل من هنا", act: prov("rule", "من قواعد الخادم الحالية"), foot: "«منشأته» = على منشأة المستخدم فقط · منشأة قيد المراجعة ترى حالة طلبها فقط"})}</div>`;
  const wire = () => { const draw = () => { const q = GA.u.q.toLowerCase(), L = us.filter(u => (!GA.u.role || u.role === GA.u.role) && (!GA.u.fac || String(u.facility_id) === String(GA.u.fac)) && (!q || (u.name + " " + u.email).toLowerCase().includes(q)));
      $("#gu-list").innerHTML = L.length ? `<div class="tbl-wrap"><table class="cards"><thead><tr><th>الاسم</th><th>البريد</th><th>الدور</th><th>المنشأة</th><th>الجوال</th><th>الحالة</th><th>أُنشئ</th></tr></thead><tbody>${L.map(u => `<tr><td data-l="الاسم"><b>${esc(u.name)}</b></td><td data-l="البريد" class="mono">${esc(u.email)}</td><td data-l="الدور"><span class="role-tag">${ROLE[u.role] || esc(u.role)}</span></td><td data-l="المنشأة">${fname(u.facility_id)}</td><td data-l="الجوال" class="mono">${esc(u.phone || "—")}</td><td data-l="الحالة">${u.active ? tag("active", {active: "نشط"}) : tag("none", {none: "موقوف"})}</td><td data-l="أُنشئ">${vu(dt(u.created_at).slice(0, 10))}</td></tr>`).join("")}</tbody></table></div>` : empty("لا يوجد مستخدمون يطابقون التصفية."); };
    let t; $("#gu-q").oninput = e => { clearTimeout(t); t = setTimeout(() => { GA.u.q = e.target.value; draw(); }, 150); }; $("#gu-role").onchange = e => { GA.u.role = e.target.value; draw(); }; $("#gu-fac").onchange = e => { GA.u.fac = e.target.value; draw(); }; draw(); };
  return {html, wire};
}
async function govAudit() {
  const [a, us, fs] = await Promise.all([get("audit"), can.users() ? get("users").catch(() => []) : Promise.resolve([]), get("facilities").catch(() => [])]);
  const uname = id => (us.find(u => u.id === id) || {}).name;
  const obj = x => { const d = x.detail || ""; const m = d.match(/\b(F-\d{4}|MSB-\d+|C-\d+)\b/); if (m) return m[1]; if (/^\d+$/.test(d)) { const f = fs.find(y => y.id === +d); return f && f.code ? f.code : "#" + d; }
    if (x.action === "chat_pdf") { const fm = d.match(/'facility':\s*(\d+)/), cm = d.match(/'case':\s*(\d+)/); if (fm) { const f = fs.find(y => y.id === +fm[1]); return f ? f.code : "#" + fm[1]; } if (cm) return "بلاغ #" + cm[1]; }
    if (/@/.test(d)) return d; return "—"; };
  const plain = x => { const d = x.detail || ""; if (x.action === "chat_pdf") { const k = d.split(" ")[0], dm = d.match(/'days':\s*(\d+)/), mm = d.match(/'month':\s*'([^']+)'/); return `توليد PDF من المساعد أو التقارير: ${RKIND[k] || k}${dm ? ` · ${dm[1]} أيام` : ""}${mm ? ` · ${mm[1]}` : ""}`; }
    if (x.action === "add_user") return `إضافة المستخدم ${d}`; if (x.action === "rotate_key") return `مفتاح جديد للجهاز ${d}`; if (x.action === "add_sensor") return `تسجيل الجهاز ${d}`; if (x.action === "close_case") return `إغلاق البلاغ ${d}`;
    if (x.action === "maintenance_start" || x.action === "maintenance_end") return `${ACT[x.action]} · ${d}`; if (x.action === "approve_facility") return `قبول المنشأة ورقمها ${d}`; if (["register_facility", "reject_facility", "edit_facility"].includes(x.action)) return `${ACT[x.action]} (طلب #${d})`; return d || "—"; };
  const emails = [...new Set(a.map(x => x.email).filter(Boolean))], acts = [...new Set(a.map(x => x.action))];
  const html = `<div class="stack">${panel("سجل التدقيق", `<div class="filters"><select id="ga-user" aria-label="المستخدم"><option value="">كل المستخدمين</option>${emails.map(e => `<option ${GA.a.user === e ? "selected" : ""}>${esc(e)}</option>`).join("")}</select>
    <select id="ga-act" aria-label="العملية"><option value="">كل العمليات</option>${acts.map(k => `<option value="${esc(k)}" ${GA.a.act === k ? "selected" : ""}>${ACT[k] || esc(k)}</option>`).join("")}</select><input type="date" id="ga-date" aria-label="التاريخ" value="${esc(GA.a.date)}"><button class="btn sm sec right" id="ga-csv">تصدير CSV</button></div>
    <div id="ga-sum" class="mt12"></div><div id="ga-list" class="mt12"></div>`, {foot: "الخادم يرجع آخر 200 عملية؛ الصفحات الأطول تحتاج دعم الترقيم في الخادم"})}</div>`;
  const wire = () => { let L = [];
    const draw = () => { L = a.filter(x => (!GA.a.user || x.email === GA.a.user) && (!GA.a.act || x.action === GA.a.act) && (!GA.a.date || String(x.ts).startsWith(GA.a.date)));
      const c = k => L.filter(x => x.action === k).length;
      $("#ga-sum").innerHTML = `<div class="strip"><div class="it"><span class="l">عمليات في الفترة</span><span class="v">${L.length}</span></div><div class="it"><span class="l">تسجيل دخول</span><span class="v">${c("login")}</span></div><div class="it"><span class="l">ملفات PDF</span><span class="v">${c("chat_pdf")}</span></div><div class="it"><span class="l">قبول منشآت</span><span class="v">${c("approve_facility")}</span></div></div>`;
      $("#ga-list").innerHTML = L.length ? `<div class="tbl-wrap"><table class="cards"><thead><tr><th>الوقت</th><th>المستخدم</th><th>العملية</th><th>الكائن</th><th>التفاصيل</th><th>الرمز</th></tr></thead><tbody>${L.map(x => `<tr><td data-l="الوقت">${dv(x.ts)}</td><td data-l="المستخدم">${uname(x.user_id) ? `<b>${esc(uname(x.user_id))}</b><div class="mono cap">${esc(x.email || "")}</div>` : `<span class="mono">${esc(x.email || "—")}</span>`}</td>
        <td data-l="العملية">${ACT[x.action] || esc(x.action)}</td><td data-l="الكائن" class="mono">${esc(obj(x))}</td><td data-l="التفاصيل" style="font-size:12.5px">${esc(plain(x))}</td><td data-l="الرمز"><code>${esc(x.action)}</code></td></tr>`).join("")}</tbody></table></div><div class="tbl-note">يعرض ${L.length} من ${a.length} · الأحدث أولًا</div>` : empty("لا توجد عمليات تطابق التصفية."); };
    $("#ga-user").onchange = e => { GA.a.user = e.target.value; draw(); }; $("#ga-act").onchange = e => { GA.a.act = e.target.value; draw(); }; $("#ga-date").onchange = e => { GA.a.date = e.target.value; draw(); };
    $("#ga-csv").onclick = () => { const q = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
      const csv = "﻿" + [["time", "user", "email", "action", "action_ar", "object", "detail"].join(","), ...L.map(x => [x.ts, uname(x.user_id) || "", x.email || "", x.action, ACT[x.action] || x.action, obj(x), x.detail || ""].map(q).join(","))].join("\r\n");
      const url = URL.createObjectURL(new Blob([csv], {type: "text/csv;charset=utf-8"})), l = document.createElement("a"); l.href = url; l.download = "misbar-audit.csv"; document.body.appendChild(l); l.click(); setTimeout(() => { URL.revokeObjectURL(url); l.remove(); }, 1000); };
    draw(); };
  return {html, wire};
}
async function govComms() {
  const [o, fs] = await Promise.all([get("outbox"), get("facilities").catch(() => [])]);
  const det = await Promise.all(fs.map(f => get(`facilities/${f.id}`).catch(() => null)));
  const contacts = []; det.filter(Boolean).forEach(f => f.contacts.forEach(c => contacts.push({...c, fcode: f.code})));
  const who = r => contacts.find(c => (c.phone && c.phone === r) || (c.email && c.email.toLowerCase() === String(r).toLowerCase()));
  const codeOf = t => (String(t).match(/\b(F-\d{4})\b/) || [])[1] || "";
  const codes = [...new Set(o.map(x => codeOf(x.text)).filter(Boolean))];
  const html = `<div class="stack"><div class="verdict vc-inconclusive"><span class="prov sim">القنوات محاكاة</span><div class="vt"><span class="big">الرسائل تُسجَّل هنا ولا تُرسَل فعليًا.</span><span class="why">في التشغيل الحقيقي تُربط بمزود رسائل وبريد.</span></div></div>
    ${panel("سجل التواصل", `<div class="filters"><div class="chips" id="gc-ch" role="group" aria-label="القناة">${[["", "الكل", o.length], ...Object.entries(CHN).map(([k, v]) => [k, v, o.filter(x => x.channel === k).length])].map(([k, l, n]) => `<button type="button" class="chipbtn" data-v="${k}" aria-pressed="${GA.c.ch === k}">${l} <span class="cnt">${n}</span></button>`).join("")}</div>
    <select id="gc-fac" aria-label="المنشأة"><option value="">كل المنشآت</option>${codes.map(c => `<option ${GA.c.fac === c ? "selected" : ""}>${c}</option>`).join("")}</select><input type="search" id="gc-q" placeholder="بحث في النص أو المستلم" aria-label="بحث" value="${esc(GA.c.q)}"></div><div id="gc-list" class="mt12"></div>`,
      {foot: "المصدر: <code>/api/outbox</code> (آخر 100) · اسم المستلم من جهات اتصال المنشأة · المنشأة من رقمها داخل نص الرسالة · ربط الرسالة بالبلاغ غير متاح في الخادم الحالي"})}</div>`;
  const wire = () => { const draw = () => { const q = GA.c.q.toLowerCase(), L = o.filter(x => (!GA.c.ch || x.channel === GA.c.ch) && (!GA.c.fac || codeOf(x.text) === GA.c.fac) && (!q || (x.text + " " + x.recipient).toLowerCase().includes(q)));
      $("#gc-list").innerHTML = L.length ? `<div class="tbl-wrap"><table class="cards"><thead><tr><th>الوقت</th><th>القناة</th><th>المستلم</th><th>المنشأة</th><th>البلاغ</th><th>الرسالة</th></tr></thead><tbody>${L.map(x => { const c = who(x.recipient);
        return `<tr><td data-l="الوقت">${dv(x.ts)}</td><td data-l="القناة">${CHN[x.channel] || esc(x.channel)}</td><td data-l="المستلم">${c ? `<b>${esc(c.name)}</b><div class="cap">${esc(c.role || "")}${c.on_call ? " · مناوب" : ""} · <span class="mono">${esc(x.recipient)}</span></div>` : `<span class="mono">${esc(x.recipient)}</span>`}</td>
        <td data-l="المنشأة" class="mono">${esc(codeOf(x.text) || "—")}</td><td data-l="البلاغ" class="cap">غير مربوط</td><td data-l="الرسالة" style="min-width:260px"><details><summary style="cursor:pointer;font-size:12.5px">${esc(String(x.text).slice(0, 90))}${String(x.text).length > 90 ? "…" : ""}</summary><p style="font-size:12.5px;margin-top:6px">${esc(x.text)}</p></details></td></tr>`; }).join("")}</tbody></table></div><div class="tbl-note">يعرض ${L.length} من ${o.length} · الخادم يرجع آخر 100 رسالة</div>` : empty("لا توجد رسائل تطابق التصفية."); };
    $$("#gc-ch button").forEach(b => b.onclick = () => { GA.c.ch = b.dataset.v; $$("#gc-ch button").forEach(x => x.setAttribute("aria-pressed", x === b)); draw(); });
    $("#gc-fac").onchange = e => { GA.c.fac = e.target.value; draw(); }; let t; $("#gc-q").oninput = e => { clearTimeout(t); t = setTimeout(() => { GA.c.q = e.target.value; draw(); }, 150); }; draw(); };
  return {html, wire};
}

/* ------------------------- router ------------------------- */
/* re-render every 6 s while the demo clock runs; skipped while a side panel is open (#modal not hidden) */
function autoRefresh() {
  clearInterval(TIMER);
  TIMER = setInterval(async () => { const d = await api("demo/status").catch(() => ({})); if (d.running && $("#modal").hidden && document.visibilityState === "visible" && !$("#mtour:not([hidden])")) { const y = scrollY; await route(true); scrollTo(0, y); } }, 6000);
}
const GOV_TABS = () => [["users", "المستخدمون والصلاحيات", can.users()], ["audit", "سجل التدقيق", can.audit()], ["comms", "سجل التواصل", can.outbox()]].filter(t => t[2]);
let ROUTING = false;
async function route(refresh) {
  clearInterval(TIMER); clearInterval(ANIM); if (!refresh) closeModal(); CACHE = new Map();
  if (!META) META = await api("meta");
  const h = decodeURIComponent((location.hash || "#home").slice(1));
  if (h === "register") return pageRegister();
  if (!ME) await loadMe();
  if (!ME) return pageLogin();
  try {
    if (h === "login" || h === "home" || !facActive()) return await pageHome();
    if (h === "notifications") { await pageHome(); return showNotifications(); }        // old page → bell panel over the overview
    if (h === "facilities") return await pageFacilities();
    if (h === "facility" || h.startsWith("facility/")) return await pageFacility(null, h.split("/")[1]);
    if (h.startsWith("fac-")) return await pageFacility(parseInt(h.slice(4)), h.split("/")[1]);
    if (h === "cases") return await pageCases();
    if (h.startsWith("case-")) return await pageCase(+h.slice(5));
    if (h.startsWith("incident-")) return await pageIncident(+h.slice(9));
    if (h === "station" || h.startsWith("station/")) return await pageStation(h.split("/")[1] || "monitor");
    if (h === "reports") return await pageReports();
    const gov = {users: "users", audit: "audit", outbox: "comms"}[h] || (h.startsWith("governance") ? (h.split("/")[1] || "") : null);
    if (gov != null) return await pageGov(gov);
    return await pageHome();
  } catch (e) { console.error(e); toast(e.message); }
}
addEventListener("hashchange", () => route());
route();
})();
