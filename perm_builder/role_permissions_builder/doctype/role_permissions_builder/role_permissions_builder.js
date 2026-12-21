// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt
//
// The builder reads as a recipe: start from a role, add / intersect /
// remove other roles step by step, then apply the result to the target
// role. A live preview shows what applying would change. The shared UI
// lives in public/js/perm_builder.bundle.js.

(() => {
const esc = (v) => frappe.utils.escape_html(String(v ?? ""));

frappe.ui.form.on("Role Permissions Builder", {
    setup(frm) {
        frm.pb_preview_seq = 0;
        frm.pb_schedule_preview = frappe.utils.debounce(() => load_preview(frm), 450);
    },

    refresh(frm) {
        frm.trigger("render_all");

        frm.add_custom_button(__("Compare Roles"), () => {
            const rows = frm.doc.source_roles || [];
            perm_builder.show_compare(frm.doc.role, rows.length ? rows[0].source_role : undefined);
        });

        frm.add_custom_button(__("Paste Permissions"), () => perm_builder.show_paste_dialog(frm), __("Copy / Paste"));
        frm.add_custom_button(
            __("Copy Permissions"),
            () => perm_builder.show_copy_dialog(frm.doc.role),
            __("Copy / Paste")
        );

        if (frm.is_new()) {
            frm.add_custom_button(__("Start From a Goal"), () => perm_builder.show_goal_picker(frm));
            // Opened from a pasted snapshot's "Use in New Builder".
            if (perm_builder.pending_step) {
                const step = perm_builder.pending_step;
                perm_builder.pending_step = null;
                frm.pb_goal_shown = true;
                perm_builder.fill_builder(frm, step.target || "", [step]);
                return;
            }
            if (!(frm.doc.source_roles || []).length && !frm.pb_goal_shown) {
                frm.pb_goal_shown = true;
                perm_builder.show_goal_picker(frm);
            }
            return;
        }

        frm.add_custom_button(__("Apply to Role"), () => apply(frm)).addClass("btn-primary");

        if (perm_builder.pending_append) {
            const step = perm_builder.pending_append;
            perm_builder.pending_append = null;
            frm.add_child("source_roles", { action_effect: "Add", on_conflict: "Combine Actions", ...step });
            frm.refresh_field("source_roles");
            frm.dirty();
            frm.trigger("render_all");
        }

        frm.add_custom_button(
            __("Undo Last Apply"),
            () => {
                frm.call("get_last_snapshot").then((r) => {
                    if (!r.message) {
                        frappe.msgprint(__("This builder hasn't been applied yet, so there is nothing to undo."));
                        return;
                    }
                    frappe.set_route("Form", "Role Permissions Snapshot", r.message.name);
                });
            },
            __("Snapshots")
        );
        frm.add_custom_button(
            __("All Snapshots of This Role"),
            () => frappe.set_route("List", "Role Permissions Snapshot", { role: frm.doc.role }),
            __("Snapshots")
        );
    },

    render_all(frm) {
        render_role_users(frm);
        render_recipe(frm);
        render_presets(frm);
        frm.pb_schedule_preview();
    },

    role(frm) {
        frm.trigger("render_all");
    },
    builder_behavior(frm) {
        render_recipe(frm);
        render_presets(frm);
        frm.pb_schedule_preview();
    },
    action_on_left_perms(frm) {
        frm.trigger("builder_behavior");
    },
});

const STEP_FIELDS = [
    "source_type",
    "snapshot",
    "skip_missing_doctypes",
    "skip_unsupported_actions",
    "source_role",
    "action_effect",
    "on_conflict",
    "selected_levels",
    "if_owner_status",
    "perm_type",
    "included_doctype",
    "excluded_doctype",
];
const step_changed = (frm) => {
    render_recipe(frm);
    frm.pb_schedule_preview();
};
frappe.ui.form.on(
    "Source Role",
    Object.assign(
        Object.fromEntries(STEP_FIELDS.map((f) => [f, step_changed])),
        {
            source_roles_add(frm, cdt, cdn) {
                // New steps take the builder's defaults.
                const row = locals[cdt][cdn];
                if (frm.doc.selected_levels && !row.selected_levels) row.selected_levels = frm.doc.selected_levels;
                if (frm.doc.if_owner_status) row.if_owner_status = frm.doc.if_owner_status;
                if (frm.doc.included_permissions_type) row.perm_type = frm.doc.included_permissions_type;
                frm.refresh_field("source_roles");
                step_changed(frm);
            },
            source_roles_remove: step_changed,
            source_roles_move: step_changed,
        }
    )
);

// --- Target role --------------------------------------------------------------

function render_role_users(frm) {
    const $w = frm.get_field("role_users_html").$wrapper;
    if (!frm.doc.role) {
        $w.html("");
        return;
    }
    frappe.xcall("perm_builder.api.count_role_users", { role: frm.doc.role }).then((n) => {
        $w.html(
            `<div class="text-muted small" style="padding-top:28px">${esc(
                n === 1 ? __("1 active user has this role.") : __("{0} active users have this role.", [n])
            )}</div>`
        );
    });
}

// --- Recipe -------------------------------------------------------------------

function refine_text(row) {
    const bits = [];
    if (row.selected_levels) bits.push(__("levels {0}", [row.selected_levels]));
    if (row.if_owner_status === "If Owner") bits.push(__("own-documents rules only"));
    if (row.if_owner_status === "If Not Owner") bits.push(__("all-documents rules only"));
    if (row.perm_type === "Standard") bits.push(__("standard rules only"));
    if (row.perm_type === "Custom") bits.push(__("custom rules only"));
    if (row.source_type === "Pasted Permissions") {
        if (row.skip_missing_doctypes) bits.push(__("skipping doctypes missing here"));
        if (row.skip_unsupported_actions) bits.push(__("skipping unsupported actions"));
    }
    if (row.included_doctype) bits.push(__("only {0}", [row.included_doctype]));
    else if (row.excluded_doctype) bits.push(__("except {0}", [row.excluded_doctype]));
    return bits.join(" · ");
}

function render_recipe(frm) {
    const $w = frm.get_field("recipe_html").$wrapper;
    const rows = frm.doc.source_roles || [];
    if (!rows.length) {
        $w.html(
            `<div class="pb-recipe-empty">${esc(
                __("Add a step below. The first step is the role you start from.")
            )}</div>`
        );
        return;
    }
    const role = (r) =>
        r.source_type === "Pasted Permissions"
            ? `<b>${esc(
                  r.snapshot_label || r.snapshot
                      ? __("pasted {0}", [r.snapshot_label || r.snapshot])
                      : __("(pick pasted permissions)")
              )}</b>`
            : `<b>${esc(r.source_role || __("(pick a role)"))}</b>`;
    const lines = rows.map((r, i) => {
        let kind, say;
        if (i === 0) {
            kind = "start";
            say = __("Start from {0}", [role(r)]);
        } else {
            const step = perm_builder.STEP[r.action_effect] || perm_builder.STEP.Add;
            kind = step.kind;
            say = `${esc(step.verb)} ${role(r)}`;
            if (r.action_effect === "Add") {
                const c = r.on_conflict || "Combine Actions";
                if (c === "Keep Current") kind = "keep_current";
                if (c === "Take New") kind = "take_new";
                say += ` <span class="text-muted">(${esc(perm_builder.CONFLICT_TEXT[c])})</span>`;
            }
        }
        const refine = refine_text(r);
        return `<button type="button" class="pb-step" data-idx="${i}">
            ${perm_builder.venn(kind)}
            <span class="pb-say">${say}${refine ? `<span class="pb-refine">${esc(refine)}</span>` : ""}</span>
            <span class="pb-n">${i + 1}</span>
        </button>`;
    });

    const preset = current_preset(frm);
    lines.push(`<div class="pb-step pb-apply" style="cursor:default">
        ${perm_builder.venn(preset ? preset.kind : "add")}
        <span class="pb-say">${__("Apply to {0}", [`<b>${esc(frm.doc.role || __("(pick the target role)"))}</b>`])}
            <span class="text-muted">· ${esc(preset ? preset.title : __("custom"))}</span></span>
        <span></span>
    </div>`);

    $w.html(`<div class="pb-recipe">${lines.join("")}</div>`);
    $w.find(".pb-step[data-idx]").on("click", function () {
        const grid_row = frm.fields_dict.source_roles.grid.grid_rows[+this.dataset.idx];
        grid_row && grid_row.toggle_view(true);
    });
}

// --- Apply presets ------------------------------------------------------------

function current_preset(frm) {
    return perm_builder.PRESETS.find(
        (p) => p.conflict === frm.doc.builder_behavior && p.leftover === frm.doc.action_on_left_perms
    );
}

function render_presets(frm) {
    const $w = frm.get_field("apply_presets_html").$wrapper;
    const active = current_preset(frm);
    $w.html(`
        <div class="pb-presets" role="radiogroup" aria-label="${esc(__("How to apply"))}">
            ${perm_builder.PRESETS.map(
                (p) => `<button type="button" role="radio" aria-checked="${p === active}"
                    class="pb-preset ${p === active ? "active" : ""}" data-key="${p.key}">
                    <b>${perm_builder.venn(p.kind)} ${esc(p.title)}</b><span>${esc(p.text)}</span>
                </button>`
            ).join("")}
        </div>
        ${
            active
                ? ""
                : `<div class="pb-custom-note">${esc(
                      __("Custom combination of the two options below.")
                  )}</div>`
        }`);
    $w.find(".pb-preset").on("click", function () {
        const p = perm_builder.PRESETS.find((x) => x.key === this.dataset.key);
        frm.set_value({ builder_behavior: p.conflict, action_on_left_perms: p.leftover });
    });
}

// --- Live preview ---------------------------------------------------------------

function load_preview(frm) {
    const $w = frm.get_field("preview_html").$wrapper;
    const rows = (frm.doc.source_roles || []).filter((r) =>
        r.source_type === "Pasted Permissions" ? r.snapshot : r.source_role
    );
    if (!frm.doc.role || !rows.length) {
        $w.html(
            `<div class="pb-empty">${esc(
                __("Pick the target role and at least one step to see what would change.")
            )}</div>`
        );
        return;
    }
    const seq = ++frm.pb_preview_seq;
    $w.addClass("pb-preview-loading");
    frappe
        .call({ doc: frm.doc, method: "get_preview" })
        .then((r) => {
            if (seq !== frm.pb_preview_seq || !r.message) return;
            perm_builder.render_table($w, r.message, { mode: "diff" });
        })
        .always(() => seq === frm.pb_preview_seq && $w.removeClass("pb-preview-loading"));
}

// --- Apply -------------------------------------------------------------------------

function apply(frm) {
    const go = () =>
        perm_builder.confirm_and_run(frm, {
            title: __("Apply to {0}", [frm.doc.role]),
            intro: __("These are the changes to role {0}.", [frm.doc.role]),
            preview_method: "get_preview",
            run_method: "apply_builder_result",
            run_label: __("Apply changes"),
        });
    // Apply what's saved, so the recipe on record is the one that ran.
    if (frm.is_dirty()) frm.save().then(go);
    else go();
}
})();
