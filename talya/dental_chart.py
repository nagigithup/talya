"""Encounter-scoped access to Talya's private dental chart records."""

import re

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import get_datetime

ROLE = "Talya Dental Practitioner"
DOCTYPE = "Talya Dental Chart Entry"
ENCOUNTER = "Patient Encounter"
SURFACES = ("Mesial", "Distal", "Buccal", "Labial", "Lingual", "Palatal", "Occlusal", "Incisal")
STATUSES = ("Existing Finding", "Planned", "Completed")
FDI = re.compile(r"(?:[1-4][1-8]|[5-8][1-5])")
ENTRY_FIELDS = (
	"name",
	"encounter",
	"tooth_code",
	"surface",
	"finding_or_procedure",
	"status",
	"notes",
	"modified",
)


def install_fields():
	if not frappe.db.exists("Role", ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)
	create_custom_fields(
		{
			ENCOUNTER: [
				{
					"fieldname": "custom_talya_dental_tab",
					"label": "Dental Chart",
					"fieldtype": "Tab Break",
					"insert_after": "clinical_notes",
					"hidden": 1,
					"print_hide": 1,
				},
				{
					"fieldname": "custom_talya_dental_chart",
					"fieldtype": "HTML",
					"insert_after": "custom_talya_dental_tab",
					"hidden": 1,
					"print_hide": 1,
				},
			]
		},
		update=True,
	)


def _encounter(name, *, for_update=False):
	user = frappe.session.user
	if ROLE not in frappe.get_roles(user):
		return None
	# Check access before acquiring a write lock. A linked record and the explicit
	# dental role are independent of the existing Healthcare permission rules.
	try:
		doc = frappe.get_doc(ENCOUNTER, name)
		if not _assigned_dentist(doc, user):
			return None
		if for_update:
			doc = frappe.get_doc(ENCOUNTER, name, for_update=True)
			if not _assigned_dentist(doc, user):
				return None
	except frappe.DoesNotExistError:
		return None
	return doc


def _assigned_dentist(doc, user):
	return (
		frappe.has_permission(ENCOUNTER, "read", doc=doc)
		and doc.patient
		and frappe.has_permission("Patient", "read", doc=doc.patient)
		and doc.practitioner
		and frappe.db.exists(
			"Healthcare Practitioner", {"name": doc.practitioner, "user_id": user, "status": "Active"}
		)
	)


def _require_encounter(name, *, write=False):
	doc = _encounter(name, for_update=write)
	if not doc or (write and not _can_write(doc)):
		frappe.throw(_("You do not have permission to access this dental chart."), frappe.PermissionError)
	return doc


def _can_write(doc):
	return doc.docstatus.is_draft() and frappe.has_permission(ENCOUNTER, "write", doc=doc)


def _tooth(value):
	if not FDI.fullmatch(value):
		frappe.throw(_("Enter a valid FDI tooth code."))
	return value


def _entries(doc, tooth_code=None, *, fields=ENTRY_FIELDS):
	filters = {"encounter": doc.name, "patient": doc.patient, "practitioner": doc.practitioner}
	if tooth_code is not None:
		filters["tooth_code"] = tooth_code
	return frappe.get_all(DOCTYPE, filters=filters, fields=fields, order_by="creation asc, name asc")


def _review_enabled(doc):
	# Failure of the optional review must not interrupt chart viewing and editing.
	try:
		from talya.riayati_dental import review_facility

		return bool(review_facility(doc))
	except Exception:
		return False


def _visit_time(doc):
	return doc.encounter_date, doc.encounter_time


def _history(doc, tooth_code):
	rows = frappe.get_all(
		DOCTYPE,
		filters={"patient": doc.patient, "encounter": ("!=", doc.name), "tooth_code": tooth_code},
		fields=(*ENTRY_FIELDS, "practitioner"),
		order_by="creation desc, name desc",
	)
	visits = {}
	history = []
	for row in rows:
		if row.encounter not in visits:
			prior = frappe.get_doc(ENCOUNTER, row.encounter)
			visits[row.encounter] = (
				prior
				if (
					prior.patient == doc.patient
					and not prior.docstatus.is_cancelled()
					and _visit_time(prior) < _visit_time(doc)
					and frappe.has_permission(ENCOUNTER, "read", doc=prior)
				)
				else None
			)
		prior = visits[row.encounter]
		if prior and prior.practitioner == row.practitioner:
			history.append(
				{
					**row,
					"encounter_date": prior.encounter_date,
					"encounter_time": prior.encounter_time,
					"practitioner_name": prior.practitioner_name or row.practitioner,
				}
			)
	return sorted(history, key=lambda row: (row["encounter_date"], row["encounter_time"]), reverse=True)


@frappe.whitelist(methods=["GET"])
def get_chart_context(encounter: str):
	doc = _encounter(encounter)
	if not doc:
		return {"allowed": False}
	return {
		"allowed": True,
		"riayati_review": _review_enabled(doc),
		"editable": _can_write(doc),
		"charted_teeth": sorted(
			code
			for code in frappe.get_all(
				DOCTYPE,
				filters={"encounter": doc.name, "patient": doc.patient, "practitioner": doc.practitioner},
				pluck="tooth_code",
				distinct=True,
			)
			if code and FDI.fullmatch(code)
		),
	}


@frappe.whitelist(methods=["GET"])
def get_tooth(encounter: str, tooth_code: str):
	doc = _require_encounter(encounter)
	tooth_code = _tooth(tooth_code)
	fields = ENTRY_FIELDS
	if _review_enabled(doc):
		fields = (*fields, "finding_key", "procedure_key")
	return {
		"current": _entries(doc, tooth_code, fields=fields),
		"history": _history(doc, tooth_code),
		"editable": _can_write(doc),
	}


@frappe.whitelist(methods=["POST"])
def save_entry(
	encounter: str,
	tooth_code: str,
	finding_or_procedure: str,
	status: str,
	surface: str = "",
	notes: str = "",
	entry: str | None = None,
	modified: str | None = None,
	request_id: str | None = None,
	finding_key: str | None = None,
	procedure_key: str | None = None,
):
	doc = _require_encounter(encounter, write=True)
	tooth_code = _tooth(tooth_code)
	values = {
		"finding_or_procedure": finding_or_procedure.strip(),
		"status": status,
		"surface": surface,
		"notes": notes.strip(),
	}
	# Existing clients omit these arguments. Preserve any keys they cannot see.
	if finding_key is not None or procedure_key is not None:
		if not _review_enabled(doc):
			frappe.throw(_("You do not have permission to edit dental coding keys."), frappe.PermissionError)
		for key, value in (("finding_key", finding_key), ("procedure_key", procedure_key)):
			if value is not None:
				value = value.strip()
				if value and not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", value):
					frappe.throw(
						_("Use a local coding key with letters, digits, dots, underscores or hyphens.")
					)
				values[key] = value
	if not values["finding_or_procedure"] or len(values["finding_or_procedure"]) > 140:
		frappe.throw(_("Enter a finding or procedure of up to 140 characters."))
	if status not in STATUSES or (surface and surface not in SURFACES):
		frappe.throw(_("Select a valid dental status and surface."))
	if len(values["notes"]) > 4000:
		frappe.throw(_("Enter notes of up to 4000 characters."))
	anchors = {
		"encounter": doc.name,
		"patient": doc.patient,
		"practitioner": doc.practitioner,
		"tooth_code": tooth_code,
	}
	if entry:
		row = _owned_entry(entry, anchors)
		if not modified or get_datetime(modified) != get_datetime(row.modified):
			frappe.throw(
				_("This dental entry changed. Reload it before editing."), frappe.TimestampMismatchError
			)
		row.update(values)
		row.save(ignore_permissions=True)
	else:
		if not request_id or not re.fullmatch(r"[0-9a-f]{32}", request_id):
			frappe.throw(_("Reload the dental chart before adding an entry."))
		if frappe.db.exists(DOCTYPE, request_id):
			row = _owned_entry(request_id, anchors)
			if any((row.get(key) or "") != value for key, value in values.items()):
				frappe.throw(
					_("This dental entry changed. Reload it before editing."), frappe.TimestampMismatchError
				)
		else:
			row = frappe.get_doc({"doctype": DOCTYPE, **anchors, **values})
			row.insert(ignore_permissions=True, set_name=request_id)
	return {field: row.get(field) for field in ENTRY_FIELDS}


def _owned_entry(name, anchors):
	# Scope lookup even for a guessed name, so another encounter's entry cannot be edited or disclosed.
	if not frappe.db.exists(DOCTYPE, {"name": name, **anchors}):
		frappe.throw(_("You do not have permission to access this dental chart."), frappe.PermissionError)
	return frappe.get_doc(DOCTYPE, name, for_update=True)


def preserve_encounter_identity(doc, method=None):
	if (
		not doc.is_new()
		and (doc.has_value_changed("patient") or doc.has_value_changed("practitioner"))
		and frappe.db.exists(DOCTYPE, {"encounter": doc.name})
	):
		frappe.throw(_("Patient and practitioner cannot change after dental chart entries are recorded."))
