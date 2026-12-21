# Copyright (c) 2026, Ahmad Salamouny and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document

from perm_builder.role_permissions_builder import transfer

from . import utils


def rule_name(key):
    """A rule for people: "Sales Invoice (level 1, own documents only)"."""
    doctype, level, if_owner = key
    if if_owner:
        return _("{0} (level {1}, own documents only)").format(_(doctype), level)
    return _("{0} (level {1})").format(_(doctype), level)


class RolePermissionsBuilder(Document):
    """A recipe for a role's permissions: start from one role, then add,
    intersect or remove other roles step by step (the Source Roles table),
    and apply the result to the target role."""

    def before_validate(self):
        self.set_permlevels()

    def set_permlevels(self):
        # Parse each step's "Selected Levels" text into a tuple of permlevel
        # integers, used to filter which permissions are pulled.
        for row in self.source_roles:
            row.selected_levels_tuple = utils.parse_levels(row.selected_levels)

    def build_permissions(self):
        """Run the recipe. The first step is always "start from": its
        permissions are the starting result, whatever its action says.

        Everything worth telling the user about the run is collected in
        `self.build_issues` (see add_issue); an issue of level "block" means
        the result must not be applied."""
        # A whitelisted call can load this document fresh from the DB
        # without ever running `before_validate`.
        self.set_permlevels()
        self.build_issues = []
        result = None
        for row in self.source_roles:
            step_map = self.get_step_permissions(row)
            if step_map is None:
                continue
            if result is None:
                result = step_map
                continue
            cascade = []
            result = utils.merge_perm_maps(
                result, step_map, row.action_effect, row.on_conflict, notes=cascade)
            if cascade:
                self.add_issue(
                    "info", row.idx,
                    _("Step {0} also removed the actions that depend on the removed ones.").format(row.idx),
                    [_("{0}: {1}").format(rule_name(key), ", ".join(_(f.title()) for f in flags))
                     for key, flags in cascade])

        result = result or {}
        emptied = sorted(k for k, flags in result.items() if not any(flags.values()))
        if emptied:
            self.add_issue(
                "info", None, _("Rules left with no actions were dropped."),
                [rule_name(k) for k in emptied])
        return utils.shake_perm_tree(result)

    def get_step_permissions(self, row):
        """The permission map one step contributes, or None for an empty row."""
        if row.source_type == "Pasted Permissions":
            if not row.snapshot:
                return None
            return self.get_snapshot_step_permissions(row)
        if not row.source_role:
            return None
        return utils.get_role_permissions_map(row, utils.build_source_role_filters(row))

    def get_snapshot_step_permissions(self, row):
        snapshot = frappe.get_doc("Role Permissions Snapshot", row.snapshot)
        perm_map = utils.filter_perm_map(snapshot.get_perm_map(), row)
        report = transfer.check_against_site(perm_map, snapshot.get_source_info().get("doctypes"))
        fitted, _blocked = transfer.fit_to_site(
            perm_map, report, row.skip_missing_doctypes, row.skip_unsupported_actions)

        if report["missing"]:
            items = [_("{0} ({1})").format(dt, why) for dt, why in report["missing"].items()]
            if row.skip_missing_doctypes:
                self.add_issue("info", row.idx, _("Step {0}: skipping {1} doctype(s) that don't exist on this site.").format(row.idx, len(items)), items)
            else:
                self.add_issue(
                    "block", row.idx,
                    _("Step {0}: {1} doctype(s) don't exist on this site.").format(row.idx, len(items)), items,
                    _("Tick “Skip Doctypes That Don't Exist Here” on step {0} to continue without them.").format(row.idx))
        if report["unsupported"]:
            items = [
                _("{0}: {1}").format(dt, "; ".join(
                    _("{0} ({1})").format(_(f.title()), why) for f, why in bad.items()))
                for dt, bad in report["unsupported"].items()
            ]
            if row.skip_unsupported_actions:
                self.add_issue("info", row.idx, _("Step {0}: skipping actions this site doesn't support.").format(row.idx), items)
            else:
                self.add_issue(
                    "block", row.idx,
                    _("Step {0}: some actions aren't supported by these doctypes on this site.").format(row.idx), items,
                    _("Tick “Skip Actions This Site Doesn't Support” on step {0} to drop only those actions.").format(row.idx))
        if report["levels"] and snapshot.origin == "Imported":
            self.add_issue(
                "warn", row.idx,
                _("Step {0}: permission levels may protect different fields on this site than on the source site.").format(row.idx),
                [_("{0}: level {1}").format(dt, ", ".join(map(str, lv))) for dt, lv in report["levels"].items()])
        return fitted

    def add_issue(self, level, step, title, items=None, fix=None):
        self.build_issues.append(
            {"level": level, "step": step, "title": title, "items": items or [], "fix": fix})

    @property
    def blocked(self):
        return any(i["level"] == "block" for i in getattr(self, "build_issues", []))

    def plan(self):
        """The target role's permissions before and after applying."""
        before = utils.get_effective_perms_map(self.role)
        after = utils.plan_role_perms(
            self.build_permissions(), before, self.builder_behavior, self.action_on_left_perms)
        return before, after

    @frappe.whitelist()
    def get_preview(self):
        """Everything the live preview shows: each rule of the target role
        before and after applying, a summary, how many users have the role,
        and warnings. Works on unsaved documents too."""
        if not self.role:
            return None
        before, after = self.plan()
        rows = utils.diff_perm_maps(before, after)
        return {
            "flags": utils.PERM_FLAGS,
            "rows": rows,
            "summary": utils.summarize_diff(rows),
            "users": utils.count_role_users(self.role),
            "warnings": utils.find_plan_warnings(
                after, utils.get_doctypes_to_customize(before, after)),
            "issues": self.build_issues,
            "blocked": self.blocked,
        }

    @frappe.whitelist()
    def apply_builder_result(self):
        """Apply the recipe to the target role. The role's current
        permissions are saved as a snapshot first, so this can be undone.

        Returns how many Custom DocPerm rows were created, updated and
        deleted, and the snapshot's name."""
        frappe.only_for("System Manager")
        before, after = self.plan()
        if self.blocked:
            frappe.throw(
                "<br>".join(
                    frappe.bold(i["title"]) + (" " + i["fix"] if i["fix"] else "")
                    for i in self.build_issues if i["level"] == "block"),
                title=_("This recipe can't be applied yet"))
        snapshot = utils.take_snapshot(self.role, _("Before applying builder {0}").format(self.name), self.name)
        summary = utils.write_role_perms(self.role, before, after)
        return {**summary, "snapshot": snapshot}

    @frappe.whitelist()
    def get_last_snapshot(self):
        """The newest snapshot this builder took, if any."""
        return frappe.db.get_value(
            "Role Permissions Snapshot",
            {"builder": self.name, "role": self.role},
            ["name", "creation"],
            as_dict=True,
            order_by="creation desc",
        )
