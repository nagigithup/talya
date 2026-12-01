"""Explicit and repeatable migration of legacy Talya website requests."""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from talya import appointment_booking as ap
from talya import inquiries, online_booking
from talya.recipients import assert_patient_recipient, normalize_phone


def metadata(booking, state):
	return {
		ap.SOURCE: "Online",
		ap.STATE: state,
		ap.REFERENCE: booking.booking_reference or booking.name,
		ap.KEY: booking.public_request_key or None,
		ap.LEGACY: booking.name,
		ap.CONSENT: booking.consent_accepted,
		ap.CONSENT_AT: booking.consent_timestamp,
		ap.PATIENT_TYPE: booking.patient_type or None,
		ap.LANGUAGE: booking.language or None,
		ap.RECEPTION_NOTES: booking.reception_notes,
		ap.REJECTION: booking.rejection_reason,
	}


def prepare_legacy(booking, lock=False):
	inquiry = online_booking._inquiry(booking, lock=lock)
	if inquiry:
		assert_patient_recipient(inquiry, booking.linked_patient)
	assert_patient_recipient(
		frappe._dict(normalized_phone=normalize_phone(booking.mobile_number)),
		booking.linked_patient,
	)
	return ap.prepare_pending(
		patient=booking.linked_patient,
		practitioner=booking.healthcare_practitioner,
		date=booking.preferred_date,
		time=booking.preferred_time,
		department=booking.medical_department,
		appointment_type=booking.appointment_type,
		service_unit=booking.service_unit,
		notes=booking.patient_notes,
		lock=lock,
		**metadata(booking, "Pending"),
	)


def attach_pending(booking, appointment):
	inquiry = online_booking._inquiry(booking, lock=True)
	if not inquiry:
		inquiry = frappe.get_doc(inquiries.INQUIRY, inquiries.sync_booking(booking))
	if inquiry.linked_patient != appointment.patient:
		frappe.throw(_("Find and verify the correct Patient before confirming this booking."))
	if inquiry.linked_patient_appointment and inquiry.linked_patient_appointment != appointment.name:
		frappe.throw(_("This request is already linked to an appointment."))
	# Keep reception contact, notes, opt-out and consent intact.
	frappe.db.set_value(inquiries.INQUIRY, inquiry.name, "linked_patient_appointment", appointment.name)
	frappe.db.set_value(
		booking.doctype,
		booking.name,
		"linked_patient_appointment",
		appointment.name,
	)
	booking.linked_patient_appointment = appointment.name


def _linked(booking, dry_run):
	appointment = frappe.get_doc(ap.APPOINTMENT, booking.linked_patient_appointment, for_update=not dry_run)
	if appointment.get(ap.LEGACY) == booking.name:
		return "skipped", "already_migrated"
	if frappe.db.exists(
		booking.doctype, {"name": ["!=", booking.name], "linked_patient_appointment": appointment.name}
	):
		return "unresolved", "appointment_shared_by_legacy_requests"
	if appointment.get(ap.SOURCE) or (
		booking.linked_patient and appointment.patient != booking.linked_patient
	):
		return "unresolved", "linked_appointment_conflicts"
	if not appointment.patient:
		return "unresolved", "missing_patient"
	if booking.booking_status == "Pending" and appointment.status != "Cancelled":
		return "unresolved", "existing_appointment_requires_review"
	state = (
		"Rejected"
		if booking.booking_status == "Rejected"
		else "Cancelled"
		if appointment.status == "Cancelled"
		or appointment.docstatus == 2
		or booking.booking_status == "Cancelled"
		else "Confirmed"
	)
	if not dry_run:
		# Metadata only. Do not replay any appointment, Event, billing or message hooks.
		frappe.db.set_value(ap.APPOINTMENT, appointment.name, metadata(booking, state), update_modified=False)
	return "linked", None


def _migrate_one(booking, dry_run):
	if booking.linked_patient_appointment:
		if not frappe.db.exists(ap.APPOINTMENT, booking.linked_patient_appointment):
			return "unresolved", "appointment_missing"
		return _linked(booking, dry_run)
	if booking.booking_status != "Pending":
		if booking.booking_status == "Confirmed":
			return "unresolved", "confirmed_without_appointment"
		return "skipped", "historical_request"
	if not booking.linked_patient or not frappe.db.exists("Patient", booking.linked_patient):
		return "unresolved", "missing_patient"
	if not (
		online_booking._is_verified(booking, lock=not dry_run)
		or online_booking._is_publicly_linked(booking, lock=not dry_run)
	):
		return "unresolved", "patient_verification_required"
	if getdate(booking.preferred_date) < getdate():
		return "unresolved", "requested_date_has_passed"
	collision = frappe.db.exists(ap.APPOINTMENT, {ap.REFERENCE: booking.booking_reference or booking.name})
	if collision or (
		booking.public_request_key and frappe.db.exists(ap.APPOINTMENT, {ap.KEY: booking.public_request_key})
	):
		return "unresolved", "booking_reference_conflicts"
	ap.assert_booking_automation()
	appointment = prepare_legacy(booking, lock=not dry_run)
	if not dry_run:
		ap.insert_pending(appointment)
		attach_pending(booking, appointment)
	return "migrated", None


def run(dry_run=True):
	"""Dry-run by default; the caller explicitly opts in to writing."""
	frappe.only_for("System Manager")
	dry_run = bool(cint(dry_run) or str(dry_run).lower() == "true")
	result = {"dry_run": dry_run, "linked": 0, "migrated": 0, "skipped": 0, "unresolved": 0, "review": []}
	for name in frappe.get_all(online_booking.BOOKING, pluck="name", order_by="creation asc, name asc"):
		message_count = len(frappe.local.message_log)
		try:
			if dry_run:
				booking = online_booking._booking(name)
				bucket, reason = _migrate_one(booking, dry_run)
			else:
				with online_booking._atomic():
					booking = online_booking._booking(name, write=True, lock=True)
					bucket, reason = _migrate_one(booking, dry_run)
		except (frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError):
			bucket, reason = "unresolved", "recipient_or_visit_configuration_requires_review"
		finally:
			del frappe.local.message_log[message_count:]
		result[bucket] += 1
		if bucket == "unresolved":
			result["review"].append({"reference": name, "reason": reason})
	return result
