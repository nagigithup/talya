from pathlib import PurePosixPath
from urllib.parse import quote
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, get_system_timezone, now_datetime

DOCTYPE = "Talya Website Announcement"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}


def public_images(paths):
	paths = {
		path
		for path in paths
		if path
		and path.startswith("/files/")
		and "/" not in path[len("/files/") :]
		and "\\" not in path
		and PurePosixPath(path).suffix.lower() in IMAGE_EXTENSIONS
	}
	if not paths:
		return set()
	return set(
		frappe.get_all("File", filters={"file_url": ("in", sorted(paths)), "is_private": 0}, pluck="file_url")
	)


class TalyaWebsiteAnnouncement(Document):
	def validate(self):
		self.caption_ar = (self.caption_ar or "").strip()
		self.caption_en = (self.caption_en or "").strip()
		if not (self.caption_ar or self.caption_en):
			frappe.throw(_("Enter the announcement caption in Arabic or English."))
		if max(len(self.caption_ar), len(self.caption_en)) > 120:
			frappe.throw(_("Keep each announcement caption to 120 characters or fewer."))
		self.starts_at = self.starts_at or now_datetime()
		if self.ends_at and get_datetime(self.ends_at) <= get_datetime(self.starts_at):
			frappe.throw(_("The announcement end must be after its start."))
		if self.image and self.image not in public_images([self.image]):
			frappe.throw(_("Attach a public image uploaded to this site."))


def active_announcements():
	now = now_datetime()
	rows = frappe.get_all(
		DOCTYPE,
		filters={"enabled": 1, "starts_at": ("<=", now), "ends_at": (">", now)},
		fields=["name", "image", "caption_ar", "caption_en", "ends_at"],
		order_by="display_order asc, creation desc, name asc",
	)
	if not rows:
		return []
	images = public_images(row.image for row in rows)
	site_timezone = ZoneInfo(get_system_timezone())
	return [
		{
			"id": f"announcement-{row.name}",
			"image": quote(row.image, safe="/"),
			"ar": [row.caption_ar or row.caption_en],
			"en": [row.caption_en or row.caption_ar],
			"expires_at": int(get_datetime(row.ends_at).replace(tzinfo=site_timezone).timestamp() * 1000),
		}
		for row in rows
		if row.image in images and (row.caption_ar or row.caption_en)
	]
