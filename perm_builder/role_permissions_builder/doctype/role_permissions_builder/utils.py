import frappe


excluded_fields = {
    "creation",
    "modified",
    "modified_by",
    "owner",
    "docstatus",
    "parenttype",
    "idx",
    "_user_tags",
    "_comments",
    "_assignments",
    "_liked_by",
    "_seen_by",
}

PERM_FIELDS = [
    "parent",
    "role",
    "permlevel",
    "if_owner",

    "select",
    "read",
    "write",
    "create",
    "delete",
    "submit",
    "cancel",
    "amend",
    "mask",
    "report",
    "export",
    "import",
    "share",
    "print",
    "email",
]

def get_role_std_permissions(role, filters):
    return frappe.get_all(
        "DocPerm",
        filters={"role": role, **filters},
        fields=PERM_FIELDS,
    )

def get_role_custom_permissions(role, filters):
    return frappe.get_all(
        "Custom DocPerm",
        filters={"role": role, **filters},
        fields=PERM_FIELDS,
    )


# custom_accounts_school_perms = frappe.get_all(
#     "Custom DocPerm",
#     filters={"role": "Accounts School"},
#     fields=PERM_FIELDS,
# )

# custom_accounts_school_perms_dict = {
#     (d.parent, d.role, d.permlevel, d.if_owner): d for d in custom_accounts_school_perms}

# for docperm in std_accounts_user_perms:
#     role = "Accounts School"
#     key = (docperm.parent, role, docperm.permlevel, docperm.if_owner)
#     if key in custom_accounts_school_perms_dict:
#         continue
#     # create custom docperm
#     custom_docperm = frappe.new_doc("Custom DocPerm")
#     custom_docperm.update(docperm)
#     custom_docperm.role = role
#     custom_docperm.save()
#     custom_accounts_school_perms_dict[key] = custom_docperm

# std_accounts_user_perms = [
#     {f: d[f] for f in d if f not in excluded_fields} for d in std_accounts_user_perms]


def merge_perm_dicts(dict1, dict2):
    result = {}
    for key, value in dict1.items():
        result[key] = value
    for key, value in dict2.items():
        if key in result:
            for field in PERM_FIELDS:
                if field not in {"parent", "role", "permlevel", "if_owner"}:
                    result[key][field] = max(result[key][field], value[field])
        else:
            result[key] = value
    return result
