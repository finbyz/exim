# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class PackingMaster(Document):
	def validate(self):
		if self.item and not self.item_group:
			self.item_group = frappe.db.get_value("Item", self.item, "item_group")
		# net weight defaults to the nominal box weight (e.g. a 4.5 kg box)
		if not flt(self.net_weight_per_box):
			self.net_weight_per_box = self.box_weight
		gross = flt(self.gross_box_weight)
		if gross and gross < max(flt(self.box_weight), flt(self.net_weight_per_box)):
			frappe.throw(_("Gross Weight per Box cannot be less than the Box Weight or the Net Weight per Box."))
