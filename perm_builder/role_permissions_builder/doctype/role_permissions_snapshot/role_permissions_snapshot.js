// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt

frappe.ui.form.on("Role Permissions Snapshot", {
    refresh(frm) {
        frm.disable_save();

        if (frm.doc.origin === "Imported") {
            // A paste is never written directly: it goes through a builder,
            // where whatever doesn't fit this site is reported first.
            frm.set_intro(
                __("Permissions pasted from {0}. Use them as a step in a builder to preview and apply them.", [
                    frm.doc.source_site,
                ]),
                "blue"
            );
            frm.add_custom_button(__("Use in New Builder"), () => {
                perm_builder.pending_step = {
                    source_type: "Pasted Permissions",
                    snapshot: frm.doc.name,
                    snapshot_label: frm.doc.label,
                };
                frappe.new_doc("Role Permissions Builder");
            }).addClass("btn-primary");
            return;
        }

        frm.add_custom_button(__("Restore This Snapshot"), () => {
            perm_builder.confirm_and_run(frm, {
                title: __("Restore {0}", [frm.doc.role]),
                intro: __("The role's permissions will be put back as they were when this snapshot was taken."),
                preview_method: "get_preview",
                run_method: "restore",
                run_label: __("Restore"),
            });
        }).addClass("btn-primary");
        frm.add_custom_button(__("Copy Permissions"), () => perm_builder.show_copy_dialog(frm.doc.role));
    },
});
