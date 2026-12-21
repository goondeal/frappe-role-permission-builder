// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt

frappe.ui.form.on("Role Permissions Snapshot", {
    refresh(frm) {
        frm.disable_save();
        frm.add_custom_button(__("Restore This Snapshot"), () => {
            perm_builder.confirm_and_run(frm, {
                title: __("Restore {0}", [frm.doc.role]),
                intro: __("The role's permissions will be put back as they were when this snapshot was taken."),
                preview_method: "get_preview",
                run_method: "restore",
                run_label: __("Restore"),
            });
        }).addClass("btn-primary");
    },
});
