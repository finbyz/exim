# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt

"""What was loaded into one export container, with the loading checklist.

On submit the matching container row of the Export Shipment gets the boxes, net and gross weight
and a reference to this sheet (the row is added when the container is not on the shipment yet).
On cancel the row's figures and reference are cleared again.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, get_datetime, time_diff_in_seconds

FARMER_GROUP = "Farmer"


class ContainerLoadingSheet(Document):
	def validate(self):
		self.set_shipment_details()
		self.validate_items_in_shipment()
		self.validate_sales_order()
		self.validate_duplicate()
		self.set_checklist_from_template()
		self.calculate_totals()
		self.set_total_loading_time()

	def before_submit(self):
		self.validate_checklist_answered()

	def on_submit(self):
		self.update_export_shipment()

	def on_cancel(self):
		self.update_export_shipment(cancel=True)

	# ------------------------------------------------------------------ validate

	def set_shipment_details(self):
		"""Customer and company always follow the shipment; Sales Order, transporter and the
		container's type and seal fill in from it when left empty."""
		shipment = frappe.db.get_value(
			"Export Shipment",
			self.export_shipment,
			["customer", "company", "sales_order", "transporter"],
			as_dict=True,
		)
		if not shipment:
			return
		self.customer = shipment.customer
		self.company = shipment.company
		self.sales_order = self.sales_order or shipment.sales_order
		self.transporter = self.transporter or shipment.transporter

		row = self.get_shipment_container_row()
		if row:
			self.container_type = self.container_type or row.container_type
			self.seal_no = self.seal_no or row.seal_no

	def get_shipment_container_row(self):
		if not (self.export_shipment and self.container):
			return None
		rows = frappe.get_all(
			"Export Shipment Container",
			filters={"parent": self.export_shipment, "parenttype": "Export Shipment", "container": self.container},
			fields=["name", "container_type", "seal_no"],
			order_by="idx",
			limit=1,
		)
		return rows[0] if rows else None

	def validate_items_in_shipment(self):
		"""When the Export Shipment has an Items table, the sheet may only load those items (the shipment
		rejects container rows with other items, so submitting would fail there with a less clear message)."""
		allowed = get_shipment_item_codes(self.export_shipment)
		if not allowed:
			return
		errors = [
			_("Row #{0}: Item {1} is not in the Items table of Export Shipment {2}.").format(
				row.idx, frappe.bold(row.item_code), frappe.bold(self.export_shipment)
			)
			for row in self.items
			if row.item_code and row.item_code not in allowed
		]
		if errors:
			errors.append(_("Use one of: {0}, or add the item to the Export Shipment first.").format(", ".join(sorted(allowed))))
			frappe.throw("<br>".join(errors), title=_("Item not on the Export Shipment"))

	def validate_sales_order(self):
		if not self.sales_order or not self.customer:
			return
		so_customer = frappe.db.get_value("Sales Order", self.sales_order, "customer")
		if so_customer and so_customer != self.customer:
			frappe.throw(
				_("Sales Order {0} is for customer {1}, but Export Shipment {2} is for {3}.").format(
					frappe.bold(self.sales_order), so_customer, frappe.bold(self.export_shipment), self.customer
				)
			)

	def validate_duplicate(self):
		existing = frappe.db.get_value(
			"Container Loading Sheet",
			{
				"export_shipment": self.export_shipment,
				"container": self.container,
				"docstatus": 1,
				"name": ("!=", self.name),
			},
		)
		if existing:
			frappe.throw(
				_("Container {0} of Export Shipment {1} already has a submitted Loading Sheet {2}.").format(
					frappe.bold(self.container), frappe.bold(self.export_shipment), frappe.bold(existing)
				)
			)

	def set_checklist_from_template(self):
		"""A sheet saved without checklist rows gets the points of its template (or the default one)."""
		if self.get("checklist"):
			return
		self.checklist_template = self.checklist_template or get_default_template()
		for point in get_checklist_points(self.checklist_template) if self.checklist_template else []:
			self.append("checklist", {"checklist_point": point})

	def calculate_totals(self):
		total_boxes = total_net = total_gross = 0.0
		check_farmer = frappe.db.exists("Supplier Group", FARMER_GROUP)
		for row in self.items:
			if row.farmer and check_farmer:
				group = frappe.db.get_value("Supplier", row.farmer, "supplier_group")
				if group != FARMER_GROUP:
					frappe.throw(
						_("Row #{0}: {1} is not a Farmer (Supplier Group {2}).").format(
							row.idx, frappe.bold(row.farmer), group or "-"
						)
					)
			row.total_weight = flt(cint(row.no_of_boxes) * flt(row.box_weight), 3)
			row.gross_weight = flt(cint(row.no_of_boxes) * flt(row.gross_box_weight), 3)
			total_boxes += cint(row.no_of_boxes)
			total_net += row.total_weight
			total_gross += row.gross_weight
		self.total_boxes = cint(total_boxes)
		self.total_net_weight = flt(total_net, 3)
		self.total_gross_weight = flt(total_gross, 3)

	def set_total_loading_time(self):
		self.total_loading_time = None
		if not (self.loading_start_time and self.loading_end_time):
			return
		seconds = time_diff_in_seconds(get_datetime(self.loading_end_time), get_datetime(self.loading_start_time))
		if seconds < 0:
			frappe.throw(_("Loading End Time cannot be before Loading Start Time."))
		hours, minutes = divmod(int(seconds) // 60, 60)
		self.total_loading_time = _("{0} hr {1} min").format(hours, minutes)

	def validate_checklist_answered(self):
		missing = [str(row.idx) for row in self.get("checklist") or [] if not row.status]
		if missing:
			frappe.throw(
				_("Answer Yes or No for every checklist point before submitting (rows {0}).").format(", ".join(missing)),
				title=_("Loading Checklist incomplete"),
			)

	# ------------------------------------------------------------------ export shipment

	def update_export_shipment(self, cancel=False):
		"""Write the loaded boxes and weights onto the shipment's row for this container. The shipment is
		saved by the system (the person submitting the sheet may not edit shipments)."""
		shipment = frappe.get_doc("Export Shipment", self.export_shipment)

		if cancel:
			rows = [row for row in shipment.containers if row.get("loading_sheet") == self.name]
			if not rows:
				return
			for row in rows:
				row.loading_sheet = None
				row.boxes = row.net_weight = row.gross_weight = 0
		else:
			row = next((r for r in shipment.containers if r.container == self.container), None)
			if not row:
				row = shipment.append("containers", {"container": self.container})
			row.loading_sheet = self.name
			row.boxes = self.total_boxes
			row.net_weight = self.total_net_weight
			row.gross_weight = self.total_gross_weight
			row.container_type = row.container_type or self.container_type
			row.seal_no = row.seal_no or self.seal_no
			packings = {d.packing for d in self.items if d.packing}
			if len(packings) == 1 and not row.get("packing"):
				row.packing = packings.pop()
				row.brand, row.packing_type, row.box_weight = frappe.db.get_value(
					"Packing Master", row.packing, ["brand", "packing_type", "box_weight"]
				)
			items = {d.item_code for d in self.items if d.item_code}
			if len(items) == 1 and not row.item_code:
				row.item_code = items.pop()
				row.item_name = frappe.db.get_value("Item", row.item_code, "item_name")

		shipment.flags.ignore_permissions = True
		shipment.save()
		frappe.msgprint(
			_("Export Shipment {0} container {1} {2}.").format(
				frappe.get_desk_link("Export Shipment", shipment.name),
				frappe.bold(self.container),
				_("cleared") if cancel else _("updated"),
			),
			alert=True,
		)


def get_shipment_item_codes(export_shipment):
	if not export_shipment:
		return set()
	return set(
		frappe.get_all(
			"Export Shipment Item",
			filters={"parent": export_shipment, "parenttype": "Export Shipment", "item_code": ("is", "set")},
			pluck="item_code",
		)
	)


def get_default_template():
	return frappe.db.get_value("Loading Checklist Template", {"is_default": 1}, "name")


def get_checklist_points(template):
	return frappe.get_all(
		"Loading Checklist Template Item",
		filters={"parent": template, "parenttype": "Loading Checklist Template"},
		pluck="checklist_point",
		order_by="idx",
	)


@frappe.whitelist()
def get_checklist(template=None):
	"""Checklist points for the form: the given template, else the default one."""
	frappe.has_permission("Container Loading Sheet", "read", throw=True)
	template = template or get_default_template()
	return {"template": template, "points": get_checklist_points(template) if template else []}


@frappe.whitelist()
def get_shipment_items(export_shipment):
	"""Item codes of the Export Shipment's Items table, for the Item filter on the sheet rows."""
	frappe.has_permission("Export Shipment", "read", doc=export_shipment, throw=True)
	return sorted(get_shipment_item_codes(export_shipment))


@frappe.whitelist()
def get_shipment_containers(export_shipment):
	"""Container rows of an Export Shipment, for the Container Number filter and defaults."""
	frappe.has_permission("Export Shipment", "read", doc=export_shipment, throw=True)
	return frappe.get_all(
		"Export Shipment Container",
		filters={"parent": export_shipment, "parenttype": "Export Shipment"},
		fields=["container", "container_type", "seal_no", "loading_sheet"],
		order_by="idx",
	)
