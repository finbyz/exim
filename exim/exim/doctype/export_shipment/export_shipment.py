# Copyright (c) 2026, FinByz Tech Pvt Ltd and contributors
# For license information, please see license.txt

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import flt, getdate, today


# latest milestone first
STATUS_BY_DATE = (
	("delivered_on", "Delivered"),
	("arrived_on", "Arrived"),
	("shipped_on", "Shipped"),
	("loading_date", "Loading"),
)


class ExportShipment(Document):
	def before_insert(self):
		self.set_shipment_no()

	def validate(self):
		self.set_shipment_no()
		self.set_defaults()
		self.validate_sales_order_items()
		self.set_notify_party_address()
		self.validate_dates()
		self.set_status()
		self.validate_sales_invoices()
		self.validate_container_items()
		self.validate_container_reuse()
		self.set_packing_weights()
		self.set_container_summary()
		self.set_item_weights()
		self.validate_shipping_documents()
		self.calculate_item_totals()
		self.calculate_charge_totals()
		self.calculate_final_costing()

	def on_update(self):
		if not self.shipment_no and self.name and not self.name.startswith("new-"):
			self.db_set("shipment_no", self.name, update_modified=False)
		self.update_sales_order_shipped_qty()

	def on_trash(self):
		self.update_sales_order_shipped_qty(deleted=True)

	def update_sales_order_shipped_qty(self, deleted=False):
		"""Export Shipped Qty on the order lines of this shipment, including lines removed by this save."""
		so_items = {row.sales_order_item for row in self.get("items") or [] if row.sales_order_item}
		before = self.get_doc_before_save()
		if before:
			so_items |= {row.sales_order_item for row in before.get("items") or [] if row.sales_order_item}
		if not so_items:
			return
		shipped = get_shipped_qty(list(so_items), exclude_shipment=self.name if deleted else None)
		if not frappe.get_meta("Sales Order Item").has_field("export_shipped_qty"):
			return
		for so_item in so_items:
			frappe.db.set_value(
				"Sales Order Item", so_item, "export_shipped_qty", flt(shipped.get(so_item)), update_modified=False
			)

	def set_shipment_no(self):
		if not self.shipment_no and self.name and not self.name.startswith("new-"):
			self.shipment_no = self.name

	def set_defaults(self):
		self.set_sales_order_header()
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		# customer can be fetched from the Sales Order after customer_name was processed
		self.customer_name = frappe.db.get_value("Customer", self.customer, "customer_name") if self.customer else None
		if not self.currency and self.company:
			self.currency = frappe.get_cached_value("Company", self.company, "default_currency")
		if self.currency and self.company:
			if self.currency == frappe.get_cached_value("Company", self.company, "default_currency"):
				self.exchange_rate = 1
			elif flt(self.exchange_rate) <= 0:
				frappe.throw(_("Enter the Exchange Rate for {0}.").format(self.currency))

	def set_sales_order_header(self):
		"""Customer, company, currency and exchange rate come from the Sales Order on the server too,
		so a shipment made through the API or an import is valued in the order's currency."""
		if not self.sales_order:
			return
		so = frappe.db.get_value(
			"Sales Order",
			self.sales_order,
			["customer", "company", "currency", "conversion_rate", "docstatus"],
			as_dict=True,
		)
		if not so:
			return
		if so.docstatus != 1:
			frappe.throw(_("Sales Order {0} is not submitted.").format(frappe.bold(self.sales_order)))

		if self.is_new() and self.currency != so.currency and self.currency == frappe.defaults.get_global_default(
			"currency"
		):
			# a new document gets the system default currency before validate; the order decides
			self.currency = None
		for field, so_field in (("customer", "customer"), ("company", "company"), ("currency", "currency")):
			if not self.get(field):
				self.set(field, so.get(so_field))
			elif self.get(field) != so.get(so_field):
				frappe.throw(
					_("{0} {1} does not match Sales Order {2}, which has {3}.").format(
						_(self.meta.get_label(field)),
						frappe.bold(self.get(field)),
						frappe.bold(self.sales_order),
						frappe.bold(so.get(so_field)),
					),
					title=_("Sales Order Mismatch"),
				)
		if flt(self.exchange_rate) <= 0 or (flt(self.exchange_rate) == 1 and flt(so.conversion_rate) != 1):
			self.exchange_rate = so.conversion_rate

	def validate_sales_order_items(self):
		"""Item rows against the Sales Order: same customer, currency, company, item and rate, and no
		more than the qty still to ship. Rows without an order line are linked to the header Sales
		Order by item code, and an item that is not on that order is rejected."""
		rows = self.get("items") or []
		so_names = {row.sales_order for row in rows if row.sales_order}
		if self.sales_order:
			so_names.add(self.sales_order)
		if not so_names:
			return

		orders = {
			d.name: d
			for d in frappe.get_all(
				"Sales Order",
				filters={"name": ("in", list(so_names))},
				fields=["name", "customer", "company", "currency", "docstatus", "status"],
			)
		}
		so_items = {
			d.name: d
			for d in frappe.get_all(
				"Sales Order Item",
				filters={"parent": ("in", list(so_names)), "parenttype": "Sales Order"},
				fields=["name", "parent", "item_code", "qty", "rate", "uom", "idx"],
				order_by="idx",
			)
		}

		errors = []
		for row in rows:
			if not row.item_code:
				continue
			if not row.sales_order_item:
				so = row.sales_order or self.sales_order
				match = next(
					(d for d in so_items.values() if d.parent == so and d.item_code == row.item_code),
					None,
				)
				if not match:
					errors.append(
						_("Row #{0}: Item {1} is not on Sales Order {2}.").format(
							row.idx, frappe.bold(row.item_code), frappe.bold(so)
						)
					)
					continue
				row.sales_order_item = match.name
			so_item = so_items.get(row.sales_order_item)
			if not so_item:
				so_item = frappe.db.get_value(
					"Sales Order Item",
					row.sales_order_item,
					["name", "parent", "item_code", "qty", "rate", "uom", "idx"],
					as_dict=True,
				)
				if not so_item:
					errors.append(_("Row #{0}: the Sales Order line no longer exists.").format(row.idx))
					continue
				so_items[so_item.name] = so_item
				if so_item.parent not in orders:
					orders[so_item.parent] = frappe.db.get_value(
						"Sales Order",
						so_item.parent,
						["name", "customer", "company", "currency", "docstatus", "status"],
						as_dict=True,
					)
			row.sales_order = so_item.parent
			so = orders.get(so_item.parent)

			if so.docstatus != 1 or so.status in ("Closed", "On Hold"):
				errors.append(
					_("Row #{0}: Sales Order {1} is not open (status {2}).").format(
						row.idx, frappe.bold(so.name), so.status if so.docstatus == 1 else _("Draft")
					)
				)
			for field, label in (("customer", _("customer")), ("company", _("company")), ("currency", _("currency"))):
				if self.get(field) and so.get(field) != self.get(field):
					errors.append(
						_("Row #{0}: Sales Order {1} has {2} {3}, not {4}.").format(
							row.idx, frappe.bold(so.name), label, frappe.bold(so.get(field)), frappe.bold(self.get(field))
						)
					)
			if row.item_code != so_item.item_code:
				errors.append(
					_("Row #{0}: Item {1} does not match line #{2} of Sales Order {3} (Item {4}).").format(
						row.idx, frappe.bold(row.item_code), so_item.idx, frappe.bold(so.name), frappe.bold(so_item.item_code)
					)
				)
			if not row.uom:
				row.uom = so_item.uom
			elif row.uom != so_item.uom:
				errors.append(
					_("Row #{0}: UOM {1} does not match Sales Order {2} ({3}).").format(
						row.idx, row.uom, frappe.bold(so.name), so_item.uom
					)
				)
			if not flt(row.rate):
				row.rate = so_item.rate
			elif abs(flt(row.rate) - flt(so_item.rate)) > 0.005:
				errors.append(
					_("Row #{0}: Rate {1} for Item {2} does not match Sales Order {3} rate {4}.").format(
						row.idx, flt(row.rate), frappe.bold(row.item_code), frappe.bold(so.name), flt(so_item.rate)
					)
				)

		if not errors:
			errors = self.get_over_shipped_errors(so_items)
		if errors:
			frappe.throw("<br>".join(dict.fromkeys(errors)), title=_("Invalid Sales Order Items"))

	def get_over_shipped_errors(self, so_items):
		qty_by_so_item = defaultdict(float)
		first_row = {}
		for row in self.get("items") or []:
			if row.sales_order_item:
				qty_by_so_item[row.sales_order_item] += flt(row.qty)
				first_row.setdefault(row.sales_order_item, row)
		if not qty_by_so_item:
			return []

		exclude = self.name if self.name and not self.name.startswith("new-") else None
		shipped = get_shipped_qty(list(qty_by_so_item), exclude_shipment=exclude)
		allowance = flt(frappe.db.get_single_value("Stock Settings", "over_delivery_receipt_allowance"))
		errors = []
		for so_item_name, qty in qty_by_so_item.items():
			so_item = so_items[so_item_name]
			already = flt(shipped.get(so_item_name))
			limit = flt(so_item.qty) * (1 + allowance / 100)
			if qty + already > limit + 0.0001:
				row = first_row[so_item_name]
				errors.append(
					_(
						"Row #{0}: {1} {2} of Item {3} is more than Sales Order {4} has left to ship.<br>"
						"Ordered {5}, already on other shipments {6}, left {7}."
					).format(
						row.idx,
						flt(qty),
						so_item.uom or "",
						frappe.bold(so_item.item_code),
						frappe.bold(so_item.parent),
						flt(so_item.qty),
						already,
						max(0.0, flt(so_item.qty) - already),
					)
				)
		return errors

	def set_notify_party_address(self):
		from frappe.contacts.doctype.address.address import get_address_display

		self.notify_party_address = get_address_display(self.notify_party) if self.notify_party else ""

	def validate_dates(self):
		if self.etd and self.eta and getdate(self.eta) < getdate(self.etd):
			frappe.throw(_("ETA cannot be before ETD."))

		# these record what has happened, so they cannot be in the future
		for field in ("shipped_on", "arrived_on", "delivered_on", "bl_date", "shipping_bill_date"):
			if self.get(field) and getdate(self.get(field)) > getdate(today()):
				frappe.throw(_("{0} cannot be a future date.").format(_(self.meta.get_label(field))))

		# milestone dates that are filled must be in order
		filled = [(f, self.get(f)) for f, _status in reversed(STATUS_BY_DATE) if self.get(f)]
		for (prev_field, prev_date), (field, date) in zip(filled, filled[1:]):
			if getdate(date) < getdate(prev_date):
				frappe.throw(
					_("{0} cannot be before {1}.").format(
						_(self.meta.get_label(field)), _(self.meta.get_label(prev_field))
					)
				)

	def set_status(self):
		"""Status follows the latest milestone date filled. Final Costing is set from the
		form button once Delivered, and is kept while Delivered On is filled."""
		if self.status == "Final Costing" and self.delivered_on:
			return
		self.status = next((status for field, status in STATUS_BY_DATE if self.get(field)), "Planning")

	def validate_sales_invoices(self):
		"""Sales Invoice No against a container: same customer, not cancelled, and not used
		on another Export Shipment. One invoice may cover several containers of this shipment."""
		invoices = {row.sales_invoice for row in self.get("containers") or [] if row.sales_invoice}
		if not invoices:
			return

		si_data = {
			d.name: d
			for d in frappe.get_all(
				"Sales Invoice",
				filters={"name": ("in", list(invoices))},
				fields=["name", "customer", "docstatus", "export_shipment"]
				if frappe.get_meta("Sales Invoice").has_field("export_shipment")
				else ["name", "customer", "docstatus"],
			)
		}

		used_elsewhere = {
			d.sales_invoice: d.parent
			for d in frappe.get_all(
				"Export Shipment Container",
				filters={
					"sales_invoice": ("in", list(invoices)),
					"parenttype": "Export Shipment",
					"parent": ("!=", self.name or ""),
				},
				fields=["sales_invoice", "parent"],
			)
		}

		errors = []
		for row in self.get("containers") or []:
			si = si_data.get(row.sales_invoice)
			if not si:
				continue
			if si.docstatus == 2:
				errors.append(_("Row #{0}: Sales Invoice {1} is cancelled.").format(row.idx, frappe.bold(si.name)))
			elif self.customer and si.customer != self.customer:
				errors.append(
					_("Row #{0}: Sales Invoice {1} is for customer {2}, not {3}.").format(
						row.idx, frappe.bold(si.name), si.customer, self.customer
					)
				)
			elif si.name in used_elsewhere:
				errors.append(
					_("Row #{0}: Sales Invoice {1} is already recorded on Export Shipment {2}.").format(
						row.idx, frappe.bold(si.name), used_elsewhere[si.name]
					)
				)
			elif si.get("export_shipment") and si.export_shipment != self.name:
				errors.append(
					_("Row #{0}: Sales Invoice {1} is linked to Export Shipment {2}.").format(
						row.idx, frappe.bold(si.name), si.export_shipment
					)
				)

		if errors:
			frappe.throw("<br>".join(dict.fromkeys(errors)), title=_("Invalid Sales Invoice"))

	def set_packing_weights(self):
		"""Rows with a Packing: Net Weight = boxes x box weight, Gross = boxes x gross weight per box.
		Rows filled by a submitted Container Loading Sheet keep the sheet's figures."""
		rows = [r for r in self.get("containers") or [] if r.get("packing") and not r.get("loading_sheet")]
		if not rows:
			return
		packings = {
			p.name: p
			for p in frappe.get_all(
				"Packing Master",
				filters={"name": ("in", list({r.packing for r in rows}))},
				fields=["name", "brand", "packing_type", "net_weight_per_box", "gross_box_weight"],
			)
		}
		for row in rows:
			p = packings.get(row.packing)
			if not p:
				continue
			row.brand, row.packing_type, row.box_weight = p.brand, p.packing_type, p.net_weight_per_box
			if flt(p.net_weight_per_box):
				row.net_weight = flt(flt(row.boxes) * flt(p.net_weight_per_box), 3)
			if flt(p.gross_box_weight):
				row.gross_weight = flt(flt(row.boxes) * flt(p.gross_box_weight), 3)

	def set_container_summary(self):
		containers = list(dict.fromkeys(row.container for row in self.get("containers") or [] if row.container))
		self.no_of_containers = len(containers)
		self.container_nos = ", ".join(containers)
		self.total_boxes = sum(flt(row.boxes) for row in self.get("containers") or [])
		self.total_net_weight = sum(flt(row.net_weight) for row in self.get("containers") or [])
		self.total_gross_weight = sum(flt(row.gross_weight) for row in self.get("containers") or [])

	def validate_container_reuse(self):
		"""A container can be on one live shipment only; it can go on another once the first is delivered."""
		containers = {row.container for row in self.get("containers") or [] if row.container}
		# only containers added in this save: shipments that already share one stay editable
		before = self.get_doc_before_save()
		if before:
			containers -= {row.container for row in before.get("containers") or []}
		if not containers:
			return
		rows = frappe.get_all(
			"Export Shipment Container",
			filters={"container": ("in", list(containers)), "parenttype": "Export Shipment", "parent": ("!=", self.name or "")},
			fields=["container", "parent"],
		)
		if not rows:
			return
		status = dict(
			frappe.get_all(
				"Export Shipment",
				filters={"name": ("in", list({r.parent for r in rows}))},
				fields=["name", "status"],
				as_list=True,
			)
		)
		errors = [
			_("Container {0} is already on Export Shipment {1} ({2}).").format(
				frappe.bold(r.container), frappe.bold(r.parent), status.get(r.parent)
			)
			for r in rows
			if status.get(r.parent) not in ("Delivered", "Final Costing")
		]
		if errors:
			frappe.throw("<br>".join(dict.fromkeys(errors)), title=_("Container already in use"))

	def validate_shipping_documents(self):
		"""Moving to Shipped (or later) needs the shipping bill, Bill of Lading, vessel and a submitted invoice.
		Shipments already past Shipped when this was added are left alone."""
		if self.status not in ("Shipped", "Arrived", "Delivered", "Final Costing"):
			return
		before = self.get_doc_before_save()
		if before and before.status in ("Shipped", "Arrived", "Delivered", "Final Costing"):
			return
		missing = [
			_(self.meta.get_label(field))
			for field in ("shipping_bill_no", "bl_no", "vessel_name")
			if not self.get(field)
		]
		if not self.has_submitted_invoice():
			missing.append(_("a submitted Sales Invoice"))
		if missing:
			frappe.throw(
				_("Before the shipment is marked {0}, add: {1}.").format(_(self.status), ", ".join(missing)),
				title=_("Shipping documents missing"),
			)

	def get_invoices(self, submitted_only=True):
		"""Sales Invoices of this shipment: through the container rows and through the invoice's own link."""
		invoices = {row.sales_invoice for row in self.get("containers") or [] if row.sales_invoice}
		if self.name and not self.name.startswith("new-") and frappe.get_meta("Sales Invoice").has_field("export_shipment"):
			invoices |= set(frappe.get_all("Sales Invoice", filters={"export_shipment": self.name, "docstatus": 1}, pluck="name"))
		if not invoices:
			return []
		filters = {"name": ("in", list(invoices))}
		filters["docstatus"] = 1 if submitted_only else ("<", 2)
		return frappe.get_all("Sales Invoice", filters=filters, pluck="name")

	def has_submitted_invoice(self):
		return bool(self.get_invoices())

	def set_item_weights(self):
		"""Boxes, Net and Gross weight of each Items row from the container rows of the same item
		(shared by qty when an item has several rows). Skipped for items the containers do not cover."""
		items = self.get("items") or []
		if not items:
			return
		codes = {r.item_code for r in items if r.item_code}
		totals = defaultdict(lambda: [0.0, 0.0, 0.0])
		for c in self.get("containers") or []:
			code = c.item_code or (next(iter(codes)) if len(codes) == 1 else None)
			if not code:
				continue
			totals[code][0] += flt(c.boxes)
			totals[code][1] += flt(c.net_weight)
			totals[code][2] += flt(c.gross_weight)

		rows_by_code = defaultdict(list)
		for r in items:
			rows_by_code[r.item_code].append(r)
		for code, rows in rows_by_code.items():
			boxes, net, gross = totals.get(code, (0, 0, 0))
			if not (boxes or net or gross):
				continue
			qty = sum(flt(r.qty) for r in rows)
			for r in rows:
				share = flt(r.qty) / qty if qty else 1.0 / len(rows)
				r.boxes, r.net_weight, r.gross_weight = flt(boxes * share, 3), flt(net * share, 3), flt(gross * share, 3)

	def validate_container_items(self):
		"""When the Items table has rows, container rows may only use those items."""
		items = {row.item_code for row in self.get("items") or [] if row.item_code}
		if not items:
			return
		errors = [
			_("Row #{0}: Item {1} is not in the Items table.").format(row.idx, frappe.bold(row.item_code))
			for row in self.get("containers") or []
			if row.item_code and row.item_code not in items
		]
		if errors:
			frappe.throw("<br>".join(errors), title=_("Invalid Container Item"))

	def calculate_item_totals(self):
		"""Items table: Amount = Qty x Rate, INR values at the shipment exchange rate, and the item summary."""
		rate = flt(self.exchange_rate) or 1
		total_qty = total_amount = base_total = 0.0
		for row in self.get("items") or []:
			row.currency = self.currency
			row.amount = flt(row.qty) * flt(row.rate)
			row.base_rate = flt(row.rate) * rate
			row.base_amount = flt(row.amount) * rate
			total_qty += flt(row.qty)
			total_amount += flt(row.amount)
			base_total += flt(row.base_amount)
		self.total_qty = total_qty
		self.total_amount = total_amount
		self.base_total_amount = base_total

	def calculate_charge_totals(self):
		by_category = {"Shipping Line": 0.0, "Transport": 0.0, "Other": 0.0}
		total = actual = differ = 0.0
		for row in self.get("charges") or []:
			# category totals use the actual amount once entered, else the tentative amount
			value = flt(row.actual_amount) or flt(row.amount)
			key = row.charge_category if row.charge_category in by_category else "Other"
			by_category[key] += value
			total += flt(row.amount)
			actual += flt(row.actual_amount)
			if flt(row.actual_amount):
				differ += flt(row.actual_amount) - flt(row.amount)

		self.total_shipping_line_charges = by_category["Shipping Line"]
		self.total_transport_charges = by_category["Transport"]
		self.total_other_charges = by_category["Other"]
		self.total_expenses = total
		self.total_actual_expenses = actual
		self.differ = differ  # only rows with an actual amount

	def calculate_final_costing(self):
		"""Sales value, drawback and cost of goods from the shipment's submitted invoices and delivery notes;
		Net Value After Charges = sales - cost of goods - charges."""
		invoices = self.get_invoices()
		sales_value = drawback = 0.0
		if invoices:
			row = frappe.get_all(
				"Sales Invoice",
				filters={"name": ("in", invoices)},
				fields=[{"SUM": "base_net_total", "as": "total"}, {"SUM": "total_duty_drawback", "as": "drawback"}],
			)[0]
			sales_value, drawback = flt(row.total), flt(row.drawback)
			self.duty_drawback_amount = drawback
		charges = sum(flt(row.actual_amount) or flt(row.amount) for row in self.get("charges") or [])
		cogs = self.get_cost_of_goods()
		self.total_sales_value = sales_value
		self.cost_of_goods = cogs
		self.net_value_after_charges = sales_value - cogs - charges

	def get_cost_of_goods(self):
		"""Stock value that left for this shipment: delivery notes, and invoices that update stock."""
		if not self.name or self.name.startswith("new-"):
			return 0.0
		total = 0.0
		for doctype in ("Delivery Note", "Sales Invoice"):
			if not frappe.get_meta(doctype).has_field("export_shipment"):
				continue
			parent = frappe.qb.DocType(doctype)
			child = frappe.qb.DocType(f"{doctype} Item")
			query = (
				frappe.qb.from_(child)
				.join(parent)
				.on(parent.name == child.parent)
				.select(frappe.query_builder.functions.Sum(child.incoming_rate * child.stock_qty))
				.where((parent.export_shipment == self.name) & (parent.docstatus == 1) & (parent.is_return == 0))
			)
			if doctype == "Sales Invoice":
				query = query.where(parent.update_stock == 1)
			total += flt(query.run()[0][0])
		return flt(total, 2)


@frappe.whitelist()
def get_export_port_charges(port):
	"""Export charges configured for the port of loading (Import Export Charges, type Export)."""
	frappe.has_permission("Export Shipment", "read", throw=True)
	from exim.exim.utils.port_charges import get_port_charges

	return get_port_charges(port, "Export")


def get_shipped_qty(so_items, exclude_shipment=None):
	"""{Sales Order Item: qty on Export Shipments}. Export Shipment is not submittable, so every saved
	shipment counts; deleting a shipment releases its qty."""
	if not so_items:
		return {}
	item = frappe.qb.DocType("Export Shipment Item")
	query = (
		frappe.qb.from_(item)
		.select(item.sales_order_item, frappe.query_builder.functions.Sum(item.qty))
		.where((item.parenttype == "Export Shipment") & item.sales_order_item.isin(so_items))
		.groupby(item.sales_order_item)
	)
	if exclude_shipment:
		query = query.where(item.parent != exclude_shipment)
	return {name: flt(qty) for name, qty in query.run()}


# Export Shipment field -> Sales Invoice / Delivery Note field, copied when the target has it
SHIPPING_FIELD_MAP = {
	"port_of_loading": "port_of_loading",
	"port_of_discharge": "port_of_discharge",
	"final_destination": "final_destination",
	"country_of_origin": "country_of_origin",
	"country_of_destination": "country_of_destination",
	"incoterm": "incoterm",
	"vessel_name": "vessel_no",
	"bl_no": "bl_no",
	"bl_date": "bl_date",
	"shipping_bill_no": "shipping_bill_number",
	"shipping_bill_date": "shipping_bill_date",
}


@frappe.whitelist()
def make_export_shipment(source_name, target_doc=None, args=None):
	"""Sales Order -> Export Shipment, with only the qty each line still has to ship.
	Also used by "Get Items from Sales Order" to add a further order or lot to a shipment."""
	from erpnext.controllers.mapper import get_qty_already_mapped

	if isinstance(args, str):
		args = json.loads(args)
	args = args or {}

	mapped = get_qty_already_mapped(target_doc, "sales_order_item")
	so_item_names = frappe.get_all(
		"Sales Order Item", filters={"parent": source_name, "parenttype": "Sales Order"}, pluck="name"
	)
	shipped = get_shipped_qty(so_item_names)
	has_variety = frappe.get_meta("Item").has_field("variety")

	def pending_qty(d):
		return flt(d.qty) - flt(shipped.get(d.name)) - flt(mapped.get(d.name))

	def select_item(d):
		filtered = args.get("filtered_children") or []
		return d.name in filtered if filtered else True

	def update_item(source, target, source_parent):
		target.qty = pending_qty(source)
		target.amount = flt(target.qty) * flt(source.rate)
		target.sales_order = source_parent.name
		target.sales_order_item = source.name
		target.currency = source_parent.currency
		target.hsn_code = source.get("gst_hsn_code") or frappe.db.get_value("Item", source.item_code, "gst_hsn_code")
		if has_variety and not target.variety:
			target.variety = frappe.db.get_value("Item", source.item_code, "variety")

	def update_header(source, target):
		if not target.sales_order:
			target.sales_order = source.name
		target.exchange_rate = source.conversion_rate
		target.vessel_name = target.vessel_name or source.get("vessel_no")
		target.set_notify_party_address()
		target.calculate_item_totals()

	order_lines = frappe.get_all("Sales Order Item", filters={"parent": source_name, "parenttype": "Sales Order"}, fields=["name", "qty"])
	if not any(pending_qty(d) > 0.0001 and select_item(d) for d in order_lines):
		frappe.throw(
			_("Sales Order {0} is already fully shipped. Open its Export Shipments from Connections.").format(
				frappe.bold(source_name)
			)
		)

	return get_mapped_doc(
		"Sales Order",
		source_name,
		{
			"Sales Order": {
				"doctype": "Export Shipment",
				"validation": {"docstatus": ["=", 1]},
				"field_no_map": [
					"naming_series",
					"status",
					"shipment_no",
					"remarks",
					"total_qty",
					"total_net_weight",
					"sales_order",
				],
			},
			"Sales Order Item": {
				"doctype": "Export Shipment Item",
				"field_map": {"gst_hsn_code": "hsn_code"},
				"field_no_map": ["net_weight", "gross_weight", "base_rate", "base_amount"],
				"postprocess": update_item,
				"condition": lambda d: pending_qty(d) > 0.0001 and select_item(d),
			},
		},
		target_doc,
		update_header,
	)


@frappe.whitelist()
def make_sales_invoice(source_name, target_doc=None):
	return make_from_shipment(source_name, "Sales Invoice")


@frappe.whitelist()
def make_delivery_note(source_name, target_doc=None):
	return make_from_shipment(source_name, "Delivery Note")


def make_from_shipment(source_name, target_doctype):
	"""Export Shipment -> Sales Invoice / Delivery Note: the shipment's order lines and qty (capped at
	what the order still has to bill or deliver), plus the shipment's ports, vessel, B/L and
	shipping bill details."""
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note as so_to_dn
	from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice as so_to_si

	shipment = frappe.get_doc("Export Shipment", source_name)
	shipment.check_permission("read")

	qty_by_so_item = defaultdict(float)
	so_by_item = {}
	for row in shipment.get("items") or []:
		if row.sales_order_item and row.sales_order:
			qty_by_so_item[row.sales_order_item] += flt(row.qty)
			so_by_item[row.sales_order_item] = row.sales_order
	if not qty_by_so_item:
		frappe.throw(
			_("Export Shipment {0} has no items linked to a Sales Order.").format(frappe.bold(source_name))
		)

	# what earlier invoices / delivery notes of this shipment already have, drafts included
	done = get_qty_against_shipment(source_name, target_doctype)
	qty_by_so_item = {
		name: qty - flt(done.get(name)) for name, qty in qty_by_so_item.items() if qty - flt(done.get(name)) > 0.0001
	}
	so_by_item = {name: so for name, so in so_by_item.items() if name in qty_by_so_item}
	if not qty_by_so_item:
		frappe.throw(
			_("Export Shipment {0} is already fully {1}. Open the existing {2} from its Connections.").format(
				frappe.bold(source_name),
				_("billed") if target_doctype == "Sales Invoice" else _("delivered"),
				_(target_doctype),
			)
		)

	target = None
	for so in dict.fromkeys(so_by_item.values()):
		children = [name for name, parent in so_by_item.items() if parent == so]
		if target_doctype == "Sales Invoice":
			target = so_to_si(so, target_doc=target, args={"filtered_children": children})
		else:
			target = so_to_dn(so, target_doc=target, kwargs={"filtered_children": children})

	# keep the shipment's qty; the mapper gave what is still pending on the order
	target.items = [row for row in target.items if row.so_detail in qty_by_so_item]
	if not target.items:
		frappe.throw(
			_("The order lines on Export Shipment {0} are already fully {1}.").format(
				frappe.bold(source_name), _("billed") if target_doctype == "Sales Invoice" else _("delivered")
			)
		)
	for idx, row in enumerate(target.items, 1):
		row.idx = idx
		row.qty = min(flt(row.qty), qty_by_so_item[row.so_detail])

	meta = frappe.get_meta(target_doctype)
	if meta.has_field("export_shipment"):
		target.export_shipment = shipment.name
	for source_field, target_field in SHIPPING_FIELD_MAP.items():
		if shipment.get(source_field) and meta.has_field(target_field):
			target.set(target_field, shipment.get(source_field))

	set_shipping_terms(target, shipment)
	target.run_method("set_missing_values")
	target.run_method("calculate_taxes_and_totals")
	apply_shipment_weights(target)
	return target


INCOTERM_SHIPPING_TERMS = {"EXW": "Ex-Works"}


def set_shipping_terms(target, shipment):
	"""Shipping Terms follow the shipment's incoterm (not the Ex-Works default), and Pre Carriage By is
	not left on the first list option: by road when the shipment has a transporter, else empty."""
	meta = frappe.get_meta(target.doctype)
	if shipment.incoterm and meta.has_field("shipping_terms"):
		term = INCOTERM_SHIPPING_TERMS.get(shipment.incoterm, shipment.incoterm)
		options = (meta.get_field("shipping_terms").options or "").split("\n")
		if term in options:
			target.shipping_terms = term
	if meta.has_field("pre_carriage_by"):
		options = (meta.get_field("pre_carriage_by").options or "").split("\n")
		target.pre_carriage_by = "BY ROAD" if shipment.transporter and "BY ROAD" in options else ""


def apply_shipment_weights(doc, method=None):
	"""Sales Invoice / Delivery Note of an Export Shipment: gross weight and the container table come from
	the shipment's containers (shared by qty when the document covers part of the shipment), not from the
	item master. The container table is filled only while it is empty, so it can be edited."""
	if not doc.get("export_shipment") or doc.get("is_return"):
		return
	shipment = frappe.db.get_value("Export Shipment", doc.export_shipment, ["name", "shipping_bill_no"], as_dict=True)
	if not shipment:
		return
	ship_rows = {
		r.sales_order_item: r
		for r in frappe.get_all(
			"Export Shipment Item",
			filters={"parent": doc.export_shipment, "parenttype": "Export Shipment"},
			fields=["sales_order_item", "qty", "gross_weight"],
		)
		if r.sales_order_item
	}
	if not ship_rows:
		return

	applied = False
	doc_qty = shipment_qty = 0.0
	for row in doc.get("items") or []:
		s = ship_rows.get(row.get("so_detail"))
		if not s or not flt(s.qty):
			continue
		doc_qty += flt(row.qty)
		if flt(s.gross_weight):
			row.gross_wt = flt(flt(s.gross_weight) * flt(row.qty) / flt(s.qty), 3)
			applied = True
	shipment_qty = sum(flt(r.qty) for r in ship_rows.values() if r.qty)
	if applied:
		total = sum(flt(r.get("gross_wt")) for r in doc.get("items") or [])
		for field in ("total_gr_wt", "total_gross_wt"):
			if doc.meta.has_field(field):
				doc.set(field, total)

	if not doc.meta.has_field("container_detail") or doc.get("container_detail") or not shipment_qty:
		return
	factor = min(1.0, doc_qty / shipment_qty)
	containers = frappe.get_all(
		"Export Shipment Container",
		filters={"parent": doc.export_shipment, "parenttype": "Export Shipment"},
		fields=["container", "container_type", "seal_no", "boxes", "net_weight", "gross_weight"],
		order_by="idx",
	)
	sizes = dict(frappe.get_all("Container Type", fields=["name", "size"], as_list=True))
	for c in containers:
		size = sizes.get(c.container_type)
		doc.append(
			"container_detail",
			{
				"container_no": c.container,
				"size": f"{size}'" if size else None,
				"shipping_line_seal_no": c.seal_no,
				"shipping_bill": shipment.shipping_bill_no,
				"nt_wt_kgs": flt(c.net_weight * factor, 3),
				"gr_wt_kgs": flt(c.gross_weight * factor, 3),
				"no_of_packages": int(flt(c.boxes * factor)),
			},
		)
	if doc.meta.has_field("number_of_containers") and containers:
		doc.number_of_containers = len(containers)


def get_qty_against_shipment(shipment, doctype, exclude=None):
	"""{Sales Order Item: qty} on Sales Invoices / Delivery Notes of this Export Shipment that are not
	cancelled (drafts count, so two drafts cannot take the same qty) and are not returns."""
	parent = frappe.qb.DocType(doctype)
	child = frappe.qb.DocType(f"{doctype} Item")
	query = (
		frappe.qb.from_(child)
		.join(parent)
		.on(parent.name == child.parent)
		.select(child.so_detail, frappe.query_builder.functions.Sum(child.qty))
		.where(
			(parent.export_shipment == shipment)
			& (parent.docstatus < 2)
			& (parent.is_return == 0)
			& (child.parenttype == doctype)
			& child.so_detail.isnotnull()
			& (child.so_detail != "")
		)
		.groupby(child.so_detail)
	)
	if exclude:
		query = query.where(parent.name != exclude)
	return {name: flt(qty) for name, qty in query.run()}


def validate_qty_against_shipment(doc):
	"""Order lines on this invoice / delivery note, with the others of the same shipment, cannot go
	over the shipment's qty, and order lines that are not on the shipment cannot be added."""
	if doc.get("is_return"):
		return
	shipped = defaultdict(float)
	for row in frappe.get_all(
		"Export Shipment Item",
		filters={"parent": doc.export_shipment, "parenttype": "Export Shipment"},
		fields=["sales_order_item", "qty"],
	):
		if row.sales_order_item:
			shipped[row.sales_order_item] += flt(row.qty)
	if not shipped:
		# older shipments without order lines: nothing to check against
		return

	this_doc = defaultdict(float)
	first_row = {}
	for row in doc.get("items") or []:
		if row.get("so_detail"):
			this_doc[row.so_detail] += flt(row.qty)
			first_row.setdefault(row.so_detail, row)
	if not this_doc:
		return

	is_new = doc.is_new() or not doc.name or doc.name.startswith("new-")
	others = get_qty_against_shipment(doc.export_shipment, doc.doctype, exclude=None if is_new else doc.name)
	errors = []
	for so_detail, qty in this_doc.items():
		row = first_row[so_detail]
		if so_detail not in shipped:
			errors.append(
				_("Row #{0}: Item {1} is not on Export Shipment {2}.").format(
					row.idx, frappe.bold(row.item_code), frappe.bold(doc.export_shipment)
				)
			)
			continue
		already = flt(others.get(so_detail))
		if qty + already > shipped[so_detail] + 0.0001:
			errors.append(
				_(
					"Row #{0}: {1} of Item {2} is more than Export Shipment {3} has left.<br>"
					"Shipped {4}, already on other {5}s {6}, left {7}."
				).format(
					row.idx,
					flt(qty),
					frappe.bold(row.item_code),
					frappe.bold(doc.export_shipment),
					shipped[so_detail],
					_(doc.doctype),
					already,
					max(0.0, shipped[so_detail] - already),
				)
			)
	if errors:
		frappe.throw("<br>".join(errors), title=_("Qty Exceeds Export Shipment"))


def validate_linked_shipment(doc, method=None):
	"""Sales Invoice / Delivery Note with an Export Shipment: same customer and currency, and no more
	than the shipment's qty across all its invoices / delivery notes."""
	if not doc.get("export_shipment"):
		return
	shipment = frappe.db.get_value(
		"Export Shipment", doc.export_shipment, ["customer", "currency"], as_dict=True
	)
	if not shipment:
		return
	if shipment.customer and doc.customer != shipment.customer:
		frappe.throw(
			_("Export Shipment {0} is for customer {1}, not {2}.").format(
				frappe.bold(doc.export_shipment), shipment.customer, doc.customer
			)
		)
	if shipment.currency and doc.currency != shipment.currency:
		frappe.throw(
			_("Export Shipment {0} is in {1}, but this {2} is in {3}.").format(
				frappe.bold(doc.export_shipment), shipment.currency, _(doc.doctype), doc.currency
			)
		)
	validate_qty_against_shipment(doc)


def update_shipment_from_invoice(doc, method=None):
	"""On submit, the invoice goes on the shipment's container rows that have none; on cancel it is
	taken off. Sales Value and Net Value After Charges are recalculated either way."""
	if not doc.get("export_shipment") or not frappe.db.exists("Export Shipment", doc.export_shipment):
		return
	container = frappe.qb.DocType("Export Shipment Container")
	query = frappe.qb.update(container).where(
		(container.parenttype == "Export Shipment") & (container.parent == doc.export_shipment)
	)
	if method == "on_submit":
		query.set(container.sales_invoice, doc.name).where(
			(container.sales_invoice.isnull()) | (container.sales_invoice == "")
		).run()
	else:
		query.set(container.sales_invoice, None).where(container.sales_invoice == doc.name).run()

	update_shipment_costing(doc.export_shipment)


def update_shipment_costing(export_shipment):
	"""Recalculate sales value, drawback, cost of goods and net value after an invoice or delivery note changes."""
	shipment = frappe.get_doc("Export Shipment", export_shipment)
	shipment.calculate_final_costing()
	shipment.db_set(
		{
			"total_sales_value": shipment.total_sales_value,
			"cost_of_goods": shipment.cost_of_goods,
			"duty_drawback_amount": shipment.duty_drawback_amount,
			"net_value_after_charges": shipment.net_value_after_charges,
		},
		update_modified=False,
	)


def update_shipment_from_delivery_note(doc, method=None):
	if doc.get("export_shipment") and frappe.db.exists("Export Shipment", doc.export_shipment):
		update_shipment_costing(doc.export_shipment)
