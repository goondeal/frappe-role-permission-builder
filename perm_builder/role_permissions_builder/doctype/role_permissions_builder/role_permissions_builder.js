// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt

frappe.ui.form.on("Role Permissions Builder", {
	// Create custom button called "Build Permissions" and call the method "build_permissions" when clicked
    refresh: function (frm) {
        frm.add_custom_button(__("Build Permissions"), function () {
            frm.call("build_permissions").then((r) => {
                if (r.message) {
                    frappe.msgprint(r.message.result);
                }
            });
        });

        // "Apply Builder Result" writes the computed permissions onto the
        // target role, so it's only offered on a saved document and always
        // gated behind a confirmation since it mutates live role permissions.
        if (!frm.is_new()) {
            frm.add_custom_button(__("Apply Builder Result"), function () {
                frappe.confirm(
                    __(
                        "This will create, update, or delete permission rules on role {0} according to the selected Builder Behavior ({1}). This action cannot be undone automatically. Continue?",
                        [frm.doc.role.bold(), frm.doc.builder_behavior]
                    ),
                    () => {
                        frappe.dom.freeze(__("Applying builder result..."));
                        frm.call("apply_builder_result")
                            .then((r) => {
                                const summary = r.message || {};
                                frappe.show_alert({
                                    message: __(
                                        "Applied to role {0}: {1} created, {2} updated, {3} deleted.",
                                        [
                                            frm.doc.role,
                                            summary.created || 0,
                                            summary.updated || 0,
                                            summary.deleted || 0,
                                        ]
                                    ),
                                    indicator: "green",
                                });
                            })
                            .always(() => frappe.dom.unfreeze());
                    }
                );
            }).addClass("btn-danger");
        }
    }
});
