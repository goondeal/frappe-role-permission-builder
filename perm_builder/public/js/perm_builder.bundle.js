// Copyright (c) 2026, Ahmad Salamouny and contributors
// For license information, please see license.txt
//
// Shared UI for the Role Permissions Builder: Venn icons, the permissions
// diff view (builder preview, snapshot restore, compare), the goal picker,
// the compare dialog and the confirm-then-run dialog.

frappe.provide("perm_builder");

const esc = (v) => frappe.utils.escape_html(String(v ?? ""));

// --- Venn icons -------------------------------------------------------------
// Two circles: A (the result so far) on the left, B (the step's role) on
// the right. The filled area is what the step keeps.
const LENS = "M15 1.94A9 9 0 0 1 15 18.06A9 9 0 0 1 15 1.94Z";
const A_ONLY = "M15 1.94A9 9 0 1 0 15 18.06A9 9 0 0 1 15 1.94Z";
const B_ONLY = "M15 1.94A9 9 0 1 1 15 18.06A9 9 0 0 0 15 1.94Z";

perm_builder.venn = function (kind) {
    const fill = (d, o = 1) => `<path d="${d}" fill="currentColor" opacity="${o}"/>`;
    const ring = (cx) =>
        `<circle cx="${cx}" cy="10" r="9" fill="none" stroke="currentColor" stroke-width="1.3"/>`;
    const parts = {
        start: `<circle cx="11" cy="10" r="9" fill="currentColor"/>`,
        add: fill(A_ONLY) + fill(LENS) + fill(B_ONLY) + ring(11) + ring(19),
        keep_current: fill(A_ONLY) + fill(LENS) + fill(B_ONLY, 0.35) + ring(11) + ring(19),
        take_new: fill(A_ONLY, 0.35) + fill(LENS) + fill(B_ONLY) + ring(11) + ring(19),
        common: fill(LENS) + ring(11) + ring(19),
        remove_actions: fill(A_ONLY) + fill(LENS, 0.3) + ring(11) + ring(19),
        remove_doctypes: fill(A_ONLY) + ring(11) + ring(19),
        compare: fill(A_ONLY) + fill(B_ONLY, 0.45) + ring(11) + ring(19),
    }[kind];
    return `<svg class="pb-venn" viewBox="0 0 30 20" width="30" height="20" aria-hidden="true">${parts || ""}</svg>`;
};

// --- Step wording -----------------------------------------------------------

perm_builder.STEP = {
    Add: { kind: "add", verb: __("Add") },
    "Keep Only Common": { kind: "common", verb: __("Keep only what's also in") },
    "Remove Actions": { kind: "remove_actions", verb: __("Remove actions granted by") },
    "Remove Doctypes": { kind: "remove_doctypes", verb: __("Remove doctypes covered by") },
};

perm_builder.CONFLICT_TEXT = {
    "Combine Actions": __("combine actions on shared rules"),
    "Keep Current": __("keep current rules, only fill in new ones"),
    "Take New": __("its rules win on shared rules"),
};

perm_builder.PRESETS = [
    {
        key: "replace",
        title: __("Replace completely"),
        text: __("The role ends up with exactly the built permissions."),
        conflict: "Take New",
        leftover: "Delete",
        kind: "take_new",
    },
    {
        key: "update",
        title: __("Update, built rules win"),
        text: __("Built rules replace matching ones. Everything else stays."),
        conflict: "Take New",
        leftover: "Keep",
        kind: "take_new",
    },
    {
        key: "fill",
        title: __("Only add what's missing"),
        text: __("Existing rules stay untouched. New rules are added."),
        conflict: "Keep Current",
        leftover: "Keep",
        kind: "keep_current",
    },
    {
        key: "add",
        title: __("Add to it"),
        text: __("Built actions are added. Nothing is taken away."),
        conflict: "Combine Actions",
        leftover: "Keep",
        kind: "add",
    },
];

// --- Diff view ----------------------------------------------------------------

const FLAG_LABEL = (f) => __(frappe.unscrub(f));

function rule_label(row) {
    const bits = [];
    if (row.permlevel) bits.push(__("Level {0}", [row.permlevel]));
    if (row.if_owner) bits.push(__("Own documents only"));
    return `<div class="pb-dt">${esc(__(row.parent))}</div>${
        bits.length ? `<div class="pb-sub">${esc(bits.join(" · "))}</div>` : ""
    }`;
}

/**
 * Render a permissions table into `$el`.
 *  mode "diff":    data = {flags, rows:[{status, before, after}], summary, users, warnings}
 *  mode "compare": data = {flags, rows:[{status, a, b}], summary}, labels = {a, b}
 */
perm_builder.render_table = function ($el, data, opts = {}) {
    const mode = opts.mode || "diff";
    const state = { q: "", only_changes: true, limit: 300 };
    const flags = data.flags;
    const changed = (r) => (mode === "diff" ? r.status !== "unchanged" : r.status !== "same");

    const chips =
        mode === "diff"
            ? [
                  ["added", "+" + data.summary.added, __("new rules")],
                  ["removed", "−" + data.summary.removed, __("removed")],
                  ["changed", data.summary.changed, __("changed")],
                  ["unchanged", data.summary.unchanged, __("unchanged")],
              ]
            : [
                  ["only_a", data.summary.only_a, __("only in {0}", [opts.labels.a])],
                  ["only_b", data.summary.only_b, __("only in {0}", [opts.labels.b])],
                  ["changed", data.summary.differs, __("shared, different actions")],
                  ["unchanged", data.summary.same, __("identical")],
              ];

    const users =
        mode === "diff" && data.users != null
            ? `<span class="pb-users">${
                  data.users === 1
                      ? __("1 user has this role")
                      : __("{0} users have this role", [data.users])
              }</span>`
            : "";

    const warnings = (data.warnings || []).length
        ? `<details class="pb-warn" ${data.warnings.length <= 3 ? "open" : ""}>
               <summary>${esc(
                   data.warnings.length === 1
                       ? __("1 thing to check")
                       : __("{0} things to check", [data.warnings.length])
               )}</summary>
               <ul>${data.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>
           </details>`
        : "";

    $el.html(`
        <div class="pb-diff">
            <div class="pb-chips">
                ${chips
                    .map(
                        ([cls, n, label]) =>
                            `<span class="pb-chip pb-${cls}"><b>${esc(n)}</b> ${esc(label)}</span>`
                    )
                    .join("")}
                ${users}
            </div>
            ${warnings}
            <div class="pb-tools">
                <input type="search" class="form-control pb-search" placeholder="${esc(
                    __("Search doctypes")
                )}">
                <div class="pb-seg" role="group">
                    <button type="button" data-v="1" class="active">${esc(
                        mode === "diff" ? __("Changes only") : __("Differences only")
                    )}</button>
                    <button type="button" data-v="0">${esc(__("All rules"))}</button>
                </div>
                ${
                    mode === "diff"
                        ? `<span class="pb-legend"><i class="pb-c pb-gain">+</i>${esc(
                              __("gained")
                          )} <i class="pb-c pb-lose">−</i>${esc(__("lost"))} <i class="pb-c pb-keep">✓</i>${esc(
                              __("kept")
                          )}</span>`
                        : `<span class="pb-legend"><i class="pb-c pb-a">A</i>${esc(
                              opts.labels.a
                          )} <i class="pb-c pb-b">B</i>${esc(opts.labels.b)} <i class="pb-c pb-keep">✓</i>${esc(
                              __("both")
                          )}</span>`
                }
            </div>
            <div class="pb-scroll"><table class="pb-table">
                <thead><tr>
                    <th class="pb-th-dt">${esc(__("Document Type"))}</th>
                    <th>${esc(__("Status"))}</th>
                    ${flags.map((f) => `<th class="pb-th-flag"><span>${esc(FLAG_LABEL(f))}</span></th>`).join("")}
                </tr></thead>
                <tbody></tbody>
            </table></div>
            <div class="pb-more"></div>
        </div>`);

    const STATUS = {
        added: __("New"),
        removed: __("Removed"),
        changed: __("Changed"),
        unchanged: __("Unchanged"),
        only_a: __("Only {0}", [opts.labels?.a]),
        only_b: __("Only {0}", [opts.labels?.b]),
        differs: __("Different"),
        same: __("Same"),
    };

    const cell = (r, f) => {
        if (mode === "diff") {
            const b = r.before[f],
                a = r.after[f];
            if (a && b) return `<td><i class="pb-c pb-keep">✓</i></td>`;
            if (a) return `<td><i class="pb-c pb-gain" title="${esc(__("Gained", null, "Permission change"))}">+</i></td>`;
            if (b) return `<td><i class="pb-c pb-lose" title="${esc(__("Lost", null, "Permission change"))}">−</i></td>`;
            return `<td><i class="pb-c pb-none"></i></td>`;
        }
        const a = r.a[f],
            b = r.b[f];
        if (a && b) return `<td><i class="pb-c pb-keep">✓</i></td>`;
        if (a) return `<td><i class="pb-c pb-a">A</i></td>`;
        if (b) return `<td><i class="pb-c pb-b">B</i></td>`;
        return `<td><i class="pb-c pb-none"></i></td>`;
    };

    const draw = () => {
        const q = state.q.toLowerCase();
        const rows = data.rows.filter(
            (r) =>
                (!state.only_changes || changed(r)) &&
                (!q || String(r.parent).toLowerCase().includes(q) || __(r.parent).toLowerCase().includes(q))
        );
        const shown = rows.slice(0, state.limit);
        $el.find("tbody").html(
            shown
                .map(
                    (r) => `<tr class="pb-row-${r.status}">
                        <td class="pb-td-dt">${rule_label(r)}</td>
                        <td><span class="pb-pill pb-${r.status}">${esc(STATUS[r.status])}</span></td>
                        ${flags.map((f) => cell(r, f)).join("")}
                    </tr>`
                )
                .join("") ||
                `<tr><td colspan="${flags.length + 2}" class="pb-empty">${esc(
                    state.only_changes && !q
                        ? mode === "diff"
                            ? __("Applying this would not change anything.")
                            : __("The two roles have exactly the same permissions.")
                        : __("No rules match.")
                )}</td></tr>`
        );
        $el.find(".pb-more").html(
            rows.length > shown.length
                ? `<button type="button" class="btn btn-default btn-sm">${esc(
                      __("Show {0} more", [rows.length - shown.length])
                  )}</button>`
                : ""
        );
    };

    $el.find(".pb-search").on("input", function () {
        state.q = this.value.trim();
        state.limit = 300;
        draw();
    });
    $el.find(".pb-seg button").on("click", function () {
        $el.find(".pb-seg button").removeClass("active");
        $(this).addClass("active");
        state.only_changes = this.dataset.v === "1";
        draw();
    });
    $el.on("click", ".pb-more button", () => {
        state.limit += 300;
        draw();
    });
    draw();
};

// --- Plain-words list of the biggest changes ----------------------------------

perm_builder.describe_changes = function (data, max = 8) {
    const lines = [];
    for (const r of data.rows) {
        if (r.status === "unchanged") continue;
        const where = `<b>${esc(__(r.parent))}</b>${
            r.permlevel ? " " + esc(__("(level {0})", [r.permlevel])) : ""
        }${r.if_owner ? " " + esc(__("(own documents)")) : ""}`;
        if (r.status === "added") {
            const got = data.flags.filter((f) => r.after[f]).map(FLAG_LABEL);
            lines.push(["gain", __("Gets access to {0}: {1}", [where, esc(got.join(", "))])]);
        } else if (r.status === "removed") {
            lines.push(["lose", __("Loses all access to {0}", [where])]);
        } else {
            const gain = data.flags.filter((f) => r.after[f] && !r.before[f]).map(FLAG_LABEL);
            const lose = data.flags.filter((f) => !r.after[f] && r.before[f]).map(FLAG_LABEL);
            if (lose.length) lines.push(["lose", __("Loses {0} on {1}", [esc(lose.join(", ")), where])]);
            if (gain.length) lines.push(["gain", __("Gains {0} on {1}", [esc(gain.join(", ")), where])]);
        }
    }
    // Losses first: they are what breaks people's work.
    lines.sort((x, y) => (x[0] === y[0] ? 0 : x[0] === "lose" ? -1 : 1));
    const more = lines.length - max;
    return (
        `<ul class="pb-changes">${lines
            .slice(0, max)
            .map(([k, t]) => `<li class="pb-${k}-line">${t}</li>`)
            .join("")}</ul>` +
        (more > 0 ? `<div class="text-muted small">${esc(__("…and {0} more changes", [more]))}</div>` : "")
    );
};

// --- Confirm, then run (apply / restore) ------------------------------------------

perm_builder.confirm_and_run = function (frm, o) {
    frappe.call({ doc: frm.doc, method: o.preview_method, freeze: true }).then((r) => {
        const data = r.message;
        const s = data.summary;
        if (!s.added && !s.removed && !s.changed) {
            frappe.msgprint(__("Nothing to do: role {0} already has exactly these permissions.", [frm.doc.role]));
            return;
        }
        const d = new frappe.ui.Dialog({
            title: o.title,
            size: "large",
            fields: [{ fieldtype: "HTML", fieldname: "body" }],
            primary_action_label: o.run_label,
            primary_action() {
                d.hide();
                frappe
                    .call({ doc: frm.doc, method: o.run_method, freeze: true, freeze_message: __("Updating permissions…") })
                    .then((res) => perm_builder.show_done(frm, res.message));
            },
        });
        d.fields_dict.body.$wrapper.html(`
            <div class="pb-confirm">
                <p>${esc(o.intro)}</p>
                <div class="pb-chips">
                    <span class="pb-chip pb-added"><b>+${s.added}</b> ${esc(__("new rules"))}</span>
                    <span class="pb-chip pb-removed"><b>−${s.removed}</b> ${esc(__("removed"))}</span>
                    <span class="pb-chip pb-changed"><b>${s.changed}</b> ${esc(__("changed"))}</span>
                    <span class="pb-users">${esc(
                        data.users === 1 ? __("Affects 1 user") : __("Affects {0} users", [data.users])
                    )}</span>
                </div>
                <h6>${esc(__("What changes for {0}", [frm.doc.role]))}</h6>
                ${perm_builder.describe_changes(data)}
                ${
                    data.warnings.length
                        ? `<div class="pb-warn"><ul>${data.warnings
                              .map((w) => `<li>${esc(w)}</li>`)
                              .join("")}</ul></div>`
                        : ""
                }
                <p class="pb-safe">${perm_builder.venn("start")} ${esc(
                    __("The role's current permissions are saved as a snapshot first, so you can undo this.")
                )}</p>
            </div>`);
        d.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
        d.show();
    });
};

perm_builder.show_done = function (frm, res) {
    const d = new frappe.ui.Dialog({
        title: __("Permissions updated"),
        fields: [{ fieldtype: "HTML", fieldname: "body" }],
        primary_action_label: __("Done"),
        primary_action: () => d.hide(),
        secondary_action_label: __("Undo"),
        secondary_action() {
            d.hide();
            frappe.set_route("Form", "Role Permissions Snapshot", res.snapshot);
        },
    });
    d.fields_dict.body.$wrapper.html(
        `<p>${esc(
            __("Role {0}: {1} rules created, {2} updated, {3} deleted.", [
                frm.doc.role,
                res.created,
                res.updated,
                res.deleted,
            ])
        )}</p><p class="text-muted">${esc(
            __("To undo, open the snapshot taken just before and restore it.")
        )}</p>`
    );
    d.show();
    frm.reload_doc();
};

// --- Compare roles --------------------------------------------------------------

perm_builder.show_compare = function (role_a, role_b) {
    const d = new frappe.ui.Dialog({
        title: __("Compare roles"),
        size: "extra-large",
        fields: [
            { fieldtype: "Link", fieldname: "role_a", label: __("Role A"), options: "Role", default: role_a },
            { fieldtype: "Column Break" },
            { fieldtype: "Link", fieldname: "role_b", label: __("Role B"), options: "Role", default: role_b },
            { fieldtype: "Section Break" },
            { fieldtype: "HTML", fieldname: "result" },
        ],
    });
    const $out = d.fields_dict.result.$wrapper;
    const run = frappe.utils.debounce(() => {
        const a = d.get_value("role_a"),
            b = d.get_value("role_b");
        if (!a || !b) {
            $out.html(`<div class="pb-empty">${esc(__("Pick two roles to see what each can do that the other can't."))}</div>`);
            return;
        }
        $out.html(`<div class="pb-empty">${esc(__("Comparing…"))}</div>`);
        frappe.call("perm_builder.api.compare_roles", { role_a: a, role_b: b }).then((r) => {
            perm_builder.render_table($out, r.message, { mode: "compare", labels: { a, b } });
        });
    }, 300);
    d.fields_dict.role_a.df.onchange = run;
    d.fields_dict.role_b.df.onchange = run;
    d.show();
    run();
};

// --- Goal picker ----------------------------------------------------------------

perm_builder.GOALS = [
    {
        key: "clone",
        kind: "start",
        title: __("Clone a role"),
        text: __("Give a role exactly the permissions of another."),
    },
    {
        key: "combine",
        kind: "add",
        title: __("Combine roles"),
        text: __("One role with everything several roles can do."),
    },
    {
        key: "common",
        kind: "common",
        title: __("Find what roles share"),
        text: __("A base role with only what they all have in common."),
    },
    {
        key: "restrict",
        kind: "remove_actions",
        title: __("Restrict a role"),
        text: __("Take actions or whole doctypes away from a role."),
    },
    {
        key: "compare",
        kind: "compare",
        title: __("Compare roles"),
        text: __("See what each of two roles can do that the other can't."),
    },
];

perm_builder.show_goal_picker = function (frm) {
    const d = new frappe.ui.Dialog({
        title: __("What do you want to do?"),
        size: "large",
        fields: [{ fieldtype: "HTML", fieldname: "cards" }],
        secondary_action_label: __("Start from scratch"),
        secondary_action: () => d.hide(),
    });
    d.fields_dict.cards.$wrapper.html(
        `<div class="pb-goals">${perm_builder.GOALS.map(
            (g) => `<button type="button" class="pb-goal" data-goal="${g.key}">
                ${perm_builder.venn(g.kind)}
                <b>${esc(g.title)}</b><span>${esc(g.text)}</span>
            </button>`
        ).join("")}</div>`
    );
    d.fields_dict.cards.$wrapper.on("click", ".pb-goal", function () {
        d.hide();
        const goal = this.dataset.goal;
        if (goal === "compare") perm_builder.show_compare();
        else perm_builder.show_goal_form(frm, goal);
    });
    d.show();
};

const role_list = (fieldname, label, description) => ({
    fieldtype: "MultiSelectList",
    fieldname,
    label,
    reqd: 1,
    description,
    get_data: (txt) => frappe.db.get_link_options("Role", txt),
});

perm_builder.show_goal_form = function (frm, goal) {
    const target = {
        fieldtype: "Link",
        fieldname: "target",
        label: __("Role to update"),
        options: "Role",
        reqd: 1,
        description: __("Pick an existing role, or choose “Create a new Role” in the list."),
    };
    const spec = {
        clone: {
            title: __("Clone a role"),
            fields: [{ fieldtype: "Link", fieldname: "base", label: __("Copy permissions from"), options: "Role", reqd: 1 }, target],
            steps: (v) => [{ source_role: v.base }],
        },
        combine: {
            title: __("Combine roles"),
            fields: [
                role_list("roles", __("Roles to combine"), __("Pick two or more.")),
                {
                    fieldtype: "Select",
                    fieldname: "conflict",
                    label: __("When two roles define the same rule"),
                    options: [
                        { value: "Combine Actions", label: __("Combine their actions") },
                        { value: "Take New", label: __("The later role in the list wins") },
                        { value: "Keep Current", label: __("The earlier role in the list wins") },
                    ],
                    default: "Combine Actions",
                },
                target,
            ],
            min: 2,
            steps: (v) => v.roles.map((r) => ({ source_role: r, action_effect: "Add", on_conflict: v.conflict })),
        },
        common: {
            title: __("Find what roles share"),
            fields: [role_list("roles", __("Roles"), __("Pick two or more.")), target],
            min: 2,
            steps: (v) =>
                v.roles.map((r, i) => ({ source_role: r, action_effect: i ? "Keep Only Common" : "Add" })),
        },
        restrict: {
            title: __("Restrict a role"),
            fields: [
                { fieldtype: "Link", fieldname: "base", label: __("Start from"), options: "Role", reqd: 1 },
                role_list(
                    "roles",
                    __("Take away what these roles grant"),
                    __("Tip: keep a small role that holds just the risky actions, such as Delete or Cancel, and use it here.")
                ),
                {
                    fieldtype: "Select",
                    fieldname: "how",
                    label: __("Take away"),
                    options: [
                        { value: "Remove Actions", label: __("Only the actions they grant") },
                        { value: "Remove Doctypes", label: __("Every doctype they cover, completely") },
                    ],
                    default: "Remove Actions",
                },
                { ...target, description: __("Use the starting role itself to restrict it in place.") },
            ],
            steps: (v) => [{ source_role: v.base }, ...v.roles.map((r) => ({ source_role: r, action_effect: v.how }))],
        },
    }[goal];

    const d = new frappe.ui.Dialog({
        title: spec.title,
        fields: spec.fields,
        primary_action_label: __("Build preview"),
        primary_action(v) {
            if (spec.min && (v.roles || []).length < spec.min) {
                frappe.msgprint(__("Pick at least {0} roles.", [spec.min]));
                return;
            }
            const go = () => {
                d.hide();
                perm_builder.fill_builder(frm, v.target, spec.steps(v));
            };
            if (frm.is_new()) {
                frappe.db.exists("Role Permissions Builder", v.target).then((exists) => {
                    if (!exists) return go();
                    frappe.confirm(
                        __("Role {0} already has a builder. Open it instead?", [esc(v.target).bold()]),
                        () => {
                            d.hide();
                            frappe.set_route("Form", "Role Permissions Builder", v.target);
                        }
                    );
                });
            } else go();
        },
    });
    d.show();
};

perm_builder.fill_builder = function (frm, target, steps) {
    frm.set_value("role", target);
    frm.clear_table("source_roles");
    steps.forEach((s) => {
        frm.add_child("source_roles", {
            action_effect: "Add",
            on_conflict: "Combine Actions",
            if_owner_status: frm.doc.if_owner_status || "Both",
            perm_type: frm.doc.included_permissions_type || "Both",
            selected_levels: frm.doc.selected_levels || "",
            ...s,
        });
    });
    frm.set_value({ builder_behavior: "Take New", action_on_left_perms: "Delete" });
    frm.refresh_field("source_roles");
    frm.trigger("render_all");
};
