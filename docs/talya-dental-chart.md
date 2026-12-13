# Dental chart in Patient Encounter

Run the standard site migration to sync `Talya Dental Chart Entry`, the Desk tab, and the `Talya Dental Practitioner` role. In User, assign the dental role to each approved dentist who already has the appropriate Healthcare access. Link the Desk user to their active Healthcare Practitioner record. The dental role adds no Patient or Patient Encounter permissions. The chart is available on saved encounters assigned to that practitioner.

Open **Patient Encounter → Dental Chart**. Mixed view shows all 32 permanent and 20 primary FDI teeth. Permanent and Primary views show each dentition on its own. The patient's right appears on the left in both Arabic and English.

Add or edit entries while the encounter is a draft and the practitioner has write access. Submitted or cancelled encounters are read-only. Previous visits show entries for the selected tooth from earlier encounters the dentist may read. Cancelled encounters are excluded from that history. Patient and practitioner cannot change on an encounter with dental entries.

The Desk chart uses the upstream measured tooth drawings and FDI logic. Its pinned revision, adaptations, and MIT terms are recorded in [the asset notice](../talya/public/odontogram/NOTICE.md).
