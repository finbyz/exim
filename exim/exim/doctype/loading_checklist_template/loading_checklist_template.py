# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class LoadingChecklistTemplate(Document):
	def on_update(self):
		# only one default template: the one loaded on new Container Loading Sheets
		if self.is_default:
			frappe.db.set_value(
				"Loading Checklist Template",
				{"is_default": 1, "name": ("!=", self.name)},
				"is_default",
				0,
			)
