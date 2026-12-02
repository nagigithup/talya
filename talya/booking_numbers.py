from zoneinfo import ZoneInfo

import frappe
from frappe.utils import get_datetime, get_system_timezone


def dubai_creation_date(creation):
	timestamp = get_datetime(creation)
	if timestamp.tzinfo is None:
		timestamp = timestamp.replace(tzinfo=ZoneInfo(get_system_timezone()))
	return timestamp.astimezone(ZoneInfo("Asia/Dubai")).date()


def _next_number(key, digits):
	# An atomic upsert also serializes concurrent inserts of a new series.
	# The row stays locked until the document transaction finishes.
	frappe.db.multisql(
		{
			"mariadb": """
				insert into `tabSeries` (`name`, `current`) values (%s, 1)
				on duplicate key update `current` = coalesce(`current`, 0) + 1
			""",
			"postgres": """
				insert into "tabSeries" ("name", "current") values (%s, 1)
				on conflict ("name") do update set "current" = coalesce("tabSeries"."current", 0) + 1
			""",
		},
		(key,),
	)
	series = frappe.qb.DocType("Series")
	[(current,)] = frappe.qb.from_(series).select(series.current).where(series.name == key).run()
	return f"{current:0{digits}d}"


def appointment_name(date):
	number = _next_number(f"Talya-Patient-Appointment-{date:%Y}", 5)
	return f"{number}.PA-{date:%y}"


def inquiry_name(date):
	number = _next_number(f"Talya-Patient-Inquiry-{date:%Y}", 5)
	return f"PI.{date:%y}.{number}"


def website_booking_number(date):
	number = _next_number(f"Talya-Website-Booking-{date:%Y-%m-%d}", 4)
	return f"PA-{date:%y-%m-%d}.{number}"
