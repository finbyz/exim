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
		frm.set_query("container_type", () => ({ filters: { disabled: 0 } }));
		// Pallet Plan: packings that have a capacity row for the chosen container type
		frm.set_query("packing", "pallet_plan", () => ({
			filters: { disabled: 0 },
		}));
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

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Make Pallet Plan"), () => make_pallet_plan(frm));
		}
	},

	export_shipment(frm) {
		load_shipment_containers(frm);
	},

	container_type(frm) {
		// boxes per pallet and max pallets follow the container type: refresh every plan row
		(frm.doc.pallet_plan || []).forEach((row) => {
			if (row.packing) fetch_plan_capacity(frm, row.doctype, row.name, true);
		});
	},

	pallet_plan_remove(frm) {
		calculate_plan(frm);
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

frappe.ui.form.on("Container Pallet Plan", {
	packing(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.packing && !row.item_code) {
			frappe.db.get_value("Packing Master", row.packing, "item").then((r) => {
				if (r.message && r.message.item) frappe.model.set_value(cdt, cdn, "item_code", r.message.item);
			});
		}
		if (!frm.doc.container_type) {
			frappe.msgprint(__("Select the Container Type first."));
			return;
		}
		fetch_plan_capacity(frm, cdt, cdn, false);
	},
	no_of_pallets(frm, cdt, cdn) {
		calculate_plan_row(cdt, cdn);
		calculate_plan(frm);
	},
	boxes_per_pallet(frm, cdt, cdn) {
		calculate_plan_row(cdt, cdn);
		calculate_plan(frm);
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

// ---------------------------------------------------------------- pallet plan

function fetch_plan_capacity(frm, cdt, cdn, keep_pallets) {
	const row = locals[cdt][cdn];
	frappe.call({
		method: `${CLS_METHOD}.get_packing_capacity`,
		args: { packing: row.packing, container_type: frm.doc.container_type },
		callback(r) {
			const cap = r.message;
			if (!cap) return;
			const values = { boxes_per_pallet: cint(cap.boxes_per_pallet), item_code: cap.item_code };
			if (cap.variety && !row.variety) values.variety = cap.variety;
			if (!keep_pallets) {
				// a new packing starts with the pallet space the other rows leave free
				const used = (frm.doc.pallet_plan || [])
					.filter((p) => p.name !== row.name)
					.reduce((n, p) => n + cint(p.no_of_pallets), 0);
				values.no_of_pallets = cint(cap.boxes_per_pallet) ? Math.max(cint(cap.pallets_per_container) - used, 0) : 0;
			}
			frappe.model.set_value(cdt, cdn, values).then(() => {
				calculate_plan_row(cdt, cdn);
				calculate_plan(frm);
			});
		},
	});
}

function calculate_plan_row(cdt, cdn) {
	const row = locals[cdt][cdn];
	if (cint(row.boxes_per_pallet) > 0) {
		frappe.model.set_value(cdt, cdn, "total_boxes", cint(row.no_of_pallets) * cint(row.boxes_per_pallet));
	}
}

function calculate_plan(frm) {
	const pallets = (frm.doc.pallet_plan || []).reduce((n, r) => n + cint(r.no_of_pallets), 0);
	if (!(frm.doc.items || []).length) frm.set_value("total_pallets", pallets);
}

function make_pallet_plan(frm) {
	const run = (confirmed) =>
		frm.call({
			doc: frm.doc,
			method: "make_pallet_plan",
			args: { confirmed: confirmed ? 1 : 0 },
			freeze: true,
		}).then((r) => {
			if (r.message && r.message.needs_confirm) {
				frappe.confirm(
					__("Some generated rows already have a Farmer or Packed Date. Replace them with a new pallet plan?"),
					() => run(true)
				);
				return;
			}
			frm.dirty();
			frm.refresh();
		});
	run(false);
}
