// Copyright (c) 2026, Enfono and contributors
// For license information, please see license.txt

// The filters are defined in sales_collection_report.json. Do not add a "filters"
// key here, not even an empty one: Frappe would then ignore the ones in the JSON.
frappe.query_reports["Sales Collection Report"] = {
	onload(report) {
		const defaults = {
			company: frappe.defaults.get_user_default("Company"),
			from_date: frappe.datetime.month_start(),
			to_date: frappe.datetime.get_today(),
		};
		// keep values that came with the link, e.g. from another page
		for (const [fieldname, value] of Object.entries(defaults)) {
			if (value && !report.get_filter_value(fieldname)) {
				report.set_filter_value(fieldname, value);
			}
		}
	},
};
