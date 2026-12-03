"""Online booking lifecycle on Healthcare Patient Appointment."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, get_time, getdate, now_datetime

from talya import internal_booking
from talya.booking import validate_public_practitioner
from talya.booking_numbers import appointment_name, dubai_creation_date, website_booking_number
from talya.permissions import RECEPTION_ROLE
from talya.recipients import assert_patient_recipient, normalize_phone

APPOINTMENT = "Patient Appointment"
SOURCE = "custom_talya_booking_source"
STATE = "custom_talya_confirmation_state"
REFERENCE = "custom_talya_booking_reference"
KEY = "custom_talya_request_key"
LEGACY = "custom_talya_legacy_booking"
CONSENT = "custom_talya_privacy_consent"
CONSENT_AT = "custom_talya_privacy_consent_at"
PATIENT_TYPE = "custom_talya_patient_type"
LANGUAGE = "custom_talya_booking_language"
REJECTION = "custom_talya_rejection_reason"
RECEPTION_NOTES = "custom_talya_reception_notes"
NOTES_LEVEL = 10
SMS_ATTEMPT = "custom_talya_confirmation_sms_at"
ATTENDED_STATUSES = ("Checked In", "Checked Out", "Closed")
OWNED_FIELDS = (
	SOURCE,
	STATE,
	REFERENCE,
	KEY,
	LEGACY,
	CONSENT,
	CONSENT_AT,
	PATIENT_TYPE,
	LANGUAGE,
	REJECTION,
	SMS_ATTEMPT,
)
_OPERATION = object()


def install_fields():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	meta = frappe.get_meta(APPOINTMENT)
	if any(field.permlevel == NOTES_LEVEL and field.fieldname != RECEPTION_NOTES for field in meta.fields):
		frappe.throw(_("Appointment permission level 10 is already in use. Review reception notes access."))
	fields = [
		("custom_talya_booking_section", "Online Booking", "Section Break", {}),
		(SOURCE, "Booking Source", "Select", {"options": "\nOnline", "in_standard_filter": 1}),
		(
			STATE,
			"Booking Confirmation State",
			"Select",
			{"options": "\nPending\nConfirmed\nRejected\nCancelled", "in_standard_filter": 1},
		),
		(REFERENCE, "Booking Reference", "Data", {"unique": 1, "in_standard_filter": 1}),
		(PATIENT_TYPE, "Patient Type", "Select", {"options": "\nNew\nExisting"}),
		("custom_talya_booking_column", "", "Column Break", {}),
		(CONSENT, "Privacy Consent", "Check", {}),
		(CONSENT_AT, "Privacy Consent Recorded At", "Datetime", {}),
		(LANGUAGE, "Booking Language", "Select", {"options": "\nar\nen"}),
		(LEGACY, "Legacy Online Booking", "Link", {"options": "Talya Online Booking"}),
		(KEY, "Online Request Key", "Data", {"hidden": 1, "unique": 1}),
		(SMS_ATTEMPT, "Confirmation SMS Attempted At", "Datetime", {"hidden": 1}),
		(REJECTION, "Rejection Reason", "Small Text", {}),
		(RECEPTION_NOTES, "Reception Notes", "Small Text", {"permlevel": NOTES_LEVEL}),
	]
	after = "reference_docname"
	specs = []
	for fieldname, label, fieldtype, props in fields:
		data = {
			"fieldname": fieldname,
			"label": label,
			"fieldtype": fieldtype,
			"insert_after": after,
			"no_copy": 1,
			"read_only": int(fieldname != RECEPTION_NOTES),
			"print_hide": 1,
			**props,
		}
		if fieldtype == "Section Break":
			data["depends_on"] = "eval:doc.custom_talya_booking_source === 'Online'"
		specs.append(data)
		after = fieldname
	create_custom_fields({APPOINTMENT: specs}, update=True)
	ensure_reception_notes_permissions()


def ensure_reception_notes_permissions():
	from frappe.permissions import add_permission, update_permission_property

	filters = {"parent": APPOINTMENT, "role": RECEPTION_ROLE, "permlevel": NOTES_LEVEL}
	if not frappe.db.exists("Custom DocPerm", filters):
		add_permission(APPOINTMENT, RECEPTION_ROLE, permlevel=NOTES_LEVEL, ptype="read")
		update_permission_property(APPOINTMENT, RECEPTION_ROLE, NOTES_LEVEL, "write", 1)
		update_permission_property(APPOINTMENT, RECEPTION_ROLE, NOTES_LEVEL, "export", 0)


def is_online(doc):
	return doc.get(SOURCE) == "Online"


def is_pending(doc):
	return is_online(doc) and doc.get(STATE) == "Pending"


def website_permission(doc, ptype, user, verbose=False):
	return not is_pending(doc)


def _unreviewed_automations(doctypes):
	rules = [
		("Notification", "document_type", "enabled", 1),
		("Webhook", "webhook_doctype", "enabled", 1),
		("Server Script", "reference_doctype", "disabled", 0),
		("Automation Flow", "document_type", "enabled", 1),
	]
	return any(
		frappe.db.table_exists(rule) and frappe.db.exists(rule, {ref: ["in", doctypes], flag: value})
		for rule, ref, flag, value in rules
	)


def assert_booking_automation():
	# A rule with arbitrary code or external effects cannot be assumed safe in a
	# Pending transaction. Healthcare's built-in SMS is handled separately.
	if _unreviewed_automations([APPOINTMENT, "Event", "Talya Patient Inquiry"]):
		frappe.throw(_("Online booking automation needs administrator review before requests can be saved."))


class OnlineAppointmentMixin(Document):
	def autoname(self):
		date = dubai_creation_date(self.creation)
		self.name = appointment_name(date)
		if is_pending(self) and self.flags.talya_booking_operation is _OPERATION and not self.get(REFERENCE):
			self.set(REFERENCE, website_booking_number(date))

	def before_insert(self):
		parent = getattr(super(), "before_insert", None)
		if parent:
			parent()
		if self.get(SOURCE):
			self._validate_online_state()

	def before_validate(self):
		parent = getattr(super(), "before_validate", None)
		if parent:
			parent()
		self._validate_online_state()

	def _validate_online_state(self):
		old = self.get_doc_before_save()
		if self.flags.talya_booking_operation is not _OPERATION:
			if any((self.get(f) or None) != ((old.get(f) or None) if old else None) for f in OWNED_FIELDS):
				frappe.throw(_("Use the reception actions to manage online booking details."))
			if is_pending(self) and self.status:
				frappe.throw(_("Confirm the online booking before changing the appointment status."))
		if is_online(self) and self.get(STATE) in ("Rejected", "Cancelled") and self.status != "Cancelled":
			frappe.throw(_("A closed online request cannot be reopened."))
		if is_pending(self):
			assert_booking_automation()
			validate_public_practitioner(self.practitioner, self.department)
			if not (
				self.patient
				and self.practitioner
				and self.service_unit
				and self.appointment_for == "Practitioner"
				and not self.appointment_based_on_check_in
			):
				frappe.throw(_("An online request needs a Patient, practitioner and service unit."))
			if any(
				self.get(field)
				for field in (
					"service_request",
					"procedure_prescription",
					"insurance_policy",
					"insurance_coverage",
					"event",
					"invoiced",
					"add_video_conferencing",
					"therapy_plan",
					"inpatient_record",
				)
			):
				frappe.throw(_("Confirm the online booking before adding clinical or billing details."))
			self.reminded = 1  # Healthcare's scheduler otherwise reads every due row by timestamp.

	def set_status(self):
		if is_pending(self):
			# The online request has no clinical lifecycle until confirmation.
			# SQL NULL keeps it out of the native calendar and patient-facing appointment list.
			self.status = None
			return
		if is_online(self) and self.get(STATE) == "Confirmed" and getdate(self.appointment_date) < getdate():
			# Healthcare would auto-mark past dates as No Show. For online
			# bookings retain the existing lifecycle until staff record attendance.
			return
		super().set_status()

	def validate_set_only_once(self):
		old = self.get_doc_before_save()
		if not (old and is_pending(old) and is_pending(self)):
			return super().validate_set_only_once()
		visit = {"appointment_type": self.appointment_type, "duration": self.duration}
		if self.appointment_type == old.appointment_type and self.duration == old.duration:
			return super().validate_set_only_once()
		from talya.inquiries import require_reception

		require_reception()
		frappe.get_doc("Appointment Type", self.appointment_type).check_permission("read")
		# The shared scheduler has already validated and locked this interval.
		# Keep all other set-once checks, especially the Patient binding.
		try:
			self.update({field: old.get(field) for field in visit})
			return super().validate_set_only_once()
		finally:
			self.update(visit)

	def after_insert(self):
		if not is_online(self):
			super().after_insert()

	def on_update(self):
		if not is_online(self) or self.get(STATE) == "Confirmed":
			super().on_update()

	def on_payment_authorized(self, payment_status):
		if not is_pending(self):
			super().on_payment_authorized(payment_status)

	def run_notifications(self, method):
		if not is_pending(self):
			super().run_notifications(method)


def default_type():
	value = frappe.db.get_single_value("Healthcare Settings", "default_appointment_type")
	if not value:
		frappe.throw(_("Configure the default Healthcare appointment type before confirming requests."))
	return value


def _pending_values(patient, practitioner, date, appointment_type=None, **metadata):
	doc = frappe.new_doc(APPOINTMENT)
	doc.update(
		{
			"patient": patient,
			"practitioner": practitioner,
			"appointment_for": "Practitioner",
			"appointment_date": date,
			"appointment_type": appointment_type or default_type(),
			SOURCE: "Online",
			STATE: "Pending",
			**metadata,
		}
	)
	return doc


def public_slots(practitioner, date):
	if getdate(date) < getdate():
		return []
	doc = _pending_values(None, practitioner, date)
	msg_count = len(frappe.local.message_log)
	try:
		rows = internal_booking.availability(doc, public=True)["slots"]
		return sorted({row["time"] for row in rows if row["service_unit"]})
	except frappe.ValidationError:
		# The public response must not expose names or scheduling internals.
		del frappe.local.message_log[msg_count:]
		return []


def prepare_pending(
	*,
	patient,
	practitioner,
	date,
	time,
	department=None,
	appointment_type=None,
	service_unit=None,
	notes=None,
	public=False,
	lock=False,
	**metadata,
):
	selected = validate_public_practitioner(practitioner, department)
	doc = _pending_values(patient, practitioner, date, appointment_type, **metadata)
	doc.update(
		{
			"department": selected.department,
			"appointment_time": get_time(time),
			"service_unit": service_unit,
			"notes": notes,
		}
	)
	if not public:
		for dt, name in (
			("Patient", patient),
			("Healthcare Practitioner", practitioner),
			("Appointment Type", doc.appointment_type),
		):
			frappe.get_doc(dt, name).check_permission("read")
	if lock:
		internal_booking.lock_resources(doc)
		validate_public_practitioner(practitioner, doc.department, lock=True)
	result = internal_booking.availability(doc, lock=False, public=public)
	choices = [
		row
		for row in result["slots"]
		if row["service_unit"] and get_time(row["time"]) == doc.appointment_time
	]
	if not choices:
		frappe.throw(_("The requested slot is no longer available. Please select another slot."))
	if not public and len(choices) > 1:
		frappe.throw(_("Select a service unit before confirming."))
	choice = choices[0]
	doc.service_unit = choice["service_unit"]
	doc.duration = choice["duration"]
	doc.company = frappe.db.get_value("Healthcare Service Unit", doc.service_unit, "company")
	if not doc.company:
		frappe.throw(_("Configure the company for this Healthcare service unit."))
	if not public:
		frappe.get_doc("Company", doc.company).check_permission("read")
	doc.flags.talya_booking_operation = _OPERATION
	return doc


def insert_pending(doc, public=False):
	doc.insert(ignore_permissions=public)
	return doc


def _linked_inquiry(name):
	from talya.inquiries import INQUIRY

	return frappe.db.get_value(INQUIRY, {"linked_patient_appointment": name}, "name")


def _for_reception(name):
	from talya.inquiries import INQUIRY, require_reception

	require_reception()
	inquiry = _linked_inquiry(name)
	if inquiry:
		frappe.db.get_value(INQUIRY, inquiry, "name", for_update=True)
	legacy = frappe.db.get_value(APPOINTMENT, name, LEGACY)
	if legacy:
		frappe.db.get_value("Talya Online Booking", legacy, "name", for_update=True)
	doc = frappe.get_doc(APPOINTMENT, name, for_update=True)
	doc.check_permission("write")
	if not is_online(doc):
		frappe.throw(_("This appointment is not an online booking."))
	row = frappe.get_doc(INQUIRY, inquiry, for_update=True) if inquiry else None
	if row:
		row.check_permission("write")
	return doc, row


@frappe.whitelist(methods=["POST"])
def confirm(name, expected_modified=None):
	from talya.online_booking import _atomic

	with _atomic():
		doc, inquiry = _for_reception(name)
		if doc.get(STATE) == "Confirmed":
			return doc.name
		if not is_pending(doc):
			frappe.throw(_("Only pending bookings can be confirmed."))
		if expected_modified and get_datetime(expected_modified) != get_datetime(doc.modified):
			frappe.throw(_("This booking changed. Reload it and verify the details again."))
		assert_booking_automation()
		if not inquiry or inquiry.linked_patient != doc.patient:
			frappe.throw(_("Find and verify the correct Patient before confirming this booking."))
		assert_patient_recipient(inquiry, doc.patient)
		internal_booking.validate_appointment(doc, recheck=True)
		validate_public_practitioner(doc.practitioner, doc.department, lock=True)
		doc.set(STATE, "Confirmed")
		doc.reminded = 0
		doc.flags.talya_booking_operation = _OPERATION
		doc.save()
		doc.set_payment_details()
		if not doc.event:
			doc.insert_calendar_event()
			if doc.event:
				frappe.db.set_value("Event", doc.event, "send_reminder", 0, update_modified=False)
		if frappe.db.get_single_value("Healthcare Settings", "send_appointment_confirmation"):
			frappe.enqueue(
				"talya.appointment_booking.send_confirmation",
				appointment=doc.name,
				enqueue_after_commit=True,
				job_id=f"talya-booking-confirmation:{doc.name}",
				deduplicate=True,
			)
		return doc.name


def send_confirmation(appointment):
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import send_confirmation_msg

	from talya.inquiries import INQUIRY

	if not frappe.db.get_single_value("Healthcare Settings", "send_appointment_confirmation"):
		return
	doc = frappe.get_doc(APPOINTMENT, appointment, for_update=True)
	inquiry = _linked_inquiry(appointment)
	if doc.get(STATE) != "Confirmed" or doc.status == "Cancelled" or not inquiry or doc.get(SMS_ATTEMPT):
		return
	row = frappe.get_doc(INQUIRY, inquiry)
	mobile = frappe.db.get_value("Patient", doc.patient, "mobile")
	if not mobile or row.linked_patient != doc.patient or normalize_phone(mobile) != row.normalized_phone:
		return
	assert_patient_recipient(row, doc.patient, check_permission=False)
	# Reserve the one delivery attempt even if a completed job is retried.
	frappe.db.set_value(APPOINTMENT, doc.name, SMS_ATTEMPT, now_datetime(), update_modified=False)
	frappe.db.commit()
	send_confirmation_msg(doc)


@frappe.whitelist(methods=["POST"])
def reject(name, reason=None, expected_modified=None):
	return _close_pending(name, "Rejected", reason, expected_modified)


def _close_pending(name, state, reason=None, expected_modified=None):
	from talya.online_booking import _atomic

	with _atomic():
		doc, _inquiry = _for_reception(name)
		if doc.get(STATE) == state:
			return doc.name
		if not is_pending(doc):
			frappe.throw(_("Only pending bookings can be rejected."))
		if expected_modified and get_datetime(expected_modified) != get_datetime(doc.modified):
			frappe.throw(_("This booking changed. Reload it and verify the details again."))
		if state == "Rejected" and not str(reason or "").strip():
			frappe.throw(_("A rejection reason is required."))
		doc.flags.talya_booking_operation = _OPERATION
		doc.update({STATE: state, REJECTION: str(reason or "").strip()[:1000], "status": "Cancelled"})
		doc.save()
		return doc.name


@frappe.whitelist(methods=["POST"])
def update_status(appointment_id, status):
	"""Healthcare's update_status writes through DB and skips document hooks."""
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import (
		update_status as standard,
	)

	from talya.inquiries import appointment_changed

	doc = frappe.get_doc(APPOINTMENT, appointment_id, for_update=status == "No Show")
	doc.check_permission("write")
	if is_pending(doc):
		if status == "Cancelled":
			return _close_pending(appointment_id, "Cancelled")
		frappe.throw(_("Confirm the online booking before changing the appointment status."))
	if is_online(doc) and doc.get(STATE) in ("Cancelled", "Rejected") and status != "Cancelled":
		frappe.throw(_("A closed online request cannot be reopened."))
	if is_online(doc) and status == "No Show" and doc.status in ATTENDED_STATUSES:
		frappe.throw(_("A booking with recorded attendance cannot be marked as No Show."))
	result = standard(appointment_id, status)
	if status == "Cancelled":
		appointment_changed(doc.reload())
	return result


@frappe.whitelist(methods=["POST"])
def invoice_appointment(appointment_name, discount_percentage=0, discount_amount=0):
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import (
		invoice_appointment as standard,
	)

	doc = frappe.get_doc(APPOINTMENT, appointment_name)
	if is_pending(doc):
		doc.check_permission("read")
		frappe.throw(_("Confirm the online booking before adding clinical or billing details."))
	return standard(appointment_name, discount_percentage, discount_amount)


@frappe.whitelist()
def update_fee_validity(appointment):
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import get_appointment_doc
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import (
		update_fee_validity as standard,
	)

	doc = get_appointment_doc(appointment)
	if doc.name and frappe.db.get_value(APPOINTMENT, doc.name, STATE) == "Pending":
		frappe.has_permission(APPOINTMENT, "read", doc.name, throw=True)
		frappe.throw(_("Confirm the online booking before adding clinical or billing details."))
	return standard(doc)


@frappe.whitelist()
def make_encounter(source_name, target_doc=None):
	from healthcare.healthcare.doctype.patient_appointment.patient_appointment import (
		make_encounter as standard,
	)

	doc = frappe.get_doc(APPOINTMENT, source_name)
	doc.check_permission("read")
	if is_pending(doc):
		frappe.throw(_("Confirm the online booking before adding clinical or billing details."))
	return standard(source_name, target_doc)
