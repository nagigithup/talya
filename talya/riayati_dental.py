"""Optional local integration. Chart access is always decided by Talya first."""

import frappe

from talya import dental_chart as chart

PROVIDER = "talya.riayati_dental.events"


def review_facility(doc, requested=None):
	"""Resolve the authorized facility of an already authorized chart encounter."""
	if (
		doc.docstatus == 2
		or "riayati_integration" not in frappe.get_installed_apps()
		or frappe.get_hooks("riayati_dental_adapter") != [PROVIDER]
		or not all(frappe.get_meta(chart.DOCTYPE).has_field(key) for key in ("finding_key", "procedure_key"))
	):
		return None
	# Imported only on sites with the consumer installed. Older consumers lack
	# the encounter preview and the explicit numbering-mapping check.
	from riayati_integration import readiness

	resolver = getattr(readiness, "dental_facility", None)
	return resolver(doc, requested) if resolver else None


def events(*, facility, encounter):
	"""Internal hook only. Return None on denied/unavailable access, [] for an empty chart."""
	if not isinstance(facility, str) or not facility or not isinstance(encounter, str) or not encounter:
		return None
	doc = chart._encounter(encounter)
	if not doc or review_facility(doc, facility) != facility:
		return None

	# The private DocType has no direct Desk permissions. Use the chart's own
	# current-visit projection after both gates. Never read history or narrative.
	rows = chart._entries(doc, fields=("tooth_code", "surface", "status", "finding_key", "procedure_key"))
	result = []
	for row in rows:
		tooth = row.tooth_code or ""
		dentition = None
		if chart.FDI.fullmatch(tooth):
			dentition = "Permanent" if tooth[0] in "1234" else "Primary"
		result.append(
			{
				"patient": doc.patient,
				"encounter": doc.name,
				"practitioner": doc.practitioner,
				"facility": facility,
				"tooth": tooth,
				"dentition": dentition,
				"numbering_system": "FDI",
				"source_numbering_system": "FDI",
				"numbering_target": "UNS",
				"surface": row.surface or None,
				"status": row.status,
				"finding": row.finding_key or None,
				"procedure": row.procedure_key or None,
				"procedure_system": "CDT",
			}
		)
	return result


@frappe.whitelist(methods=["POST"])
def encounter_readiness(encounter: str):
	"""Re-authorize on click. No facility, patient or practitioner is accepted from Desk."""
	doc = chart._require_encounter(encounter)
	facility = review_facility(doc)
	if not facility:
		frappe.throw(frappe._("Riayati review is unavailable for this encounter."), frappe.PermissionError)

	from riayati_integration.readiness import encounter_review

	return encounter_review(facility, doc.name)
