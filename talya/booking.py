"""Rules for selecting a practitioner on the Talya website."""

import frappe
from frappe import _


def validate_public_practitioner(name, department=None, lock=False):
	if not name:
		frappe.throw(_("The selected practitioner is not available for public booking."))
	values = frappe.db.get_value(
		"Healthcare Practitioner",
		name,
		[
			"name",
			"department",
			"status",
			"custom_show_on_talya_website",
			"custom_enable_talya_online_booking",
		],
		as_dict=True,
		for_update=lock,
	)
	if not values or values.status != "Active" or not values.custom_show_on_talya_website:
		frappe.throw(_("The selected practitioner is not available for public booking."))
	if not values.custom_enable_talya_online_booking:
		frappe.throw(_("Online booking is not enabled for the selected practitioner."))
	if department and values.department != department:
		frappe.throw(_("The selected practitioner does not belong to this department."))
	return values
