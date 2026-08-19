// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt

frappe.ui.form.on("Role Permissions Builder", {
    refresh: function (frm) {
        // "Show Result" previews what applying the builder would produce,
        // rendered the same way Frappe shows a role's permissions when you
        // click it under a User's "Roles and Permissions" tab.
        frm.add_custom_button(__("Show Result"), function () {
            show_builder_result(frm);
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

function show_builder_result(frm) {
    // frappe.dom.freeze();
    frm.call("get_result_table")
        .then((r) => {
            render_result_dialog(frm.doc.role, r.message || []);
        })
        .finally(() => frappe.dom.unfreeze());
}

// Mirrors frappe.RoleEditor.show_permissions (frappe/public/js/frappe/roles_editor.js),
// the dialog shown when clicking a role under a User's "Roles and Permissions" tab,
// so the builder's result reads exactly like the permissions it's about to create.
function render_result_dialog(role, permissions) {
    const dialog = new frappe.ui.Dialog({ title: __(role) });
    dialog.$wrapper.find(".modal-dialog").css("width", "auto").css("max-width", "1200px");
    dialog.$wrapper.find(".modal-body").css("overflow", "overlay");

    const $body = $(dialog.body);
    const is_dark = document.documentElement.getAttribute("data-theme") === "dark";
    const header_bg_color = is_dark ? "bg-dark text-white" : "bg-light";

    if (!permissions.length) {
        $body.append(`<div class="text-muted text-center padding">
            ${__("Building from the current Source Roles would not grant role {0} any permissions.", [__(role)])}
        </div>`);
    } else {
        $body.append(`
            <div style="max-height:calc(100vh - 200px); overflow-y:auto;">
                <table class="user-perm">
                    <thead>
                        <tr>
                            <th class="sticky-top ${header_bg_color}"> ${__("Document Type")} </th>
                            <th class="sticky-top ${header_bg_color}"> ${__("Level")} </th>
                            <th class="sticky-top ${header_bg_color}"> ${__("If Owner")} </th>
                            ${frappe.perm.rights
                                .map(
                                    (p) =>
                                        `<th class="sticky-top ${header_bg_color}">${__(
                                            frappe.unscrub(p)
                                        )}</th>`
                                )
                                .join("")}
                        </tr>
                    </thead>
                    <tbody></tbody>
                </table>
            </div>
        `);
        permissions.forEach((perm) => {
            $body.find("tbody").append(`
                <tr>
                    <td>${__(perm.parent)}</td>
                    <td>${perm.permlevel}</td>
                    <td>${perm.if_owner ? frappe.utils.icon("check", "xs") : "-"}</td>
                    ${frappe.perm.rights
                        .map(
                            (p) =>
                                `<td class="text-muted bold">${
                                    perm[p] ? frappe.utils.icon("check", "xs") : "-"
                                }</td>`
                        )
                        .join("")}
                </tr>
            `);
        });
    }
    dialog.show();
}
