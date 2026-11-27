# دليل واجهة الذكاء الاصطناعي (للتشات بوت والمحاكاة ثلاثية الأبعاد)

كل الأرقام تجي من هنا. **التشات بوت يعيد صياغتها، وما يخترع أي رقم.**

- الخادم: `http://127.0.0.1:8000`. كل الطلبات `GET` وتحتاج تسجيل دخول (كوكي الجلسة نفسها).
- من بايثون مباشرة (بدون خادم): `from misbar_ai import api; api.SCENARIOS["root_cause"](1)`.
- `facility` اختياري لحساب المنشأة (يأخذ منشأته تلقائيًا)، وإلزامي لـ ETMA/admin في السيناريوهات الخاصة بمنشأة.
- حساب المنشأة يشوف منشأته بس (403 لغيرها).

## قواعد التشات بوت
1. **لا تخترع أرقام.** أي رقم في الرد لازم يكون من رد الـ API.
2. **اذكر المصدر** من حقل `sources`:
   - `device_simulated`: الجهاز التجريبي (قراءات محاكاة، قواعد حقيقية)
   - `epa_real`: محطة EPA الحقيقية
   - `model_epa_2024`: نموذج مدرّب على 2024
3. الإشعار التحذيري **مسودة**. قولوا دائمًا: "تحتاج اعتماد ETMA".
4. السؤال الغامض (أي منشأة؟): اسأل المستخدم أو استخدم `prioritize` لعرض القائمة.
5. التوصيات من قائمة ثابتة (`recommendations[].text_ar`). لا تضيف توصيات من عندك.

## السيناريوهات الـ12

| # | السيناريو | الطلب | أهم الحقول في الرد |
|---|---|---|---|
| 1 | تقارير تحليلية | `/api/ai/report?facility=1&days=7` (بدون facility لـ ETMA = كل المنشآت) | `facilities[].sensors[]`: `hours_by_status`, `removal_benzene_mean/min`, `stack_voc_max_mg_m3`, `chart_hourly[]` (t, b0, b1, status) للرسم |
| 2 | إشعار تحذيري (مسودة) | `/api/ai/notice_draft?facility=1` (ETMA/admin فقط) | `needed`, `severity_ar`, `violation_ar`, `evidence[]`, `required_actions[]`, `deadlines_ar[]`, `inspection_note_ar`, `status_ar` |
| 3 | تحليل السبب | `/api/ai/root_cause?facility=1` | `sensors[].causes[]`: `code` (rollup, saturation, bypass, inlet_surge, sensor_line, data_gap, ratio_shift, healthy), `title_ar`, `confidence`, `evidence[]` |
| 4 | التنبؤ بالمخاطر | `/api/ai/risk` (ETMA: كل المنشآت) و`/api/ai/station` (التوقع على بيانات حقيقية) | risk: `ranking[]` (`risk_score`, `parts`, `hours_left_to_10pct`). station: `forecast.risk.{3h,6h,12h}.probability/alarm`, `forecast.forecast_6h_ppb`, `forecast.reasons[]` |
| 5 | مقارنة المصانع | `/api/ai/compare?ids=1,3` | `rows[]`: إزالة 30 يوم، أعلى VOC، ساعات أحمر وأصفر، عدد البلاغات، متوسط وقت التأكيد |
| 6 | التوصيات | `/api/ai/recommendations?facility=1` | `sensors[].recommendations[]`: `text_ar`, `because` |
| 7 | سجل المصنع | `/api/ai/history?facility=1` | `cases[]` (ساعات للتأكيد والإجراء والإغلاق، تصعيد)، `carbon_changes[]`, `early_warnings_sent` |
| 8 | مساعد المفتش | `/api/ai/inspector_brief?facility=1` | `status_now[]`, `top_risks`, `history`, `open_cases`, `checklist_ar[]` |
| 9 | ماذا لو | `/api/ai/what_if?facility=1&removal_drop_pct=20` (أو `inlet_change_pct=50` أو `delay_h=24`)، و`/api/ai/station_what_if?sector=N-NE&wind_speed=0.5` | `now` مقابل `what_if`: بنزين بعد الجهاز، الإزالة، VOC مقابل الحد، `status_ar`، `totals_test_says_pass`، `assumptions_ar[]` |
| 10 | الحالات غير الطبيعية | `/api/ai/anomalies?facility=1` أو `/api/ai/anomalies?source=station` | `events[]`: `type` (spike, drift, stuck, zero_run, ratio, missing, pattern)، `type_ar`، `severity`، `start/end`، `explain_ar` |
| 11 | أولويات التفتيش | `/api/ai/prioritize` | `order[]`: `rank`, `risk_score`, `parts`, `reason_ar`, `method_ar` |
| 12 | تفسير البيانات | `/api/ai/interpret?facility=1` | `sensors[].explanations[]`: `metric`, `value`, `meaning_ar` |

إضافي: `/api/ai/facility_snapshot?facility=1` (كل حالة الجهاز الحين)، و`/api/ai/model_card` (أرقام الاختبار، للأسئلة مثل "كم دقة الذكاء الاصطناعي؟").

## أمثلة: سؤال ← طلب
- "ليش ارتفع البنزين بعد الجهاز؟" ← `root_cause` ثم `interpret`
- "وش أسوأ مصنع الحين؟ مين نفتش أول؟" ← `prioritize`
- "اكتب إشعار تحذيري لمستودع (أ)" ← `notice_draft` (وقل إنها مسودة)
- "لو نزلت كفاءة الفلتر 20%؟" ← `what_if?removal_drop_pct=20`
- "لو تأخرنا يوم في تبديل الكربون؟" ← `what_if?delay_h=24`
- "هل فيه شي غريب في القراءات؟" ← `anomalies`
- "وش يتوقع الذكاء الاصطناعي للست ساعات الجاية؟" ← `station`
- "قارن بين المنشأتين" ← `compare?ids=..`
- "جهزني للزيارة بكرة" ← `inspector_brief`
- "كم دقة النموذج؟" ← `model_card`

## للمحاكاة ثلاثية الأبعاد (القصة)
كل مشهد يقدر يقرأ حالته من نفس الطلبات:
- **لون الجهاز/الإنذار**: `facility_snapshot` ← `sensors[].status` (green, yellow, red, purple, inconclusive, maintenance)
- **امتلاء الكربون**: `facility_snapshot` ← `sensors[].yn.ratio_now` (0 = نظيف، 0.10 = حد التبديل، > 1 = Roll-up)
- **الساعات المتبقية**: `yn.hours_left`
- **لحظة Roll-up**: `root_cause` ← أول سبب `code == "rollup"`
- **سحابة البنزين حول المحطة**: `station.series[]` (benzene, wind_dir, wind_speed)، و`forecast.risk` للتوقع
- **إشارة الحالة الغريبة**: `anomalies.events[]`
- **الوقت**: ETMA تقدم الوقت بـ `POST /api/demo/jump {"hours": 24}`، وكل الطلبات تتحدث معه.
