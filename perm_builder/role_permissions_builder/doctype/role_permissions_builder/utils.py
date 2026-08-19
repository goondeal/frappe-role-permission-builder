import re

import frappe

from perm_builder.role_permissions_builder import enums

# The set of DocPerm/Custom DocPerm boolean permission fields this app deals with.
PERM_FLAGS = (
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
    "impersonate",
)

# The fields that identify *which* permission rule a row is. Deliberately
# excludes "role": permission maps get combined/diffed across rows that
# intentionally belong to *different* roles - two different source roles
# both granting (doctype X, permlevel 0, if_owner 0) must be recognized as
# the same rule for Union/Intersection/Difference to mean anything, and the
# target role's existing permissions must be recognized as "already there"
# regardless of which source role originally produced the matching build
# result. Including "role" here would make every one of those comparisons
# fail whenever the roles differ, which is precisely the common case.
ROLE_KEY_FIELDS = ("parent", "permlevel", "if_owner")

# The fields fetched from DocPerm/Custom DocPerm: "role" and "name" plus the
# matching key plus every permission-type flag. "role" is included for
# completeness/debugging even though it's not part of the matching key.
ROLE_PERMISSION_FIELDS = ("name", "role", *ROLE_KEY_FIELDS, *PERM_FLAGS)


# --- Parsing -----------------------------------------------------------

def parse_levels(levels_str):
    """Extract every integer found in `levels_str`, regardless of the
    separators used (spaces, commas, slashes, ...). An empty/missing string
    means "no level filter"."""
    return tuple(int(match) for match in re.findall(r"\d+", levels_str or ""))


# --- Permission key/flags -----------------------------------------------

def get_perm_key(perm):
    """The (doctype, permlevel, if_owner) tuple identifying which
    permission rule `perm` is, regardless of which role it belongs to."""
    return tuple(perm.get(field) for field in ROLE_KEY_FIELDS)


def get_perm_flags(perm):
    """The permission-type flags (read/write/create/...) of `perm`, as a
    plain dict, defaulting missing ones to 0."""
    return {flag: perm.get(flag, 0) for flag in PERM_FLAGS}


def perm_key_to_dict(key, flags):
    """The inverse of get_perm_key/get_perm_flags: rebuild a flat perm dict
    (doctype/permlevel/if_owner + flags) from a permission key and its
    flags. Deliberately does not set "role" - the key doesn't carry one, so
    the caller attaches whichever role the dict is meant for."""
    perm_dict = dict(zip(ROLE_KEY_FIELDS, key))
    for flag in PERM_FLAGS:
        perm_dict[flag] = flags.get(flag, 0)
    return perm_dict


# --- Permission-flag set algebra -----------------------------------------

def union_perm_flags(perm1, perm2):
    """OR the flags of two permissions together: anything either side grants stays granted."""
    return {f: perm1.get(f, 0) or perm2.get(f, 0) for f in PERM_FLAGS}


def intersect_perm_flags(perm1, perm2):
    """AND the flags of two permissions together: only what both sides grant survives."""
    return {f: perm1.get(f, 0) and perm2.get(f, 0) for f in PERM_FLAGS}


def subtract_perm_flags(perm1, perm2):
    """Remove from `perm1` any flag that `perm2` grants."""
    return {f: perm1.get(f, 0) and not perm2.get(f, 0) for f in PERM_FLAGS}


# --- Permission-map building/merging --------------------------------------

def add_perm_to_map(perm_map, perm):
    """Add `perm` to `perm_map`, unioning its flags into any existing entry
    for the same permission key."""
    key = get_perm_key(perm)
    flags = get_perm_flags(perm)
    perm_map[key] = union_perm_flags(perm_map[key], flags) if key in perm_map else flags


def merge_perm_maps(map1, map2, action_effect):
    """Combine `map2` into `map1` according to `action_effect` (see
    enums.ActionEffect):
        - Union: add map2's permissions, OR-ing flags where a key already exists.
        - Intersection: keep only keys granted by BOTH maps, AND-ing their flags.
        - Difference: for keys present in map1, AND-NOT map2's flags out of them.
    """
    if action_effect == enums.ActionEffect.UNION.value:
        result = dict(map1)
        for key, flags in map2.items():
            result[key] = union_perm_flags(result.get(key, {}), flags)
        return result

    if action_effect == enums.ActionEffect.INTERSECTION.value:
        # A key present in only one of the two maps has nothing to
        # intersect with, so it can't survive - unlike Union/Difference,
        # this can't be modeled as "start from map1 and adjust", since keys
        # map2 doesn't mention at all must be dropped too.
        return {
            key: intersect_perm_flags(map1[key], map2[key])
            for key in map1.keys() & map2.keys()
        }

    if action_effect == enums.ActionEffect.DIFFERENCE.value:
        # Only keys already in map1 can be affected; anything map2 grants
        # for a key map1 doesn't have has nothing to subtract from.
        result = dict(map1)
        for key, flags in map2.items():
            if key in result:
                result[key] = subtract_perm_flags(result[key], flags)
        return result

    frappe.throw(f"Invalid action effect: {action_effect}")


def shake_perm_tree(perm_map):
    """Drop entries whose permission flags are all 0 - a permission with
    nothing granted isn't a permission worth keeping."""
    return {key: flags for key, flags in perm_map.items() if any(flags.values())}


# --- Reading permissions for a source role --------------------------------

def build_source_role_filters(source_role_row):
    """Build the DocPerm/Custom DocPerm filters for a Source Role row, based
    on its Selected Levels / If Owner Status / Included & Excluded Doctype
    fields. Which role to filter by is deliberately not included here - it's
    passed separately to get_role_std_permissions/get_role_custom_permissions."""
    filters = {}
    if source_role_row.selected_levels_tuple:
        filters["permlevel"] = ("in", source_role_row.selected_levels_tuple)
    if source_role_row.if_owner_status == "If Owner":
        filters["if_owner"] = 1
    elif source_role_row.if_owner_status == "If Not Owner":
        filters["if_owner"] = 0
    if source_role_row.included_doctype:
        filters["parent"] = source_role_row.included_doctype
    elif source_role_row.excluded_doctype:
        filters["parent"] = ("!=", source_role_row.excluded_doctype)
    return filters


def get_role_std_permissions(role, filters=None):
    """Standard DocPerm rows for `role`, optionally narrowed by `filters`."""
    return frappe.get_all(
        "DocPerm",
        fields=ROLE_PERMISSION_FIELDS,
        filters={"role": role, **(filters or {})},
    )


def get_role_custom_permissions(role, filters=None):
    """Custom DocPerm rows for `role`, optionally narrowed by `filters`."""
    return frappe.get_all(
        "Custom DocPerm",
        fields=ROLE_PERMISSION_FIELDS,
        filters={"role": role, **(filters or {})},
    )


def get_role_permissions_map(source_role_row, filters):
    """The permission map contributed by one Source Role row: standard
    and/or custom permissions for its source role, filtered and merged
    according to its Included Permissions Type."""
    perms = {}
    if source_role_row.perm_type in {"Standard", "Both"}:
        for perm in get_role_std_permissions(source_role_row.source_role, filters):
            perms[get_perm_key(perm)] = get_perm_flags(perm)
    if source_role_row.perm_type in {"Custom", "Both"}:
        for perm in get_role_custom_permissions(source_role_row.source_role, filters):
            add_perm_to_map(perms, perm)
    return perms


# --- Diffing against a role's existing permissions ------------------------

def build_existing_perms_map(std_perms, custom_perms):
    """Group a role's existing standard + custom permissions by permission
    key, tagging each entry with its source ("std"/"custom") and document
    name so callers know what can safely be updated/deleted."""
    existing = {}
    for perm in std_perms:
        existing.setdefault(get_perm_key(perm), []).append({
            "name": perm.name,
            "perm_type": "std",
            **get_perm_flags(perm),
        })
    for perm in custom_perms:
        existing.setdefault(get_perm_key(perm), []).append({
            "name": perm.name,
            "perm_type": "custom",
            **get_perm_flags(perm),
        })
    return existing


def union_existing_entries(existing_list, result_flags):
    """OR the flags of every existing entry (std + custom) for a permission
    key together with the freshly built flags."""
    merged = {}
    for entry in existing_list:
        merged = union_perm_flags(merged, entry)
    return union_perm_flags(merged, result_flags)


# --- Custom DocPerm CRUD ---------------------------------------------------

def create_custom_perm(perm_dict):
    doc = frappe.new_doc("Custom DocPerm")
    doc.update(perm_dict)
    return doc.save()


def update_custom_perm(name, perm_dict):
    doc = frappe.get_doc("Custom DocPerm", name)
    doc.update(perm_dict)
    return doc.save()


def delete_custom_perm(name):
    frappe.delete_doc("Custom DocPerm", name)


def delete_std_perm(name):
    # Deletes a standard DocPerm row. Only ever called when the user has
    # explicitly opted in via "Handle Standard Permissions" - the row comes
    # back on the next migration since it's defined in the doctype's JSON.
    frappe.delete_doc("DocPerm", name)


def create_perm_for_role(target_role, key, flags):
    """Create a Custom DocPerm for `key`, attached to `target_role` (`key`
    never carries a role of its own - see ROLE_KEY_FIELDS) with the given flags."""
    perm_dict = dict(zip(ROLE_KEY_FIELDS, key))
    perm_dict["role"] = target_role
    perm_dict.update(flags)
    return create_custom_perm(perm_dict)


def delete_perm_entries(existing_list, delete_std=False):
    """Delete the Custom DocPerm rows in `existing_list`. Standard DocPerm
    rows are only removed when `delete_std` is explicitly enabled, since
    that permanently drops the doctype's built-in rule (it only comes back
    after the next migration). Returns the number of rows actually deleted."""
    deleted = 0
    for entry in existing_list:
        if entry["perm_type"] == "custom":
            delete_custom_perm(entry["name"])
            deleted += 1
        elif delete_std:
            delete_std_perm(entry["name"])
            deleted += 1
    return deleted


def update_or_create_custom_perm(target_role, key, existing_list, flags):
    """Write `flags` to the existing Custom DocPerm for this key, if there
    is one; otherwise create a new Custom DocPerm (standard rows are never
    edited directly). Returns True if an existing row was updated, False if
    a new one was created."""
    custom_entry = next(
        (entry for entry in existing_list if entry["perm_type"] == "custom"), None)
    if custom_entry:
        update_custom_perm(custom_entry["name"], flags)
        return True
    create_perm_for_role(target_role, key, flags)
    return False
