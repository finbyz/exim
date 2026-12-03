// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.ui.form.on("Packing Master", {
	setup(frm) {
		frm.set_query("packing_type", () => ({ filters: { disabled: 0 } }));
		frm.set_query("box_type", () => ({ filters: { disabled: 0 } }));
		frm.set_query("container_type", "container_capacity", () => ({ filters: { disabled: 0 } }));
	},

	net_weight_per_box(frm) {
		(frm.doc.container_capacity || []).forEach((row) => calculate_capacity_row(frm, row));
	},
});

frappe.ui.form.on("Packing Container Capacity", {
	boxes_per_pallet(frm, cdt, cdn) {
		calculate_capacity_row(frm, locals[cdt][cdn]);
	},
	pallets_per_container(frm, cdt, cdn) {
		calculate_capacity_row(frm, locals[cdt][cdn]);
	},
	total_boxes(frm, cdt, cdn) {
		calculate_capacity_row(frm, locals[cdt][cdn]);
	},
});

// Same arithmetic as the server (packing_master.py); loose packing (0 boxes per pallet) keeps the entered total.
function calculate_capacity_row(frm, row) {
	const net = flt(frm.doc.net_weight_per_box);
	const per_pallet = cint(row.boxes_per_pallet);
	if (per_pallet > 0) {
		row.total_boxes = per_pallet * cint(row.pallets_per_container);
	} else {
		row.pallets_per_container = 0;
	}
	row.net_weight_per_pallet = flt(per_pallet * net, 3);
	row.net_weight_per_container = flt(cint(row.total_boxes) * net, 3);
	frm.refresh_field("container_capacity");
}
