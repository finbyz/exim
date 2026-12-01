// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.ui.form.on("Packing Master", {
	setup(frm) {
		frm.set_query("packing_type", () => ({ filters: { disabled: 0 } }));
		frm.set_query("box_type", () => ({ filters: { disabled: 0 } }));
	},
});
