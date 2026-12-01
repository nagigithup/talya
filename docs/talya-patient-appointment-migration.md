# Talya online appointment migration

## Local audit before implementation

- Frappe and ERPNext 16.61.0, Healthcare 16.9.0, Talya 0.0.1. The installed Healthcare `patient_appointment.json` defines `patient` as a mandatory, set-once Link to Patient. Its lifecycle contains Scheduled, Open, Confirmed, Checked In, Checked Out, Closed, Cancelled and No Show.
- Website `talya.api` calls `public_booking`. Existing-patient resolution returns a first name and a session-bound opaque reference. Submission rechecks identity/phone matches, or creates a Patient in the same transaction. It currently inserts a Pending Talya Online Booking. The website reserves starts in the legacy table and gives a generic notice for upcoming bookings with another practitioner.
- `online_booking.confirm` checks the reception role and document permissions, locks the inquiry/request, checks the recipient, then calls `booking.create_patient_appointment`. The inquiry portal `inquiries.confirm` delegates website requests to that endpoint and independently creates standard appointments for other inquiries. `inquiries.book` is its older compatibility entry point. The legacy Desk and inquiry links point to Talya Online Booking, while confirmed inquiries link to Patient Appointment. `setup.backfill_booking_inquiries` backfills missing legacy inquiries.
- Healthcare's appointment controller runs overlaps, unavailability, status, and queue checks in `validate`. `after_insert` can send Healthcare SMS, creates a private Event with reminders enabled by default, and applies prescription, billing and service-request effects. `on_update` manages fee validity/insurance. Its public `update_status` changes the database directly, bypassing Talya document events. Healthcare schedules reminders and daily lifecycle updates. Its calendar excludes SQL NULL status, as does the native public appointment list, which selects Open and Scheduled.
- Normal Frappe document events can evaluate Notifications, Webhooks, Server Scripts, and Automations. No enabled rules for this local workflow were observed. Healthcare SMS registration, confirmation and reminders are disabled locally. Talya's WhatsApp send requires its own consent, authorization and recipient verification. Confirmation here was silent. Talya's reminder job reads Booked inquiries and their linked appointments.
- Talya's `internal_booking.availability` checks 30-minute starts against schedules, full duration, service-unit capacity, patient overlap and closures. The existing Patient Appointment write hook rechecks practitioner bookings. The older public check used exact starts and ignored visit interval/room conflicts. Some Healthcare reports aggregate all Patient Appointment rows when no status filter is set, so an unfiltered aggregate may count pending records after cutover.
- Reception can read/create/write Patient Appointment and has no export, report or delete through Talya Receptionist. Patient matching uses the existing field-level access and authorized verification. There were six linked Confirmed requests and three unlinked Pending requests. Two of the pending requests lack a Patient. The third has a Patient; its recipient, date and schedule still require the migration's eligibility checks. The default online Appointment Type is configured for 30 minutes and the existing second-visit type for 60 minutes.

## Implemented workflow

| Entry point | Behavior |
| --- | --- |
| Website, existing or new Patient | Saves the linked Patient Appointment and communication inquiry in one transaction. The response keeps the opaque booking reference, and a retry uses the existing request key. |
| Appointment Desk and inquiries portal | Reception confirms or rejects the existing appointment; the inquiry keeps its conversation, notes and consent. Reception can reschedule a Pending request, including changing the visit type. The Patient link stays immutable. A different recipient requires a new request. |
| Direct staff appointment | Uses Healthcare's workflow and the shared scheduling checks. The Talya online fields are empty for ordinary appointments. |
| Calendar and notification delivery | Pending uses a NULL Healthcare status, skips the standard insert side effects and suppresses built-in reminders. Confirmation starts the normal clinical lifecycle and creates the private calendar event. A configured Healthcare confirmation SMS is queued only after commit, checks the recipient again and reserves one send attempt. Talya's manual WhatsApp and consent rules remain in the inquiry. No automated WhatsApp acknowledgment or confirmation is added. |
| Legacy requests and reports | Old references and their inquiry history remain available. An unresolved request still occupies its future interval until it is resolved or closed. Pending appointments are visible in Desk with the separate confirmation state. Healthcare reports that count every appointment row can include them; use the booking-confirmation filter in the appointment list for the online queue. |

The current public form continues to use the configured default Appointment Type and a bookable service unit. Reception can choose the existing 60-minute visit in the reschedule dialog. Active appointment holds use the stored duration. Existing records with no assigned room keep their practitioner hold until reception resolves the request.

Enabled custom Notification, Webhook, Server Script or Automation Flow rules for the online appointment/inquiry/Event path need review before activating them alongside online booking. Check scheduled custom rules too, since they can query records independently of the normal document events. The local configuration had no active rules for these records and SMS/WhatsApp reminders remained disabled.

## Local migration result

| Run | Linked | Migrated | Skipped | Unresolved |
| --- | ---: | ---: | ---: | ---: |
| Dry run before migration | 6 | 1 | 0 | 2 |
| Applied locally | 6 | 1 | 0 | 2 |
| Second apply | 0 | 0 | 7 | 2 |

The dry run lists unresolved booking references for authorized reception staff. Reception must verify and link a Patient and pick a future time if needed. Their original records and inquiry links remain readable. For previously linked appointments, the migration updates booking metadata without rerunning Healthcare's insertion effects.

After the app fields are installed on the local site, the migration can be inspected or rerun explicitly:

```sh
bench --site talya.localhost execute talya.booking_migration.run
bench --site talya.localhost execute talya.booking_migration.run --kwargs '{"dry_run":0}'
```

Local smoke checks used synthetic records rolled back after verification. They covered guest new and existing Patient flows, retry identity, reception confirmation via the portal and Desk, a 60-minute reschedule on the same record, a manual overlap at the second half-hour, event creation only on confirmation, cancellation and rejection releasing slots, and the second migration apply. No test notification was sent. The live SMS path, sustained concurrency, and automated suites remain untested in this pass.

HTTP checks passed for the Arabic and English homepage and inquiry portal, both doctors' public availability, and the migrated appointment's Desk route. Guest access to the standard appointment resource was denied. A rollback-only historical request verified that an unresolved future slot remains held until rejection.

## Changed files

- `talya/appointment_booking.py` and `talya/booking_migration.py` define the appointment extension, reception actions, schema, and legacy transfer.
- `talya/public_booking.py`, `talya/booking.py`, `talya/internal_booking.py`, `talya/online_booking.py`, and `talya/inquiries.py` switch the entry points and share slot and recipient checks.
- `talya/hooks.py` and `talya/setup.py` install the extension, fields, and appointment integration. Reception notes copied from legacy requests have a separate field permission level for authorized reception.
- The legacy and inquiry controllers remain in `talya/talya/doctype/talya_online_booking/` and `talya/talya/doctype/talya_patient_inquiry/`. New records are blocked in the legacy DocType.
- `talya/public/js/talya_patient_appointment.js`, `talya/public/js/talya_online_booking.js`, `talya/public/js/patient-inquiries.js`, `talya/inquiry_labels.py`, and `talya/translations/ar.csv` cover Desk and portal actions and translations.
