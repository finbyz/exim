// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

const PNL_METHOD =
	"exim.exim.report.container_and_shipment_wise_pnl.container_and_shipment_wise_pnl.container_options";

// Filters use Frappe's standard change handling only: no on_change and no depends_on. A custom on_change
// replaces Frappe's refresh, and a depends_on that hides a filter also resets it, which fires extra
// refreshes that cancel each other. With neither, every filter change gives exactly one refresh.
// The server handles every combination: a picked shipment or container ignores the date range, and a
// container that is not on the picked shipment shows nothing.
frappe.query_reports["Container and Shipment Wise PNL"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "view",
			label: __("View"),
			fieldtype: "Select",
			options: ["Shipment Wise", "Container Wise"],
			default: "Shipment Wise",
			reqd: 1,
		},
		{
			fieldname: "import_shipment",
			label: __("Import Shipment"),
			fieldtype: "Link",
			options: "Import Shipment",
			get_query: () => {
				const company = frappe.query_report.get_filter_value("company");
				return { filters: Object.assign({ status: ["!=", "Cancelled"] }, company ? { company } : {}) };
			},
		},
		{
			// Autocomplete, not Link: many shipments keep containers only as text, with no Container record
			fieldname: "container",
			label: __("Container"),
			fieldtype: "Autocomplete",
			get_query: () => ({
				query: PNL_METHOD,
				params: {
					company: frappe.query_report.get_filter_value("company") || null,
					import_shipment: frappe.query_report.get_filter_value("import_shipment") || null,
				},
			}),
		},
		{
			fieldname: "from_date",
			label: __("From Date (ETA)"),
			fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -12),
		},
		{
			fieldname: "to_date",
			label: __("To Date (ETA)"),
			fieldtype: "Date",
			// no default: in-transit shipments with an ETA after today must show too
		},
		{
			fieldname: "show_batches",
			label: __("Show Batches"),
			fieldtype: "Check",
			default: 0,
		},
	],

	// T format with our own toggles instead of the datatable tree: the Cost and Realisation sides of a
	// group share rows, so a tree toggle would hide both. Each side collapses on its own here, and the
	// detail rows are re-paired from what is still open. A caret on the block title collapses the block.
	onload(report) {
		report.page.main.on("click", ".pnl-toggle", (e) => {
			e.preventDefault();
			e.stopPropagation();
			const key = $(e.currentTarget).attr("data-key");
			const state = pnl_state();
			state.collapsed.has(key) ? state.collapsed.delete(key) : state.collapsed.add(key);
			const dt = frappe.query_report.datatable;
			if (dt) dt.refresh(pnl_rows(state));
		});
	},

	formatter(value, row, column, data, default_formatter) {
		if (!data) return default_formatter(value, row, column, data);
		const f = column.fieldname;
		const prefix = f === "expense" || f.startsWith("e_") ? "e" : "i";
		const is_label = f === "expense" || f === "income";

		if (data.row_type === "gap") return "";
		if (data.row_type === "title") {
			if (!is_label) return "";
			const caret = f === "expense" ? pnl_caret(data, "b") : "";
			return `${caret}<b style="font-size:var(--text-md)">${frappe.utils.escape_html(value || "")}</b>`;
		}
		if (data.row_type === "side_head") {
			return is_label
				? `<b style="padding-left:14px;text-transform:uppercase;letter-spacing:.5px;color:var(--text-muted)">${value}</b>`
				: "";
		}

		const label = prefix === "e" ? data.expense : data.income;
		if (label === undefined || label === null) return "";
		if (!is_label && (value === null || value === undefined)) return "";

		value = default_formatter(value, row, column, data);
		if (is_label && data[`${prefix}_sub`]) {
			value = `<span style="padding-left:16px;color:var(--text-muted)">${value}</span>`;
		}
		if (is_label && data.row_type === "group") value = pnl_caret(data, prefix) + value;
		else if (is_label) value = `<span style="padding-left:${(data.indent || 0) * 14}px">${value}</span>`;

		const kind = data[`${prefix}_kind`];
		if (kind === "profit") value = `<span style="color:var(--green-600)">${value}</span>`;
		if (kind === "loss") value = `<span style="color:var(--red-600)">${value}</span>`;
		if (data[`${prefix}_bold`] || data.row_type === "total") value = `<b>${value}</b>`;
		if (data.row_type === "total") value = `<span style="border-top:1px solid var(--text-color);display:block">${value}</span>`;
		return value;
	},
};

const E_FIELDS = ["expense", "e_qty", "e_rate", "e_amount", "e_bold", "e_sub", "e_kind"];
const I_FIELDS = ["income", "i_qty", "i_rate", "i_amount", "i_bold", "i_sub", "i_kind"];

// Collapse state for the data on screen; it starts fresh (all open) whenever the report reloads.
function pnl_state() {
	const src = frappe.query_report.data || [];
	let state = frappe.query_report._pnl_state;
	if (!state || state.src !== src) {
		const lefts = {};
		const rights = {};
		for (const r of src) {
			if (r.row_type !== "detail") continue;
			(lefts[r.parent_row] ||= []).push(...(r.expense != null ? [pick(r, E_FIELDS)] : []));
			(rights[r.parent_row] ||= []).push(...(r.income != null ? [pick(r, I_FIELDS)] : []));
		}
		state = frappe.query_report._pnl_state = { src, lefts, rights, collapsed: new Set() };
	}
	return state;
}

function pick(row, fields) {
	const out = {};
	for (const f of fields) if (row[f] !== undefined) out[f] = row[f];
	return out;
}

// key: "<group row_id>|e" (Cost side), "<group row_id>|i" (Realisation side), "<title row_id>|b" (block)
function pnl_caret(data, side) {
	const state = pnl_state();
	if (side !== "b") {
		const items = (side === "e" ? state.lefts : state.rights)[data.row_id] || [];
		if (!items.length) return `<span style="display:inline-block;width:14px"></span>`;
	}
	const key = `${data.row_id}|${side}`;
	const open = !state.collapsed.has(key);
	return `<span class="pnl-toggle" data-key="${key}" title="${open ? __("Collapse") : __("Expand")}"
		style="cursor:pointer;display:inline-block;width:14px;color:var(--text-muted)">${open ? "&#9662;" : "&#9656;"}</span>`;
}

function pnl_rows(state) {
	const out = [];
	let block_closed = false;
	for (const r of state.src) {
		if (r.row_type === "title") block_closed = state.collapsed.has(`${r.row_id}|b`);
		else if (r.row_type === "gap") block_closed = false;
		else if (block_closed || r.row_type === "detail") continue;
		out.push(r);
		if (r.row_type !== "group") continue;

		const lefts = state.collapsed.has(`${r.row_id}|e`) ? [] : state.lefts[r.row_id] || [];
		const rights = state.collapsed.has(`${r.row_id}|i`) ? [] : state.rights[r.row_id] || [];
		for (let n = 0; n < Math.max(lefts.length, rights.length); n++) {
			out.push(
				Object.assign(
					{ row_id: `${r.row_id}:${n}`, parent_row: r.row_id, indent: 2, row_type: "detail" },
					lefts[n] || {},
					rights[n] || {}
				)
			);
		}
	}
	return out;
}
