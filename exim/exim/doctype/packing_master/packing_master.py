# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt


class PackingMaster(Document):
	def validate(self):
		if self.item and not self.item_group:
			self.item_group = frappe.db.get_value("Item", self.item, "item_group")
		self.validate_weights()
		self.validate_container_capacity()

	def validate_weights(self):
		if flt(self.net_weight_per_box) <= 0:
			frappe.throw(_("Net Weight per Box must be more than 0."))
		gross = flt(self.gross_box_weight)
		if gross and gross < flt(self.net_weight_per_box):
			frappe.throw(_("Gross Weight per Box cannot be less than the Net Weight per Box."))

	def validate_container_capacity(self):
		"""One row per container type: boxes per pallet x pallets per container (or the total entered
		directly for loose packing, which has no pallets), with the net weights worked out from them."""
		net = flt(self.net_weight_per_box)
		before = self.get_doc_before_save()
		known_types = {r.container_type for r in before.get("container_capacity") or []} if before else set()
		seen = set()

		for row in self.get("container_capacity") or []:
			if not row.container_type:
				continue
			if row.container_type in seen:
				frappe.throw(
					_("Row #{0}: Container Type {1} is already in the table.").format(row.idx, frappe.bold(row.container_type))
				)
			seen.add(row.container_type)

			if row.container_type not in known_types and frappe.db.get_value("Container Type", row.container_type, "disabled"):
				frappe.throw(
					_("Row #{0}: Container Type {1} is disabled.").format(row.idx, frappe.bold(row.container_type))
				)

			boxes_per_pallet = cint(row.boxes_per_pallet)
			pallets = cint(row.pallets_per_container)
			if boxes_per_pallet < 0 or pallets < 0 or cint(row.total_boxes) < 0:
				frappe.throw(_("Row #{0}: boxes and pallets cannot be negative.").format(row.idx))

			if boxes_per_pallet > 0:
				if pallets <= 0:
					frappe.throw(_("Row #{0}: Pallets per Container is required.").format(row.idx))
				row.total_boxes = boxes_per_pallet * pallets
			else:
				# loose: no pallets, the total is entered
				row.pallets_per_container = 0
				if cint(row.total_boxes) <= 0:
					frappe.throw(
						_("Row #{0}: Enter the Total Boxes for loose packing (Boxes per Pallet is 0).").format(row.idx)
					)

			row.net_weight_per_pallet = flt(boxes_per_pallet * net, 3)
			row.net_weight_per_container = flt(cint(row.total_boxes) * net, 3)
