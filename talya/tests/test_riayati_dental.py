"""Optional adapter regression checks. No consumer installation is required."""

import unittest
from unittest.mock import patch

import frappe

from talya import dental_chart as chart
from talya import riayati_dental as adapter


class TestDentalAdapter(unittest.TestCase):
	def setUp(self):
		self.visit = frappe._dict(name="Visit", patient="Patient", practitioner="Practitioner", docstatus=0)

	def test_unavailable_consumer(self):
		with patch.object(frappe, "get_installed_apps", return_value=["talya"]):
			self.assertIsNone(adapter.review_facility(self.visit))
			self.assertFalse(chart._review_enabled(self.visit))

	def test_denied_chart_or_facility_never_reads_entries(self):
		with (
			patch.object(chart, "_encounter", return_value=None) as encounter,
			patch.object(adapter, "review_facility", return_value=None) as facility,
			patch.object(chart, "_entries") as entries,
		):
			self.assertIsNone(adapter.events(facility="Clinic", encounter=self.visit.name))
			facility.assert_not_called()
			encounter.return_value = self.visit
			self.assertIsNone(adapter.events(facility="Clinic", encounter=self.visit.name))
			entries.assert_not_called()

	def test_current_visit_only(self):
		with (
			patch.object(chart, "_encounter", return_value=self.visit),
			patch.object(adapter, "review_facility", return_value="Clinic"),
			patch.object(chart, "_entries", return_value=[]) as entries,
		):
			self.assertEqual(adapter.events(facility="Clinic", encounter=self.visit.name), [])
			entries.return_value = [
				frappe._dict(tooth_code=tooth, status="Completed", procedure_key="DEMO", notes="Private")
				for tooth in ("11", "85", "59", None)
			]
			rows = adapter.events(facility="Clinic", encounter=self.visit.name)
			self.assertEqual([r["tooth"] for r in rows], ["11", "85", "59", ""])
			self.assertEqual([r["dentition"] for r in rows], ["Permanent", "Primary", None, None])
			for row in rows:
				self.assertEqual(row["encounter"], self.visit.name)
				self.assertEqual(row["procedure"], "DEMO")
				self.assertEqual(row["numbering_system"], "FDI")
				self.assertEqual(row["numbering_target"], "UNS")
				self.assertNotIn("notes", row)
				self.assertNotIn("finding_or_procedure", row)

	def test_invalid_markers_do_not_hide_the_chart(self):
		with (
			patch.object(chart, "_encounter", return_value=self.visit),
			patch.object(chart, "_can_write", return_value=False),
			patch.object(chart, "_review_enabled", return_value=False),
			patch.object(frappe, "get_all", return_value=["85", None, "59", "", "12"]),
		):
			self.assertEqual(chart.get_chart_context(self.visit.name)["charted_teeth"], ["12", "85"])
