# مراجع مِسبار (ملحق العرض)
المصدر: ملحق المراجع في عرض المشروع. ضعوا نسخ هذي الأوراق في `knowledge/papers/` عشان المساعد يقدر يقتبس منها مباشرة.

## التقنية: حساس KAUST
[1] Mhanna M., Sy M., Arfaj A., Llamas J., Farooq A. (2024). A highly sensitive and selective laser-based BTEX sensor for occupational and environmental monitoring. Applied Optics 63(11), 2892–2899.
https://egusphere.copernicus.org/preprints/2023/egusphere-2023-514
— الحساس الليزري اللي يعتمد عليه مِسبار: يفصل Benzene عن Toluene، حد الكشف 11.4 ppb خلال 10 ثوانٍ.

[2] King Abdullah University of Science and Technology (KAUST). Laser focus on air pollution.
https://www.kaust.edu.sa/ar/news/kaust-insights-for-air-pollution-a-laser-focus-on-a-more-sensitive-speedy-system

## الصحة والبيئة
[3] IARC (2018). Benzene. IARC Monographs Vol. 120 (Group 1 carcinogen). https://publications.iarc.who.int/576
— البنزين مسرطن مؤكد من المجموعة الأولى.

[4] WHO (2010). Guidelines for Indoor Air Quality: Selected Pollutants — Benzene. https://www.ncbi.nlm.nih.gov/books/NBK138708/
— لا يوجد حد آمن للتعرض للبنزين.

[5] NIOSH. Pocket Guide to Chemical Hazards: Benzene (REL 0.1 ppm). https://www.cdc.gov/niosh/npg/npgd0049.html

[6] US EPA. Method 25A: Total Gaseous Organic Concentration Using a Flame Ionization Analyzer.
https://19january2021snapshot.epa.gov/sites/static/files/2016-06/documents/m-25a.pdf
— اختبار المجموع (FID) اللي يقيس مجموع الأبخرة ولا يفرّق البنزين.

[7] Adsorption characteristics of binary vapors among acetone, MEK, benzene, and toluene. Korean J. Chem. Eng. 25(5), 1154 (2008).
https://www.kiche.or.kr/journal/kjche/view/all/25/5/1154
— أساس ظاهرة Roll-up: التولوين يطرد البنزين من الكربون النشط.

[8] Sun L., Li G., Wan S., An T. (2010). Chemosphere 78(3), 313–318. https://doi.org/10.1016/j.chemosphere.2009.10.032
— الجهاز الضوئي PCO: إذا ضعف ضوء UV يتحول جزء من التولوين إلى بنزين.

## السياق السعودي والقطاع غير الربحي
[9] Ministry of Industry and Mineral Resources, Annual Report 2025 (via Okaz): 10,394 producing factories. https://www.okaz.com.sa/economy/na/2246843

[10] Zafar M. et al. (2021). Risk assessment of ambient air pollutants around fuel stations in urban cities of KSA. Int. J. Prev. Med. 12, 91. https://pmc.ncbi.nlm.nih.gov/articles/PMC8428307/

[11] ETMA Newsletter (2022). ETMA: Saudi Arabian Section of the Air & Waste Management Association.
https://pmu.edu.sa/attachments/academics/pdf/udp/coe/dept/ce/ETMA-Newsletter-June-2022.pdf

[12] Saudi Vision 2030 non-profit target: 5% of GDP (Okaz, 2025). https://www.okaz.com.sa/news/local/2197299

## بيانات ومصادر أخرى في الكود
- بيانات EPA AQS، محطة 48-201-1039 (Houston Deer Park #2): ai_data/epa_deerpark_2024.csv و 2025.
- Valverde et al. 2026: منحنيات اختراق الكربون من 7 تجارب مخبرية (research/).
- RCER-2015: حد التصريح الافتراضي للمركبات العضوية في المدخنة 20 mg/m³ (قابل للتعديل لكل منشأة).

ملاحظة: أرقام أداء مِسبار في العرض كلها من محاكاة الفريق، وليست من تجربة ميدانية.
