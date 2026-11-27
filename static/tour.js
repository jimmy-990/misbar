/* مِسبار — الجولة التعريفية (Guided tour)
 *
 * Self-contained, like chat.js: it lives outside #app, reads the user from /api/me and walks through the pages
 * the user's role can open. Each step highlights one part of the screen and says what it is for.
 *
 *  - Starts by itself the first time an account logs in on this browser (localStorage), and again from the
 *    «جولة» button in the top bar.
 *  - Buttons: التالي / السابق / تخطي الجولة. Keys: ← next, → previous, Esc skip.
 *  - A step whose target is missing on this screen (no pending requests, no open cases…) is skipped quietly.
 */
(() => {
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const OPS = ["admin", "etma", "auditor"];
const ROLE = {admin: "مدير النظام", etma: "منسق ETMA", manager: "مدير منشأة", engineer: "مهندس بيئة", auditor: "مدقق"};
const KEY = id => "misbar_tour_v1_" + id;

/* ------------------------------------------------------------ steps per role
 * page   : hash to open first (omit = stay where we are)
 * target : CSS selector; "has" = only an element whose first heading contains it; "text" = whose text contains it
 * all    : highlight every match together (default: the first one)
 * chat   : true = open the assistant panel for this step
 * optional: skip quietly when the target is not on the screen
 */
const ROLE_LINE = {
  admin: "ترى كل الأقسام، ومنها <b>إدارة النظام والحوكمة</b> (المستخدمون وسجل التدقيق وسجل التواصل)، وتستطيع تشغيل المحاكاة من تبويب «محاكاة التشغيل».",
  etma: "تراجع طلبات المنشآت، وتتابع البلاغات وتغلقها، وتجهّز مسودات الإشعارات، وتطّلع على سجل التواصل.",
  auditor: "صلاحيتك <b>قراءة فقط</b>: ترى المنشآت والبلاغات والتقارير وسجل التدقيق دون تعديل.",
  manager: "ترى منشأتك فقط: تتابع الجهاز، وتستجيب للبلاغات، وتضيف المستخدمين وجهات الاتصال من «منشأتي».",
  engineer: "تتابع جهاز منشأتك، وتستجيب للبلاغات، وتسجّل تبديل الكربون.",
};

function common(role, name) {
  return [
    {title: `أهلًا ${esc(name)} 👋`, body: `جولة سريعة (أقل من دقيقتين) تعرّفك بمواضع الأقسام في <b>مِسبار</b> حسب صلاحياتك.<br>بصفتك <b>${ROLE[role]}</b>: ${ROLE_LINE[role]}`},
    {page: "home", target: ".rail .acct", title: "حسابك", body: "اسمك ودورك" + (OPS.includes(role) ? "." : " ومنشأتك.") + " اضغط عليه لتغيير كلمة المرور أو تسجيل الخروج. كل ما تراه في المنصة محدود بصلاحيات هذا الدور."},
    {target: ".side a", all: true, title: "القائمة", body: "من هنا تتنقل بين الأقسام. تظهر لك الأقسام التي يسمح بها دورك فقط، وسنمر عليها الآن واحدًا واحدًا."},
    {target: ".top .simchip", optional: true, title: "قراءات الأجهزة: محاكاة", body: "تذكير بأن قراءات أجهزة مِسبار في هذا النموذج الأولي محاكاة، بينما بيانات محطة الرصد حقيقية من EPA. ساعة العرض بجانبه تبيّن وقت آخر قراءة."},
  ];
}

function tail(role) {
  const out = [
    {target: "#bell", title: "التنبيهات", body: "أي إنذار أو بلاغ أو تغيير في حالة المنشأة يصلك هنا في لوحة جانبية، والرقم الأحمر = تنبيهات لم تقرأها."},
    {target: "#rail-chat", optional: true, title: "مساعد مِسبار (الذكاء الاصطناعي)", body: "مساعد يفهم العربية ويجيب من بيانات مِسبار نفسها بصلاحياتك: يشرح سبب الحالة، ويجهّز تقارير <b>PDF</b>، ويوضح إن كان الرقم من قراءات محاكاة أو من بيانات EPA الحقيقية."},
    {chat: true, target: "#mc-panel", optional: true, cardTop: true, title: "كيف تستخدم المساعد", body: "اكتب سؤالك بالعربية أو الإنجليزية، أو اضغط أحد <b>الاختصارات</b> بالأسفل (تتغير حسب الصفحة)." +
      (OPS.includes(role) ? " إذا كان الطلب يخص منشأة ولم تحددها، يعرض أزرارًا تختار منها، أو «كل المنشآت في ملف واحد»." : "") +
      (["etma", "admin"].includes(role) ? " يستطيع كتابة <b>مسودة إشعار تحذيري</b> (مسودة تحتاج اعتمادك، لا تُرسل)." : "") +
      " المساعد يقرأ فقط ولا يغيّر أي بيانات."},
    {target: "#tour-btn", title: "إعادة الجولة", body: "زر «؟» يعيد هذه الجولة في أي وقت."},
    {title: "جاهز ✅", body: role === "auditor" ? "هذا كل شيء. ابدأ من «نظرة عامة» وافتح أي منشأة أو بلاغ للتفاصيل."
      : OPS.includes(role) ? "اقتراح للتجربة: من «محطة الرصد» ← «محاكاة التشغيل» اضغط <b>تقديم يوم</b>، وشاهد الإنذار يتحول إلى بلاغ ويصل التنبيه، ثم اسأل المساعد «لماذا الحالة حمراء؟»."
      : "اقتراح للتجربة: افتح المساعد واضغط «ليش الحالة كذا؟»، أو نزّل تقريرًا تحليليًا أسبوعيًا PDF من «التقارير والتحليلات»."},
  ];
  return out;
}

function stepsFor(me) {
  const role = me.user.role, f = me.facility, name = me.user.name || "";
  if (OPS.includes(role)) {
    return [...common(role, name),
      {page: "home", target: ".main .strip", title: "نظرة عامة", body: "شريط الوضع لكل المنشآت: المفعّلة، البلاغات المفتوحة وأكثرها إلحاحًا، الإنذارات المبكرة، طلبات الانضمام، ومتوسط زمن الإغلاق. اختر منشأة من أعلى الصفحة لعرضها وحدها، وغيّر الفترة من 24 ساعة إلى 30 يومًا."},
      {page: "home", target: ".main .panel", has: "حالة المنشآت", title: "حالة المنشآت", body: "صف لكل منشأة: حالتها الآن مع السبب، ومقياس اختراق الكربون بعلامتي 5% و10%، وإزالة البنزين، وشريط حالة كل ساعة مع اتجاه البنزين بعد الجهاز. وتحته «أداء التشغيل» بلوحتين منفصلتين للبنزين قبل الجهاز وبعده."},
      {page: "home", target: ".main .panel", has: "أولويات التفتيش", optional: true, title: "أولويات التفتيش (AI)", body: "الذكاء الاصطناعي يرتّب المنشآت بدرجة خطر من 100، مقسّمة إلى أجزائها الخمسة مع السبب. «موجز المفتش» و«السبب والتوصيات» يفتحان في لوحة جانبية."},
      {page: "home", target: ".main .panel", has: "البلاغات المفتوحة", title: "البلاغات", body: "البلاغ يُفتح تلقائيًا عند الحالة الحمراء. مساره: <b>فتح ← تأكيد الاستلام (ساعة) ← تسجيل الإجراء (24 ساعة) ← تحقق 24 ساعة ← إغلاق</b>. «إدارة البلاغات» تفتح القائمة الكاملة." +
        (role === "auditor" ? " أنت تطّلع عليها فقط." : " إغلاق البلاغ من صلاحية ETMA.")},
      ...(role !== "auditor" ? [{page: "home", target: ".main .panel", has: "طلبات الانضمام", optional: true, title: "طلبات الانضمام",
        body: "المنشآت الجديدة تسجّل من صفحة الدخول وتصل هنا. تقبلها (تأخذ رقمًا وتبدأ إجراءات التركيب) أو ترفضها مع السبب."}] : []),
      {page: "facilities", target: ".main .panel", title: "المنشآت", body: "دليل كل المنشآت مع البحث والتصفية وتبويبات الحالة. حدّد أكثر من منشأة واضغط «قارن المحدد»، أو افتح أي منشأة لملفها: الرصد، الملف، الصيانة والكربون، البلاغات، التقارير."},
      {page: "station", target: ".tnav", title: "محطة الرصد (بيانات حقيقية)", body: "بيانات EPA حقيقية لمحطة هواء. حرّك شريط الوقت أو استخدم «− يوم / + ساعة» للانتقال إلى أي ساعة في 2025 وشاهد توقع الذكاء الاصطناعي."},
      {page: "station", target: ".main .panel", has: "توقع الذكاء الاصطناعي", title: "توقع الذكاء الاصطناعي", body: "احتمال ارتفاع البنزين خلال 3 و6 و12 ساعة، والخط الأسود هو حد الإنذار. وفي الرسم: التوقع متقطع بالنيلي مع مداه، والدائرة المفرغة هي ما حدث فعلًا للتحقق."},
      {page: "station", target: ".tabsbar", title: "تبويبات المحطة", body: "«الحالات غير الطبيعية» و«أداء النموذج والتحقق» يشرحان ما رصده النموذج وكيف اختُبر." + (["etma", "admin"].includes(role) ? " و«محاكاة التشغيل» فيها تشغيل ساعة العرض وتقديمها." : "")},
      {page: "reports", target: ".main #rf", title: "التقارير والتحليلات", body: "اختر نوع التقرير والمنشأة والفترة، ثم «معاينة» للطباعة أو «تنزيل PDF». تقرير الحادثة متاح أيضًا من داخل كل بلاغ."},
      {page: "governance", target: ".tabsbar", optional: true, title: "إدارة النظام والحوكمة",
        body: role === "admin" ? "ثلاثة تبويبات: المستخدمون والصلاحيات، سجل التدقيق (كل عملية مع اسم منفذها)، وسجل التواصل (كل رسالة خرجت من المنصة، والقنوات محاكاة)."
          : role === "etma" ? "سجل التواصل: كل رسالة نصية أو بريد أو اتصال طوارئ خرج من المنصة. القنوات في النسخة التجريبية محاكاة وتُسجَّل هنا."
          : "سجل التدقيق: كل عملية في المنصة (دخول، قبول منشأة، إغلاق بلاغ، توليد تقرير…) مع اسم منفذها، وتستطيع تصديره CSV."},
      ...tail(role)];
  }
  if (!f || f.status !== "active") {
    return [...common(role, name).slice(0, 2),
      {page: "home", target: ".main .panel", title: "حالة طلبك", body: "منشأتك قيد المراجعة عند ETMA. هنا ترى حالة الطلب والخطوات القادمة: المراجعة، مسح الموقع، التركيب والمعايرة، ثم أسبوع الأساس."},
      {target: ".side a", all: true, title: "بعد القبول", body: "عند قبول الطلب يصبح لمنشأتك رقم، وتظهر لك نظرة المنشأة والتقارير ومحطة الرصد ومساعد مِسبار."},
      {target: "#tour-btn", title: "إعادة الجولة", body: "بعد قبول المنشأة اضغط «؟» لترى الأقسام الجديدة."},
      {title: "جاهز ✅", body: "هذا كل شيء حاليًا. سيصلك تنبيه فور تغيّر حالة الطلب."}];
  }
  const maint = "زر <b>بدء تبديل الكربون</b> يوقف التنبيهات وقت الصيانة، و«إنهاء» يبدأ مراقبة 24 ساعة للتأكد من عودة كل شيء إلى طبيعته.";
  return [...common(role, name),
    {page: "home", target: ".main .empty", text: "ما فيه أجهزة مِسبار مركبة", optional: true, title: "جهاز مِسبار لم يُركّب بعد",
      body: "منشأتك مقبولة، لكن جهاز مِسبار لم يُركّب فيها بعد. بعد التركيب تظهر هنا حالة الجهاز، ورسم البنزين قبل الجهاز وبعده، وتحليل الذكاء الاصطناعي."},
    {page: "home", target: ".main .actbar", optional: true, title: "بلاغ مفتوح", body: "عند وجود بلاغ مفتوح يظهر هنا الإجراء المطلوب منكم الآن، مثل <b>تأكيد الاستلام خلال ساعة</b>، مع رابط البلاغ."},
    {page: "home", target: ".main .verdict", optional: true, title: "حالة الجهاز الآن", body: "الحكم بالألوان: <b>أخضر</b> سليم، <b>أصفر</b> إنذار مبكر، <b>أحمر</b> بلاغ، <b>بنفسجي</b> طوارئ، مع السبب ومنذ متى. " + maint},
    {page: "home", target: ".main .fig", optional: true, title: "البنزين قبل الجهاز وبعده", body: "لوحتان بمقياسين منفصلين: العليا قبل جهاز المعالجة (P0) والسفلى بعده (P1)، وتحتهما شريط حكم كل ساعة. ارتفاع الخط السفلي يعني أن الجهاز بدأ يمرّر البنزين."},
    {page: "home", target: ".main .panel", has: "كيف صدر الحكم", optional: true, title: "كيف صدر الحكم", body: "الخطوات التي يمشي عليها المحرك كل ساعة: جودة القراءة، هل أضاف الجهاز بنزينًا، نسبة الإزالة، حد التصريح، والتكرار، مع القيمة والحد والنتيجة، وما يقوله اختبار المجموع."},
    {page: "home", target: ".main .panel", has: "حالة الكربون", optional: true, title: "الذكاء الاصطناعي على جهازك", body: "نسبة اختراق الكربون، وتقدير Yoon–Nelson للساعات الباقية قبل التبديل، والسبب المحتمل والحالات غير الطبيعية. <b>كل الأسباب والتوصيات</b> و<b>ماذا لو؟</b> تفتحان في لوحة جانبية."},
    {page: "facility", target: ".main .panel", has: "بيانات المنشأة", title: "منشأتي", body: role === "manager"
      ? "ملف المنشأة: البيانات مع زر «تعديل»، والمستخدمون، وأجهزة المعالجة، وأجهزة مِسبار، وجهات الاتصال. تستطيع إضافة <b>مستخدمين</b> و<b>جهات اتصال</b> للتنبيهات، والمناوب يصله اتصال الطوارئ."
      : "ملف المنشأة: البيانات، وأجهزة المعالجة، وجهات الاتصال التي تصلها التنبيهات. الإضافة والتعديل من صلاحية مدير المنشأة."},
    {page: "station", target: ".main .panel", has: "توقع الذكاء الاصطناعي", title: "محطة الرصد (بيانات حقيقية)", body: "بيانات EPA حقيقية لمحطة هواء، وتوقع الذكاء الاصطناعي لارتفاع البنزين خلال 3 و6 و12 ساعة. شريط الوقت في الأعلى ينقلك إلى أي ساعة في 2025."},
    {page: "reports", target: ".main #rf", title: "التقارير والتحليلات", body: "التقرير الشهري والتحليلي وتقرير الحادثة لمنشأتك: معاينة وطباعة أو تنزيل PDF."},
    ...tail(role)];
}

/* ------------------------------------------------------------ overlay */
const ui = document.createElement("div");
ui.id = "mtour"; ui.className = "noprint"; ui.hidden = true;
ui.innerHTML = `<div class="mt-block"></div><div class="mt-hole"></div>
<div class="mt-card" role="dialog" aria-modal="true" aria-labelledby="mt-title" aria-describedby="mt-body">
  <div class="mt-top"><span class="mt-count" id="mt-count"></span><button type="button" class="mt-skip" id="mt-skip">تخطي الجولة</button></div>
  <h3 id="mt-title"></h3><div id="mt-body" class="mt-body"></div>
  <div class="mt-dots" id="mt-dots" aria-hidden="true"></div>
  <div class="mt-nav"><button type="button" class="mt-btn sec" id="mt-prev">السابق</button><button type="button" class="mt-btn" id="mt-next">التالي</button></div>
</div>`;
document.body.appendChild(ui);
const hole = ui.querySelector(".mt-hole"), card = ui.querySelector(".mt-card");

let ME = null, STEPS = [], I = 0, EL = null, CUR = null, RAF = 0, START_HASH = null, OPENED_CHAT = false, BUSY = false, DIR = 1;

function find(st) {
  if (!st.target) return null;
  let els = [...document.querySelectorAll(st.target)].filter(e => e.getClientRects().length);
  if (st.has) els = els.filter(e => { const h = e.querySelector("h1,h2,h3"); return h && h.textContent.includes(st.has); });
  if (st.text) els = els.filter(e => e.textContent.includes(st.text));
  if (!st.all) els = els.slice(0, 1);
  return els.length ? els : null;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const onPage = p => { const a = $(".side a.on"); return !!a && a.getAttribute("href") === "#" + p && !$("#app .boot"); };
async function waitPage(p, ms = 8000) { const t0 = Date.now(); while (!onPage(p) && Date.now() - t0 < ms) await sleep(100); }
async function waitFor(st, ms = 2500) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { const e = find(st); if (e) return e; await sleep(120); }
  return null;
}
function chatOpen() { const p = $("#mc-panel"); return p && !p.hidden; }
function setChat(open) { const fab = $("#mc-fab"); if (fab && chatOpen() !== open && !$("#mchat").hidden) fab.click(); }

function rectOf(els) {
  const rs = els.map(e => e.getBoundingClientRect());
  const l = Math.min(...rs.map(r => r.left)), t = Math.min(...rs.map(r => r.top));
  return {left: l, top: t, width: Math.max(...rs.map(r => r.right)) - l, height: Math.max(...rs.map(r => r.bottom)) - t};
}

function place() {
  const vw = innerWidth, vh = innerHeight, pad = 8, gap = 14;
  if (EL && EL.some(e => !e.isConnected)) EL = CUR ? find(CUR) : null;   // the app re-rendered (demo refresh)
  const cw = card.offsetWidth, ch = card.offsetHeight;
  if (!EL) {
    hole.style.cssText = `left:${vw / 2}px;top:${vh / 2}px;width:0;height:0`;
    card.style.cssText = `left:${(vw - cw) / 2}px;top:${Math.max(12, (vh - ch) / 2)}px`;
    card.classList.add("center");
    return;
  }
  card.classList.remove("center");
  const r = rectOf(EL);
  const h = {left: Math.max(4, r.left - pad), top: Math.max(4, r.top - pad)};
  h.width = Math.min(vw - 8, r.left + r.width + pad) - h.left; h.height = Math.min(vh - 8, r.top + r.height + pad) - h.top;
  hole.style.cssText = `left:${h.left}px;top:${h.top}px;width:${h.width}px;height:${h.height}px`;
  if (vw < 560) { card.style.cssText = `left:8px;right:8px;width:auto;${CUR && CUR.cardTop || h.top + h.height / 2 > vh / 2 ? "top:12px" : "bottom:12px"}`; return; }
  const clampX = x => Math.max(12, Math.min(vw - cw - 12, x)), clampY = y => Math.max(12, Math.min(vh - ch - 12, y));
  const cx = clampX(h.left + h.width / 2 - cw / 2);
  let pos;
  if (h.top + h.height + gap + ch < vh - 8) pos = [cx, h.top + h.height + gap];                 // below
  else if (h.top - gap - ch > 8) pos = [cx, h.top - gap - ch];                                  // above
  else if (h.left - gap - cw > 8) pos = [h.left - gap - cw, clampY(h.top + h.height / 2 - ch / 2)];  // left of it
  else if (h.left + h.width + gap + cw < vw - 8) pos = [h.left + h.width + gap, clampY(h.top + h.height / 2 - ch / 2)];
  else pos = [cx, vh - ch - 12];                                                                  // over it, at the bottom
  card.style.cssText = `left:${pos[0]}px;top:${pos[1]}px`;
}
function loop() { place(); RAF = requestAnimationFrame(loop); }

async function show(i) {
  if (BUSY) return;
  BUSY = true;
  try {
    while (i >= 0 && i < STEPS.length) {
      const st = STEPS[i];
      if (st.page && (location.hash || "#home") !== "#" + st.page) {          // open the page first
        I = i; CUR = null; EL = null; render(st, true);
        location.hash = st.page;
      }
      if (st.chat) { if (!chatOpen()) { setChat(true); OPENED_CHAT = true; } } else if (OPENED_CHAT && chatOpen()) { setChat(false); OPENED_CHAT = false; }
      let el = null;
      if (st.target) {
        if (st.page) await waitPage(st.page);
        el = await waitFor(st, st.optional ? 600 : 1500);
      }
      if (ui.hidden) return;
      if (st.target && !el && st.optional) {                                // not on this screen: drop it, keep numbering tidy
        STEPS.splice(i, 1);
        if (DIR < 0) i -= 1;
        continue;
      }
      I = i; CUR = st; EL = el;
      if (EL) {
        const r = rectOf(EL);
        if (r.top < 70 || r.top + Math.min(r.height, innerHeight * 0.6) > innerHeight - 20) {
          EL[0].scrollIntoView({block: r.height > innerHeight * 0.7 ? "start" : "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
          await sleep(350);
        }
      }
      render(st, false);
      return;
    }
    if (i >= STEPS.length) finish();
  } finally { BUSY = false; }
}

function render(st, loading) {
  const n = STEPS.length;
  $("#mt-count").textContent = `${I + 1} من ${n}`;
  $("#mt-title").innerHTML = st.title;
  $("#mt-body").innerHTML = loading ? `<span class="mt-load">جاري فتح الصفحة…</span>` : st.body;
  $("#mt-dots").innerHTML = STEPS.map((_, k) => `<i class="${k === I ? "on" : k < I ? "done" : ""}"></i>`).join("");
  $("#mt-prev").disabled = I === 0;
  $("#mt-next").textContent = I === n - 1 ? "إنهاء" : "التالي";
  card.classList.toggle("loading", loading);
  if (!loading) $("#mt-next").focus({preventScroll: true});
}

function start(steps) {
  if (!steps.length) return;
  STEPS = steps; I = 0; DIR = 1; OPENED_CHAT = false;
  START_HASH = location.hash || "#home";
  ui.hidden = false; document.documentElement.classList.add("mt-on");
  cancelAnimationFrame(RAF); loop();
  show(0);
}
function finish() {
  if (ui.hidden) return;
  ui.hidden = true; document.documentElement.classList.remove("mt-on");
  cancelAnimationFrame(RAF); EL = null; CUR = null;
  if (OPENED_CHAT && chatOpen()) setChat(false);
  if (ME) localStorage.setItem(KEY(ME.user.id), new Date().toISOString());
  if ((location.hash || "#home") !== START_HASH) location.hash = START_HASH.slice(1) || "home";
  const b = $("#tour-btn"); if (b) b.focus({preventScroll: true});
}
const next = () => { if (BUSY) return; DIR = 1; I >= STEPS.length - 1 ? finish() : show(I + 1); };
const prev = () => { if (BUSY || I === 0) return; DIR = -1; show(I - 1); };

$("#mt-next").onclick = next;
$("#mt-prev").onclick = prev;
$("#mt-skip").onclick = finish;
ui.querySelector(".mt-block").addEventListener("click", e => e.stopPropagation());
addEventListener("keydown", e => {
  if (ui.hidden) return;
  if (e.key === "Escape") { e.preventDefault(); finish(); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); next(); }        // RTL: left = forward
  else if (e.key === "ArrowRight") { e.preventDefault(); prev(); }
  else if (e.key === "Tab") {                                             // keep focus inside the tour card
    const f = [...card.querySelectorAll("button:not([disabled])")]; const k = f.indexOf(document.activeElement);
    e.preventDefault(); f[(k + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus();
  }
}, true);
addEventListener("resize", place);

/* ------------------------------------------------------------ top-bar button + first-login start */
async function me() { try { const r = await fetch("/api/me", {credentials: "same-origin"}); return r.ok ? await r.json() : null; } catch { return null; } }
async function begin() { ME = await me(); if (ME) start(stepsFor(ME)); }

let hadTop = false;
new MutationObserver(async () => {
  const top = $("#app .top");
  if (!top) { hadTop = false; return; }
  if (!$("#tour-btn")) {
    const b = document.createElement("button");
    b.className = "iconbtn"; b.id = "tour-btn"; b.type = "button"; b.title = "جولة تعريفية بأقسام المنصة";
    b.innerHTML = `<span aria-hidden="true">؟</span> جولة`;
    b.onclick = begin;
    top.insertBefore(b, $("#pw") || null);
  }
  if (hadTop) return;
  hadTop = true;                                  // a fresh login (or first load): auto-start once per account
  ME = await me();
  if (ME && ui.hidden && !localStorage.getItem(KEY(ME.user.id))) setTimeout(() => { if (ui.hidden && $("#app .top")) start(stepsFor(ME)); }, 700);
}).observe($("#app"), {childList: true, subtree: true});
})();
