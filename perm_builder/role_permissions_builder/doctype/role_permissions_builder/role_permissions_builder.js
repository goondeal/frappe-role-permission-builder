// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt

frappe.ui.form.on("Role Permissions Builder", {
	// Create custom button called "Build Permissions" and call the method "build_permissions" when clicked
    refresh: function (frm) {
        frm.add_custom_button("Build Permissions", function () {
            frm.call("build_permissions").then((r) => {
                if (r.message) {
                    frappe.msgprint(r.message.result);
                }
            });
        });
    }
});
