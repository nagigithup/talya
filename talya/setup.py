import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from talya.appointment_booking import install_fields as ensure_appointment_fields
from talya.branding import sync_website_branding
from talya.dental_chart import install_fields as ensure_dental_chart_fields

ROLE = "Talya Receptionist"


def ensure_role():
	if not frappe.db.exists("Role", ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1, "is_custom": 1}).insert(
			ignore_permissions=True
		)


def ensure_practitioner_fields():
	create_custom_fields(
		{
			"Healthcare Practitioner": [
				{
					"fieldname": "custom_show_on_talya_website",
					"label": "Show on Talya Website",
					"fieldtype": "Check",
					"default": "0",
					"insert_after": "show_in_portal",
				},
				{
					"fieldname": "custom_talya_display_name_en",
					"label": "Talya Display Name (English)",
					"fieldtype": "Data",
					"insert_after": "custom_show_on_talya_website",
				},
				{
					"fieldname": "custom_talya_display_name_ar",
					"label": "Talya Display Name (Arabic)",
					"fieldtype": "Data",
					"insert_after": "custom_talya_display_name_en",
				},
				{
					"fieldname": "custom_talya_specialty_en",
					"label": "Talya Specialty (English)",
					"fieldtype": "Data",
					"insert_after": "custom_talya_display_name_ar",
				},
				{
					"fieldname": "custom_talya_specialty_ar",
					"label": "Talya Specialty (Arabic)",
					"fieldtype": "Data",
					"insert_after": "custom_talya_specialty_en",
				},
				{
					"fieldname": "custom_talya_bio_en",
					"label": "Talya Biography (English)",
					"fieldtype": "Small Text",
					"insert_after": "custom_talya_specialty_ar",
				},
				{
					"fieldname": "custom_talya_bio_ar",
					"label": "Talya Biography (Arabic)",
					"fieldtype": "Small Text",
					"insert_after": "custom_talya_bio_en",
				},
				{
					"fieldname": "custom_talya_display_order",
					"label": "Talya Display Order",
					"fieldtype": "Int",
					"default": "0",
					"insert_after": "custom_talya_bio_ar",
				},
				{
					"fieldname": "custom_enable_talya_online_booking",
					"label": "Enable Talya Online Booking",
					"fieldtype": "Check",
					"default": "0",
					"insert_after": "custom_talya_display_order",
				},
			],
		},
		update=True,
	)


def after_install():
	sync_website_branding()
	ensure_role()
	ensure_practitioner_fields()
	ensure_reception_permissions()
	ensure_appointment_fields()
	ensure_dental_chart_fields()


def after_migrate():
	sync_website_branding()
	ensure_role()
	ensure_practitioner_fields()
	ensure_reception_permissions()
	ensure_appointment_fields()
	ensure_dental_chart_fields()
	backfill_booking_inquiries()
	if "whatsapp" in frappe.get_installed_apps():
		frappe.db.add_unique("WA Message", ["message_id"])


def backfill_booking_inquiries():
	if frappe.db.exists("DocType", "Talya Patient Inquiry"):
		from talya.inquiries import sync_booking

		for name in frappe.get_all("Talya Online Booking", pluck="name"):
			sync_booking(frappe.get_doc("Talya Online Booking", name), backfill_only=True)


def ensure_reception_permissions():
	from talya.permissions import ensure_reception_permissions as apply_permissions

	apply_permissions()


def apply_p0_local_configuration():
	"""Explicit local-only application; never touches official WhatsApp credentials."""
	if frappe.local.site != "talya.localhost":
		raise RuntimeError("P0 local configuration is restricted to talya.localhost")
	frappe.only_for("System Manager")
	settings = frappe.get_single("Talya Communication Settings")
	settings.country_calling_code = "971"
	settings.save()
	ensure_reception_permissions()
	frappe.db.commit()
	return {"country_calling_code": "971", "reception_permissions": "restricted"}
