"""Internal Healthcare booking: half-hour starts, full visit availability, resource locks."""

import datetime
import math

import frappe
from frappe import _
from frappe.utils import cint, flt, get_time, getdate, now_datetime

STEP_MINUTES = 30
SCHEDULING_FIELDS = (
	"patient",
	"practitioner",
	"service_unit",
	"appointment_date",
	"appointment_time",
	"appointment_type",
	"duration",
)


def _moment(date, value):
	return datetime.datetime.combine(getdate(date), get_time(value))


def _windows(intervals):
	merged = []
	for start, end in sorted(intervals):
		if end <= start:
			continue
		if merged and start <= merged[-1][1]:
			merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
		else:
			merged.append((start, end))
	return merged


def _overlaps(start, end, interval):
	return start < interval[1] and end > interval[0]


def _scheduling_value(doc, field):
	value = doc.get(field)
	if field == "appointment_date" and value:
		return getdate(value)
	if field == "appointment_time" and value is not None:
		return get_time(value)
	if field == "duration":
		return cint(value)
	return value or ""


def _duration(appointment_type, lock=False):
	row = frappe.db.get_value(
		"Appointment Type",
		appointment_type,
		["allow_booking_for", "default_duration"],
		as_dict=True,
		for_update=lock,
	)
	if not row or row.allow_booking_for != "Practitioner":
		frappe.throw(_("Choose an appointment type for Practitioner booking."))
	minutes = cint(row.default_duration)
	if minutes <= 0:
		frappe.throw(_("Configure a positive appointment duration."))
	return minutes


def _busy_appointments(doc, units, lock=False):
	# A locking read is necessary after waiting for a resource: a repeatable-read
	# transaction may already hold an older snapshot from loading its inquiry.
	conditions = ["practitioner = %(practitioner)s"]
	date = getdate(doc.appointment_date)
	params = {
		"practitioner": doc.practitioner or "",
		"date": date,
		"previous_date": date - datetime.timedelta(days=1),
		"name": doc.name or "",
	}
	if units:
		conditions.append("service_unit in %(units)s")
		params["units"] = tuple(units)
	if doc.patient:
		conditions.append("patient = %(patient)s")
		params["patient"] = doc.patient
	return frappe.db.sql(
		"""select name, practitioner, patient, service_unit, appointment_date, appointment_time,
			duration, appointment_type, custom_talya_confirmation_state from `tabPatient Appointment`
		where appointment_date between %(previous_date)s and %(date)s and name != %(name)s
		and appointment_time is not null and coalesce(status, '') != 'Cancelled' and docstatus != 2 and ("""
		+ " or ".join(conditions)
		+ ")"
		+ (" for update" if lock else ""),
		params,
		as_dict=True,
	)


def _legacy_holds(doc, units, lock=False):
	params = {
		"practitioner": doc.practitioner or "",
		"date": doc.appointment_date,
		"legacy": doc.get("custom_talya_legacy_booking") or "",
	}
	conditions = ["healthcare_practitioner = %(practitioner)s"]
	if units:
		conditions.append("service_unit in %(units)s")
		params["units"] = tuple(units)
	if doc.patient:
		conditions.append("linked_patient = %(patient)s")
		params["patient"] = doc.patient
	rows = frappe.db.sql(
		"""select name, healthcare_practitioner as practitioner, linked_patient as patient,
			service_unit, preferred_date as appointment_date, preferred_time as appointment_time,
			appointment_type from `tabTalya Online Booking`
		where preferred_date = %(date)s and preferred_time is not null
		and booking_status in ('Pending', 'Confirmed')
		and coalesce(linked_patient_appointment, '') = '' and name != %(legacy)s and ("""
		+ " or ".join(conditions)
		+ ")"
		+ (" for update" if lock else ""),
		params,
		as_dict=True,
	)
	if rows:
		default_type = frappe.db.get_single_value("Healthcare Settings", "default_appointment_type")
		for row in rows:
			row.appointment_type = row.appointment_type or default_type
	return rows


def _interval(row):
	start = _moment(row.appointment_date, row.appointment_time)
	minutes = flt(row.duration) or flt(
		frappe.db.get_value("Appointment Type", row.appointment_type, "default_duration")
	)
	if minutes > 0:
		return start, start + datetime.timedelta(minutes=minutes)
	date = getdate(row.appointment_date)
	return _moment(date, "00:00"), _moment(date + datetime.timedelta(days=1), "00:00")


def _schedule_groups(doc, date, public):
	from healthcare.healthcare.doctype.patient_appointment import patient_appointment as healthcare

	if not public:
		return healthcare.get_availability_data(str(date), doc.practitioner, doc)["slot_details"]
	# The public API deliberately cannot call Healthcare's visit API, which
	# requires access to the Patient. Use the same schedule and leave helpers
	# without transferring the private fee-validity or appointment data.
	practitioner = frappe.get_doc("Healthcare Practitioner", doc.practitioner)
	healthcare.check_employee_wise_availability(date, practitioner)
	return healthcare.get_available_slots(practitioner, date) + healthcare.get_availability_slots(
		practitioner, date, doc.appointment_type
	)


def availability(doc, lock=False, public=False):
	"""Use Healthcare's schedule/leave checks; do not change its public slot API."""
	date = getdate(doc.appointment_date)
	if date < getdate():
		frappe.throw(_("Appointment date cannot be in the past."))
	if frappe.db.get_value("Healthcare Practitioner", doc.practitioner, "status") != "Active":
		frappe.throw(_("The practitioner is not active."))
	duration = _duration(doc.appointment_type, lock=lock)
	groups = {}
	for group in _schedule_groups(doc, date, public):
		unit = group.get("service_unit") or ""
		groups.setdefault(unit, [])
		for window in group.get("avail_slot", []):
			# Full-day check-in queues are a different Healthcare workflow.
			if not window.get("maximum_appointments"):
				groups[unit].append(
					(_moment(date, window.get("from_time")), _moment(date, window.get("to_time")))
				)
	units = [unit for unit in groups if unit]
	busy = _busy_appointments(doc, units, lock=lock) + _legacy_holds(doc, units, lock=lock)
	department = frappe.db.get_value("Healthcare Practitioner", doc.practitioner, "department")
	scopes = [scope for scope in [doc.practitioner, department, *units] if scope]
	# Match Healthcare's final unavailability validator, including department and
	# room closures. A closure is an interval, not an appointment-type-sized slot.
	closures = frappe.get_all(
		"Practitioner Availability",
		filters={
			"type": "Unavailable",
			"docstatus": ["!=", 2],
			"scope": ["in", scopes],
			"start_date": ["<=", date],
			"end_date": [">=", date],
		},
		fields=["scope", "start_time", "end_time"],
	)
	result = []
	room_options = []
	for unit, intervals in groups.items():
		room = frappe.get_doc("Healthcare Service Unit", unit) if unit else None
		if room and (room.is_group or not room.allow_appointments):
			continue
		if room:
			if not public:
				room.check_permission("read")
			room_options.append(unit)
		if doc.service_unit and unit != doc.service_unit:
			continue
		blocked = []
		room_bookings = []
		for row in busy:
			interval = _interval(row)
			if row.practitioner == doc.practitioner or (doc.patient and row.patient == doc.patient):
				blocked.append(interval)
			elif unit and row.service_unit == unit:
				room_bookings.append(interval)
		for row in closures:
			if row.scope in [doc.practitioner, department, unit]:
				start, end = _moment(date, row.start_time), _moment(date, row.end_time)
				blocked.append(
					(start, end)
					if end > start
					else (_moment(date, "00:00"), _moment(date + datetime.timedelta(days=1), "00:00"))
				)
		capacity = cint(room.service_unit_capacity) if room and room.overlap_appointments else 1
		capacity = max(1, capacity)
		for start, end in _windows(intervals):
			midnight = _moment(date, "00:00")
			minutes = (start - midnight).total_seconds() / 60
			candidate = midnight + datetime.timedelta(
				minutes=math.ceil(minutes / STEP_MINUTES) * STEP_MINUTES
			)
			while candidate + datetime.timedelta(minutes=duration) <= end:
				finish = candidate + datetime.timedelta(minutes=duration)
				if (
					candidate > now_datetime()
					and not any(_overlaps(candidate, finish, interval) for interval in blocked)
					and sum(_overlaps(candidate, finish, interval) for interval in room_bookings) < capacity
				):
					result.append(
						{
							"time": candidate.strftime("%H:%M"),
							"end_time": finish.strftime("%H:%M"),
							"end_date": str(finish.date()),
							"service_unit": unit,
							"duration": duration,
						}
					)
				candidate += datetime.timedelta(minutes=STEP_MINUTES)
	result.sort(key=lambda row: (row["time"], row["service_unit"]))
	return {
		"slots": result,
		"service_units": sorted(room_options),
		"duration": duration,
		"department": department,
	}


@frappe.whitelist(methods=["GET"])
def slots(practitioner, date, appointment_type, patient=None, service_unit=None, appointment_name=None,
	legacy_booking=None):
	if frappe.session.user == "Guest":
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if appointment_name:
		doc = frappe.get_doc("Patient Appointment", appointment_name)
		doc.check_permission("write")
	else:
		frappe.has_permission("Patient Appointment", "create", throw=True)
		doc = frappe.new_doc("Patient Appointment")
	if legacy_booking and not appointment_name:
		from talya.online_booking import _booking

		legacy = _booking(legacy_booking)
		if legacy.booking_status == "Pending" and not legacy.linked_patient_appointment:
			doc.custom_talya_legacy_booking = legacy.name
	for doctype, name in [
		("Healthcare Practitioner", practitioner),
		("Appointment Type", appointment_type),
		("Patient", patient),
	]:
		if name:
			frappe.get_doc(doctype, name).check_permission("read")
	doc.update(
		{
			"practitioner": practitioner,
			"appointment_date": date,
			"appointment_type": appointment_type,
			"patient": patient,
			"service_unit": service_unit,
			"appointment_for": "Practitioner",
		}
	)
	return availability(doc)


def lock_resources(doc, old=None):
	for doctype, field in [
		("Patient", "patient"),
		("Healthcare Practitioner", "practitioner"),
		("Healthcare Service Unit", "service_unit"),
	]:
		values = {row.get(field) for row in [doc, old] if row and row.get(field)}
		for value in sorted(values):
			frappe.db.get_value(doctype, value, "name", for_update=True)


def validate_appointment(doc, method=None, recheck=False):
	"""Final check for new/rescheduled visits, serialized across doctor and room."""
	if doc.status == "Cancelled" or doc.docstatus == 2:
		return
	old = doc.get_doc_before_save()
	if old and not recheck and not any(
		_scheduling_value(doc, field) != _scheduling_value(old, field) for field in SCHEDULING_FIELDS
	):
		return
	if not (doc.appointment_date and doc.appointment_time and doc.appointment_type):
		return  # Healthcare supplies the ordinary mandatory-field feedback.
	lock_resources(doc, old)
	if doc.appointment_for != "Practitioner" or not doc.practitioner or doc.appointment_based_on_check_in:
		_check_other_booking_modes(doc)
		return
	result = availability(doc, lock=True, public=frappe.session.user == "Guest")
	chosen = next(
		(
			row
			for row in result["slots"]
			if get_time(row["time"]) == get_time(doc.appointment_time)
			and row["service_unit"] == (doc.service_unit or "")
		),
		None,
	)
	if not chosen:
		frappe.throw(_("The requested slot is no longer available. Please select another slot."))
	doc.duration = chosen["duration"]


def _check_other_booking_modes(doc):
	"""Keep Healthcare's queue/capacity rules and honor online holds in these modes."""
	units = [doc.service_unit] if doc.service_unit else []
	holds = [
		row for row in _busy_appointments(doc, units, lock=True)
		if row.custom_talya_confirmation_state == "Pending"
	]
	holds += _legacy_holds(doc, units, lock=True)
	start = _moment(doc.appointment_date, doc.appointment_time)
	minutes = flt(doc.duration) or flt(
		frappe.db.get_value("Appointment Type", doc.appointment_type, "default_duration")
	)
	if any(_overlaps(start, start + datetime.timedelta(minutes=minutes), _interval(row)) for row in holds):
		frappe.throw(_("The requested slot is no longer available. Please select another slot."))
