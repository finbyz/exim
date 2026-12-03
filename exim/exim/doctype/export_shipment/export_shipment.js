// Copyright (c) 2026, FinByz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.ui.form.on("Export Shipment", {
	setup(frm) {
		const supplier_group = (group) => () => ({ filters: { supplier_group: group } });
		frm.set_query("shipping_line", supplier_group("Shipping Line"));
		frm.set_query("cha", supplier_group("CHA"));
		frm.set_query("transporter", supplier_group("Transporter"));

		frm.set_query("sales_order", () => ({
			filters: {
				docstatus: 1,
				status: ["not in", ["Closed", "On Hold"]],
				...(frm.doc.customer ? { customer: frm.doc.customer } : {}),
			},
		}));

		frm.set_query("notify_party", () =>
			frm.doc.customer
				? {
						query: "frappe.contacts.doctype.address.address.address_query",
						filters: { link_doctype: "Customer", link_name: frm.doc.customer },
				  }
				: {}
		);

		// Containers: only items from the Items table (any sales item while the Items table is empty)
		frm.set_query("item_code", "containers", () => {
			const items = [...new Set((frm.doc.items || []).map((r) => r.item_code).filter(Boolean))];
			return { filters: items.length ? { name: ["in", items] } : { is_sales_item: 1 } };
		});
		frm.set_query("sales_invoice", "containers", () => ({
			filters: {
				docstatus: ["!=", 2],
				...(frm.doc.customer ? { customer: frm.doc.customer } : {}),
			},
		}));
		frm.set_query("charge_type", "charges", () => ({ filters: { is_stock_item: 0 } }));
		frm.set_query("purchase_invoice", "charges", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			return { filters: { docstatus: 1, ...(row.supplier ? { supplier: row.supplier } : {}) } };
		});
	},

	onload(frm) {
		if (frm.is_new() && !frm.doc.company) {
			frm.set_value("company", frappe.defaults.get_user_default("Company") || "");
		}
	},

	refresh(frm) {
		add_final_costing_buttons(frm);
		add_sales_order_buttons(frm);
	},

	port_of_loading(frm) {
		const has_charges = (frm.doc.charges || []).some((row) => row.charge_type);
		if (!frm.doc.port_of_loading || has_charges) return;
		frappe.call({
			method: "exim.exim.doctype.export_shipment.export_shipment.get_export_port_charges",
			args: { port: frm.doc.port_of_loading },
			callback(r) {
				if (!(r.message || []).length) return;
				frm.clear_table("charges");
				r.message.forEach((c) => {
					const row = frm.add_child("charges");
					row.charge_type = c.charge_type;
					row.item_name = c.item_name;
					row.amount = c.amount;
				});
				frm.refresh_field("charges");
			},
		});
	},
});

frappe.ui.form.on("Export Shipment Container", {
	packing(frm, cdt, cdn) {
		set_packing_weights(cdt, cdn);
	},
	boxes(frm, cdt, cdn) {
		set_packing_weights(cdt, cdn);
	},
	containers_add(frm, cdt, cdn) {
		// new container row starts with the previous row's type, item and invoice
		const rows = frm.doc.containers || [];
		const row = locals[cdt][cdn];
		const prev = rows[rows.indexOf(row) - 1];
		if (!prev) return;
		["container_type", "item_code", "item_name", "sales_invoice"].forEach((f) => {
			if (prev[f] && !row[f]) row[f] = prev[f];
		});
		frm.refresh_field("containers");
	},
});

const ES_METHOD = "exim.exim.doctype.export_shipment.export_shipment";

// Items come from Sales Orders (only the qty still to ship), and the shipment makes its own
// Sales Invoice and Delivery Note with its qty and shipping details.
function add_sales_order_buttons(frm) {
	if (frm.doc.status !== "Final Costing") {
		frm.add_custom_button(
			__("Sales Order"),
			() =>
				erpnext.utils.map_current_doc({
					method: `${ES_METHOD}.make_export_shipment`,
					source_doctype: "Sales Order",
					target: frm,
					setters: { customer: frm.doc.customer || undefined },
					get_query_filters: {
						docstatus: 1,
						status: ["not in", ["Closed", "On Hold", "Completed"]],
						...(frm.doc.company ? { company: frm.doc.company } : {}),
						...(frm.doc.currency ? { currency: frm.doc.currency } : {}),
					},
					allow_child_item_selection: true,
					child_fieldname: "items",
					child_columns: ["item_code", "item_name", "qty", "rate"],
				}),
			__("Get Items From")
		);
	}
	const has_order_lines = (frm.doc.items || []).some((r) => r.sales_order_item);
	if (frm.is_new() || frm.is_dirty() || !has_order_lines) return;
	frm.add_custom_button(
		__("Sales Invoice"),
		() => frappe.model.open_mapped_doc({ method: `${ES_METHOD}.make_sales_invoice`, frm }),
		__("Create")
	);
	frm.add_custom_button(
		__("Delivery Note"),
		() => frappe.model.open_mapped_doc({ method: `${ES_METHOD}.make_delivery_note`, frm }),
		__("Create")
	);
}

// Status is set from the milestone dates on save. Final Costing is the one manual step.
function add_final_costing_buttons(frm) {
	if (frm.is_new() || frm.is_dirty()) return;
	const set_status = (status) => {
		frm.set_value("status", status);
		frm.save();
	};
	if (frm.doc.status === "Delivered") {
		frm.add_custom_button(__("Mark Final Costing"), () => set_status("Final Costing"));
	} else if (frm.doc.status === "Final Costing") {
		frm.add_custom_button(__("Reopen Costing"), () => set_status("Delivered"));
	}
}

// Net Weight = boxes x box weight and Gross = boxes x gross weight per box, from the row's Packing.
// Rows filled by a Loading Sheet keep the sheet's figures (the server applies the same rule on save).
function set_packing_weights(cdt, cdn) {
	const row = locals[cdt][cdn];
	if (!row.packing || row.loading_sheet) return;
	frappe.db.get_value("Packing Master", row.packing, ["net_weight_per_box", "gross_box_weight"]).then((r) => {
		const p = r.message || {};
		const boxes = flt(row.boxes);
		if (flt(p.net_weight_per_box)) frappe.model.set_value(cdt, cdn, "net_weight", flt(boxes * flt(p.net_weight_per_box), 3));
		if (flt(p.gross_box_weight)) frappe.model.set_value(cdt, cdn, "gross_weight", flt(boxes * flt(p.gross_box_weight), 3));
	});
}

// Items table: Amount = Qty x Rate, INR at the shipment exchange rate, and the Item Summary.
// Same rule as ExportShipment.calculate_item_totals on the server.
function calculate_export_items(frm) {
	const rate = flt(frm.doc.exchange_rate) || 1;
	let total_qty = 0;
	let total_amount = 0;
	let base_total = 0;
	(frm.doc.items || []).forEach((row) => {
		row.amount = flt(row.qty) * flt(row.rate);
		row.base_rate = flt(row.rate) * rate;
		row.base_amount = flt(row.amount) * rate;
		total_qty += flt(row.qty);
		total_amount += row.amount;
		base_total += row.base_amount;
	});
	frm.refresh_field("items");
	frm.set_value({ total_qty: total_qty, total_amount: total_amount, base_total_amount: base_total });
}

frappe.ui.form.on("Export Shipment Item", {
	qty: calculate_export_items,
	rate: calculate_export_items,
	items_remove: calculate_export_items,
});

frappe.ui.form.on("Export Shipment", {
	exchange_rate: calculate_export_items,
	items_remove: calculate_export_items,
});

