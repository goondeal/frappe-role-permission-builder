import frappe


def execute():
    """Move saved builders to the recipe wording.

    Steps: Union -> Add (Combine Actions), Intersection -> Keep Only Common,
    Difference -> Remove Actions.

    Apply: Override if Exist -> Take New + Delete (it always deleted leftover
    rules), Skip if Exist -> Keep Current (leftover choice unchanged),
    Merge with Exist -> Combine Actions + Keep (it always kept them).
    """
    for old, new in (
        ("Union", "Add"),
        ("Intersection", "Keep Only Common"),
        ("Difference", "Remove Actions"),
    ):
        frappe.db.sql(
            "update `tabSource Role` set action_effect=%s where action_effect=%s", (new, old))
    frappe.db.sql(
        "update `tabSource Role` set on_conflict='Combine Actions' "
        "where ifnull(on_conflict, '')=''")

    for old, new, leftover in (
        ("Override if Exist", "Take New", "Delete"),
        ("Skip if Exist", "Keep Current", None),
        ("Merge with Exist", "Combine Actions", "Keep"),
    ):
        if leftover:
            frappe.db.sql(
                "update `tabRole Permissions Builder` set builder_behavior=%s, "
                "action_on_left_perms=%s where builder_behavior=%s", (new, leftover, old))
        else:
            frappe.db.sql(
                "update `tabRole Permissions Builder` set builder_behavior=%s "
                "where builder_behavior=%s", (new, old))
    frappe.db.sql(
        "update `tabRole Permissions Builder` set action_on_left_perms='Keep' "
        "where ifnull(action_on_left_perms, '')=''")
