# Copyright (c) 2026, Ahmad Salamouny and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document

from . import utils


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
        """Run the recipe. The first step is always "start from": its role's
        permissions are the starting result, whatever its action says."""
        # A whitelisted call can load this document fresh from the DB
        # without ever running `before_validate`.
        self.set_permlevels()
        result = None
        for row in self.source_roles:
            if not row.source_role:
                continue
            role_perm_map = utils.get_role_permissions_map(
                row, utils.build_source_role_filters(row))
            result = (
                role_perm_map if result is None
                else utils.merge_perm_maps(result, role_perm_map, row.action_effect, row.on_conflict)
            )
        return utils.shake_perm_tree(result or {})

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
        }

    @frappe.whitelist()
    def apply_builder_result(self):
        """Apply the recipe to the target role. The role's current
        permissions are saved as a snapshot first, so this can be undone.

        Returns how many Custom DocPerm rows were created, updated and
        deleted, and the snapshot's name."""
        frappe.only_for("System Manager")
        before, after = self.plan()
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
