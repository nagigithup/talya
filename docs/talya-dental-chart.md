# Dental chart in Patient Encounter

Run the standard site migration to sync `Talya Dental Chart Entry`, the Desk tab, and the `Talya Dental Practitioner` role. In User, assign the dental role to each approved dentist who already has the appropriate Healthcare access. Link the Desk user to their active Healthcare Practitioner record. The dental role adds no Patient or Patient Encounter permissions. The chart is available on saved encounters assigned to that practitioner.

Open **Patient Encounter → Dental Chart**. Mixed view shows all 32 permanent and 20 primary FDI teeth. Permanent and Primary views show each dentition on its own. The patient's right appears on the left in both Arabic and English.

Add or edit entries while the encounter is a draft and the practitioner has write access. Submitted or cancelled encounters are read-only. Previous visits show entries for the selected tooth from earlier encounters the dentist may read. Cancelled encounters are excluded from that history. Patient and practitioner cannot change on an encounter with dental entries.

The Desk chart uses the upstream measured tooth drawings and FDI logic. Its pinned revision, adaptations, and MIT terms are recorded in [the asset notice](../talya/public/odontogram/NOTICE.md).

## Optional Riayati readiness

The optional encounter review requires Riayati Integration 0.2.1 and the updated Talya chart. With 0.2.0 or no consumer installed, the review action and coding inputs remain hidden. The original chart remains independent. The hook `riayati_dental_adapter` points to `talya.riayati_dental.events`. The provider loads the consumer only on sites where it is installed. There is no live connection.

1. Sync the Talya Dental Chart Entry and Riayati Code System and Code Mapping metadata. Clear the site cache and reload Desk.
2. Use a saved, non-cancelled Patient Encounter. The signed-in user must be the assigned active practitioner, have Talya Dental Practitioner, read access to the encounter, patient and practitioner, and a Riayati Manager role and active Manager grant at the routed facility. Existing chart writing rules still apply.
3. Turn on offline review, enable the local dental adapter at the facility and choose an active dental rule. Complete the facility, encounter, patient and practitioner mappings. A shared Company needs explicit routing or a previous visit mapping.
4. When adding or editing a draft chart entry, enter optional local keys separately from clinical text. Use 1–80 ASCII letters, digits, dots, underscores or hyphens. Existing Finding expects a finding key. Planned and Completed expect a procedure key. Both keys may be present. Notes and the free-text finding or procedure are excluded. Legacy entries without keys remain unassessed. Submitted entries stay read-only.
5. In Riayati Code Mapping create approved, versioned links with the exact keys. Use Dental procedure with a licensed CDT edition and Dental finding with the applicable approved terminology. For Dental numbering, choose UNS, enter the original local key such as `FDI:11` and a separately reviewed target. Confirm the mapping explicitly before approval. No crosswalk is included or inferred. Keep use rights and effective dates current.
6. Open **Riayati Readiness** on the saved encounter. The server rechecks access and returns only that visit's check results and recommended corrections. An unsaved chart edit is outside the saved review. The dashboard also shows reason counts and drill-downs within the viewer's permissions.

The adapter uses the existing private chart service and its exact visit, patient and practitioner filters. It never invokes history. A readable visit with no rows returns an empty sequence. A missing source or insufficient access returns no assessment. Missing keys and unconfirmed mappings stay unassessed. No automatic edits or conversions occur.

## جاهزية رعايتي الاختيارية

تتطلب مراجعة الزيارة الإصدار 0.2.1 من تكامل رعايتي وتحديث مخطط الأسنان في تاليا. يبقى زر المراجعة وحقلا الترميز مخفية عند استخدام الإصدار 0.2.0 أو غياب التكامل. يستمر مخطط الأسنان بالعمل دون تطبيق رعايتي. يلزم أن يكون المستخدم هو الممارس النشط المعيّن للزيارة، وأن يحمل دور ممارس طب أسنان في تاليا ودور مدير رعايتي ومنحة مدير سارية في المنشأة، مع صلاحية قراءة الزيارة والمريض والممارس. فعّل المراجعة المحلية وموائم الأسنان وقاعدة الفحص في المنشأة، وأكمل روابط الزيارة والهوية والممارس.

عند تحرير مخطط زيارة مسودة أدخل مفتاحاً محلياً للملاحظة القائمة أو للإجراء المخطط أو المكتمل. تبقى المفاتيح اختيارية ولا يُستنتج أي منها من النص السريري. اربط مفتاح الإجراء بإصدار CDT المرخّص ومفتاح الملاحظة بالمصطلحات المعتمدة. لربط السن اختر فئة ترقيم الأسنان ونظام UNS، واستخدم مفتاحاً مثل `FDI:11`، ثم أدخل الرقم المقابل بعد التحقق المستقل وأكّد الربط قبل الاعتماد. يبقى رقم السن الأصلي محفوظاً دون تحويل تلقائي.

افتح **جاهزية رعايتي** في الزيارة المحفوظة لمراجعة النتائج والتصحيحات المقترحة. لا تُسترجع ملاحظات الزيارات السابقة ولا تتغيّر السجلات التاريخية. تظل الروابط المفقودة أو غير المؤكدة دون تقييم.

لا يمنع نقص رقم سن في سجل سابق فتح المخطط. لا تظهر الأرقام غير الصالحة على الرسم، وتبقى السجلات الأصلية محفوظة للمراجعة. احفظ تعديلات المخطط قبل فتح نتائج الجاهزية.

## Regression checklist

Rows with invalid or missing tooth numbers remain available to the authorized review. They do not mark teeth in the chart. No historical entry is rewritten. Run the adapter regression tests in `talya.tests.test_riayati_dental` and the Desk chart tests with synthetic data.

Compare the existing chart with the consumer absent, disabled and enabled. Use two dentists, revoked and wrong-facility grants, two visits for one patient and an explicitly routed encounter in a shared Company. Check that only the assigned practitioner can open readiness. Verify duplicate-save handling, stale edits, chart history, immutable submitted entries, key preservation by older clients, mixed dentition, invalid surfaces, code expiry, missing numbering confirmation, RTL and small screens. Confirm that neither chart notes nor source identifiers appear in the response or audit payloads.
