// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt
//
// Adds Copy Permissions to the Role form, for pasting on another site.

frappe.ui.form.on("Role", {
    refresh(frm) {
        if (frm.is_new() || !frappe.user.has_role("System Manager")) return;
        frm.add_custom_button(__("Copy Permissions"), () => perm_builder.show_copy_dialog(frm.doc.name));
    },
});
