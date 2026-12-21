# Copyright (c) 2026, Ahmad Salamouny and contributors
# For license information, please see license.txt
import frappe

from perm_builder.role_permissions_builder.doctype.role_permissions_builder import utils


@frappe.whitelist()
def compare_roles(role_a, role_b):
    """What each of two roles can do that the other can't, rule by rule.

    Every rule either role has comes back with both roles' flags, tagged
    "only_a", "only_b", "differs" or "same"."""
    frappe.only_for("System Manager")
    perms_a = utils.get_effective_perms_map(role_a)
    perms_b = utils.get_effective_perms_map(role_b)

    rows = []
    for key in sorted(perms_a.keys() | perms_b.keys()):
        a = utils.get_perm_flags(perms_a.get(key, {}))
        b = utils.get_perm_flags(perms_b.get(key, {}))
        if key not in perms_b:
            status = "only_a"
        elif key not in perms_a:
            status = "only_b"
        else:
            status = "same" if a == b else "differs"
        rows.append({**dict(zip(utils.ROLE_KEY_FIELDS, key, strict=True)), "status": status, "a": a, "b": b})

    summary = {"only_a": 0, "only_b": 0, "differs": 0, "same": 0}
    for row in rows:
        summary[row["status"]] += 1
    return {"flags": utils.PERM_FLAGS, "rows": rows, "summary": summary}


@frappe.whitelist()
def count_role_users(role):
    """How many enabled users have `role`."""
    frappe.only_for("System Manager")
    return utils.count_role_users(role)
