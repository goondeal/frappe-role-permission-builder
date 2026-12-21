# Copyright (c) 2026, Ahmad Salamouny and contributors
# For license information, please see license.txt
import json

import frappe
from frappe import _
from frappe.model.document import Document

from perm_builder.role_permissions_builder.doctype.role_permissions_builder import utils


class RolePermissionsSnapshot(Document):
    """A role's effective permissions at one moment, taken before the
    builder changes them, so the change can be undone."""

    def get_perm_map(self):
        return utils.perm_list_to_map(json.loads(self.permissions or "[]"))

    @frappe.whitelist()
    def get_preview(self):
        """What restoring would change, in the same shape as the builder's preview."""
        before = utils.get_effective_perms_map(self.role)
        after = self.get_perm_map()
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
    def restore(self):
        """Put the role's permissions back exactly as they were. The current
        permissions are snapshotted first, so a restore can be undone too."""
        frappe.only_for("System Manager")
        before = utils.get_effective_perms_map(self.role)
        undo = utils.take_snapshot(self.role, _("Before restoring snapshot {0}").format(self.name), self.builder)
        summary = utils.write_role_perms(self.role, before, self.get_perm_map())
        return {**summary, "snapshot": undo}
