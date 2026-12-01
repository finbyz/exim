// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

const CLS_METHOD = "exim.exim.doctype.container_loading_sheet.container_loading_sheet";

frappe.ui.form.on("Container Loading Sheet", {
	setup(frm) {
		frm.set_query("export_shipment", () => ({ filters: { status: ["!=", "Final Costing"] } }));
		frm.set_query("sales_order", () => ({
			filters: { docstatus: 1, ...(frm.doc.customer ? { customer: frm.doc.customer } : {}) },
		}));
		frm.set_query("transporter", () => ({ filters: { disabled: 0 } }));
		frm.set_query("container", () =>
			frm.__shipment_containers && frm.__shipment_containers.length
				? { filters: { name: ["in", frm.__shipment_containers.map((r) => r.container)] } }
				: {}
		);
		frm.set_query("packing", "items", () => ({ filters: { disabled: 0 } }));
		// Item: only the Export Shipment's items, while its Items table has rows
		frm.set_query("item_code", "items", () =>
			frm.__shipment_items && frm.__shipment_items.length
				? { filters: { name: ["in", frm.__shipment_items] } }
				: { filters: { disabled: 0 } }
		);
		// Farmer: suppliers of the "Farmer" group, on sites that have that group
		frappe.db.exists("Supplier Group", "Farmer").then((has_group) => {
			frm.set_query("farmer", "items", () => ({
				filters: { disabled: 0, ...(has_group ? { supplier_group: "Farmer" } : {}) },
			}));
		});
	},

	onload(frm) {
		// new sheet: load the default checklist so the points need not be typed
		if (frm.is_new() && !(frm.doc.checklist || []).length) {
			load_checklist(frm, frm.doc.checklist_template);
		}
		if (frm.doc.export_shipment) load_shipment_containers(frm);
	},

	export_shipment(frm) {
		load_shipment_containers(frm);
	},

	container(frm) {
		// type and seal from the shipment's row for this container, when known
		const row = (frm.__shipment_containers || []).find((r) => r.container === frm.doc.container);
		if (!row) return;
		if (row.container_type && !frm.doc.container_type) frm.set_value("container_type", row.container_type);
		if (row.seal_no && !frm.doc.seal_no) frm.set_value("seal_no", row.seal_no);
		if (row.loading_sheet && row.loading_sheet !== frm.doc.name) {
			frappe.show_alert({
				message: __("Container {0} already has Loading Sheet {1}.", [row.container, row.loading_sheet]),
				indicator: "orange",
			});
		}
	},

	checklist_template(frm) {
		if (!frm.doc.checklist_template) return;
		const answered = (frm.doc.checklist || []).some((r) => r.status || r.remarks);
		const replace = () => load_checklist(frm, frm.doc.checklist_template, true);
		answered
			? frappe.confirm(__("Replace the checklist with the points of {0}?", [frm.doc.checklist_template]), replace)
			: replace();
	},

	items_remove(frm) {
		calculate_totals(frm);
	},
});

frappe.ui.form.on("Container Loading Sheet Item", {
	item_code(frm, cdt, cdn) {
		// Variety from the Item, on sites where Item has a "variety" field
		const row = locals[cdt][cdn];
		if (!row.item_code || row.variety) return;
		frappe.model.with_doctype("Item", () => {
			if (!frappe.meta.has_field("Item", "variety")) return;
			frappe.db.get_value("Item", row.item_code, "variety").then((r) => {
				const variety = r.message && r.message.variety;
				if (variety) frappe.model.set_value(cdt, cdn, "variety", variety);
			});
		});
	},
	no_of_boxes(frm, cdt, cdn) {
		calculate_row(frm, cdt, cdn);
	},
	packing(frm, cdt, cdn) {
		// box weights arrive through fetch_from; recalculate once they are in
		setTimeout(() => calculate_row(frm, cdt, cdn), 300);
	},
	box_weight(frm, cdt, cdn) {
		calculate_row(frm, cdt, cdn);
	},
	gross_box_weight(frm, cdt, cdn) {
		calculate_row(frm, cdt, cdn);
	},
});

function load_checklist(frm, template, replace) {
	frappe.call({
		method: `${CLS_METHOD}.get_checklist`,
		args: { template: template || null },
		callback(r) {
			const data = r.message || {};
			if (!(data.points || []).length) return;
			if (replace || !(frm.doc.checklist || []).length) {
				frm.clear_table("checklist");
				data.points.forEach((point) => frm.add_child("checklist", { checklist_point: point }));
				frm.refresh_field("checklist");
			}
			if (data.template && frm.doc.checklist_template !== data.template) {
				frm.doc.checklist_template = data.template;
				frm.refresh_field("checklist_template");
			}
		},
	});
}

function load_shipment_containers(frm) {
	frm.__shipment_containers = [];
	frm.__shipment_items = [];
	if (!frm.doc.export_shipment) return;
	frappe.call({
		method: `${CLS_METHOD}.get_shipment_items`,
		args: { export_shipment: frm.doc.export_shipment },
		callback(r) {
			frm.__shipment_items = r.message || [];
		},
	});
	frappe.call({
		method: `${CLS_METHOD}.get_shipment_containers`,
		args: { export_shipment: frm.doc.export_shipment },
		callback(r) {
			frm.__shipment_containers = r.message || [];
			if (frm.doc.container) frm.trigger("container");
		},
	});
}

function calculate_row(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const boxes = cint(row.no_of_boxes);
	frappe.model.set_value(cdt, cdn, "total_weight", flt(boxes * flt(row.box_weight), 3));
	frappe.model.set_value(cdt, cdn, "gross_weight", flt(boxes * flt(row.gross_box_weight), 3));
	calculate_totals(frm);
}

function calculate_totals(frm) {
	let boxes = 0,
		net = 0,
		gross = 0;
	(frm.doc.items || []).forEach((r) => {
		boxes += cint(r.no_of_boxes);
		net += flt(r.total_weight);
		gross += flt(r.gross_weight);
	});
	frm.set_value({ total_boxes: boxes, total_net_weight: flt(net, 3), total_gross_weight: flt(gross, 3) });
}
