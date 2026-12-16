# مجلد المراجع الجامعية (`data/`)

ضع هنا كل ملفات الجامعة المرجعية (لوائح، توصيف برامج ومقررات، تقارير، معايير جودة، استبيانات)
بصيغة **PDF أو Word (.docx)**، ثم شغّل أمرًا واحدًا ليتم استخراج النص وتقطيعه وفهرسته في قاعدة البيانات ومخزن المتجهات،
وبعدها يمكن السؤال عنها من الواجهة `/app` أو من `POST /chat/ask`.

## الهيكل

```
data/
  regulations/              → لائحة / تنظيم
  program_specifications/   → توصيف برنامج
  course_specifications/    → توصيف مقرر
  course_reports/           → تقرير مقرر
  quality_standards/        → معيار جودة
  surveys/                  → استبيان
  other/                    → أي مستند آخر
```

اسم المجلد الأول تحت `data/` هو الذي يحدد نوع المستند تلقائيًا.
يمكنك أيضًا وضع ملفات مباشرة في أصل `data/` وستُسجَّل كنوع `other`،
أو فرض نوع واحد للكل باستخدام `--doc-type`.

> مجلد `data/compliance/` مختلف: يحتوي **قوالب CSV/XLSX** لبيانات البرامج والمقررات وأعضاء هيئة التدريس والطلاب،
> ويُستورد بأمر `scripts/import_compliance.py` وليس بأمر `ingest_folder.py`. التفاصيل في `data/compliance/README.md`.

## التشغيل

```bash
# معاينة ما سيحدث بدون كتابة أي شيء
python scripts/ingest_folder.py --dry-run

# الاستيراد الفعلي (PDF و Word .docx)
python scripts/ingest_folder.py

# إعادة فهرسة الملفات الموجودة مسبقًا (بعد تغيير إعدادات التقطيع/التضمين)
python scripts/ingest_folder.py --force
```

خيارات مفيدة:

```bash
python scripts/ingest_folder.py --root "D:/University/References"   # مجلد آخر
python scripts/ingest_folder.py --doc-type regulation --access-level faculty
python scripts/ingest_folder.py --year 2026
python scripts/ingest_folder.py --in-place   # لا ينسخ الملفات إلى uploads/
```

## ماذا يحدث للملف؟

1. حساب SHA-256: لو الملف موجود مسبقًا يُتخطّى (آمن لإعادة التشغيل).
2. نسخ الملف إلى `uploads/` (أو استخدامه في مكانه مع `--in-place`).
3. إنشاء سجل `Document` في قاعدة البيانات (SQLite/PostgreSQL).
4. استخراج نص كل صفحة (مع OCR إن توفر Tesseract) وتخزين `DocumentPage`.
5. تقطيع الصفحات وتخزين `Chunk` + توليد المتجهات في ChromaDB.
6. تعليم المستند `indexed` ليصبح متاحًا للاسترجاع فورًا.

## ملاحظات

- **PDF و Word (.docx)** مدعومان؛ بقية الملفات تُتجاهل ويُطبع عددها.
- ملفات Word ليس لها صفحات ثابتة، لذا تُقسَّم إلى «صفحات منطقية» عند فواصل الصفحات أو كل ~3000 حرف (قابل للتعديل بـ `DOCX_PAGE_CHARS`). أرقام الصفحات تقريبية لكنها ثابتة لنفس الملف.
- ملفات PDF الممسوحة ضوئيًا تحتاج **Tesseract + بيانات `ara` و`eng`**، وإلا قد تُفهرس بصفحات فارغة.
- الملفات المكررة (نفس البصمة) لا تُضاعف السجلات.
- المستندات الفاشلة تُعاد محاولتها تلقائيًا في التشغيل التالي، ويمكن إجبار الكل بـ `--force`.
- ملفات هذا المجلد **قد تكون سرية**؛ لا تضعها في Git. تمت إضافة PDF/DOCX إلى `.gitignore`.
- شغّل الاستيراد والسيرفر متوقف أو هادئ لتجنّب تعارض الكتابة على SQLite/Chroma.
