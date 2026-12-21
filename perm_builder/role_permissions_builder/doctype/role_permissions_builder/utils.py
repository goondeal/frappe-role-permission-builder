import re

import frappe
from frappe import _
from frappe.permissions import setup_custom_perms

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
# the same rule for the steps to mean anything, and the target role's
# existing permissions must be recognized as "already there" regardless of
# which source role originally produced the matching build result.
ROLE_KEY_FIELDS = ("parent", "permlevel", "if_owner")

# The fields fetched from DocPerm/Custom DocPerm: "role" and "name" plus the
# matching key plus every permission-type flag.
ROLE_PERMISSION_FIELDS = ("name", "role", *ROLE_KEY_FIELDS, *PERM_FLAGS)

# Actions that make no sense once a rule can't read the document any more.
# "select" (pick it in a Link field) is the only one that stands on its own.
READ_DEPENDENT_FLAGS = tuple(f for f in PERM_FLAGS if f not in ("select", "read"))

# Frappe's own dependencies between actions (see check_permission_dependency
# in frappe/core/doctype/doctype/doctype.py): (action, what it needs).
FLAG_DEPENDENCIES = (
    ("submit", "write"),
    ("cancel", "write"),
    ("amend", "write"),
    ("cancel", "submit"),
    ("import", "create"),
)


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
    return {flag: perm.get(flag) or 0 for flag in PERM_FLAGS}


def perm_key_to_dict(key, flags):
    """The inverse of get_perm_key/get_perm_flags: rebuild a flat perm dict
    (doctype/permlevel/if_owner + flags) from a permission key and its
    flags. Deliberately does not set "role" - the key doesn't carry one, so
    the caller attaches whichever role the dict is meant for."""
    perm_dict = dict(zip(ROLE_KEY_FIELDS, key, strict=True))
    for flag in PERM_FLAGS:
        perm_dict[flag] = flags.get(flag) or 0
    return perm_dict


def perm_map_to_list(perm_map):
    """A permission map as a JSON-safe list of flat dicts, sorted by key."""
    return [perm_key_to_dict(key, perm_map[key]) for key in sorted(perm_map)]


def perm_list_to_map(perm_list):
    """The inverse of perm_map_to_list."""
    perm_map = {}
    for perm in perm_list:
        add_perm_to_map(perm_map, perm)
    return perm_map


# --- Permission-flag set algebra -----------------------------------------

def union_perm_flags(perm1, perm2):
    """OR the flags of two permissions together: anything either side grants stays granted."""
    return {f: 1 if (perm1.get(f) or perm2.get(f)) else 0 for f in PERM_FLAGS}


def intersect_perm_flags(perm1, perm2):
    """AND the flags of two permissions together: only what both sides grant survives."""
    return {f: 1 if (perm1.get(f) and perm2.get(f)) else 0 for f in PERM_FLAGS}


def subtract_perm_flags(perm1, perm2):
    """Remove from `perm1` any flag that `perm2` grants."""
    return {f: 1 if (perm1.get(f) and not perm2.get(f)) else 0 for f in PERM_FLAGS}


def drop_orphaned_flags(before, after):
    """After actions were taken away from a rule (`before` -> `after`), also
    take away the actions that no longer make sense without them: everything
    but "select" once "read" is gone, and Frappe's own dependencies (no
    Submit/Cancel/Amend without Write, no Cancel without Submit, no Import
    without Create)."""
    flags = dict(after)
    if before.get("read") and not flags.get("read"):
        for flag in READ_DEPENDENT_FLAGS:
            flags[flag] = 0
    for flag, needs in FLAG_DEPENDENCIES:
        if flags.get(flag) and not flags.get(needs):
            flags[flag] = 0
    return flags


def find_flag_problems(flags):
    """Human-readable problems with one rule's flags, for preview warnings:
    actions granted without the action they depend on."""
    problems = []
    if not flags.get("read") and any(flags.get(f) for f in READ_DEPENDENT_FLAGS):
        problems.append(_("actions without Read"))
    for flag, needs in FLAG_DEPENDENCIES:
        if flags.get(flag) and not flags.get(needs):
            problems.append(_("{0} without {1}").format(_(flag.title()), _(needs.title())))
    return problems


def resolve_conflict(current, new, on_conflict):
    """The flags for a rule both sides define, per enums.Conflict. An empty
    `on_conflict` means the default, Combine Actions."""
    if not on_conflict or on_conflict == enums.Conflict.COMBINE.value:
        return union_perm_flags(current, new)
    if on_conflict == enums.Conflict.KEEP_CURRENT.value:
        return get_perm_flags(current)
    if on_conflict == enums.Conflict.TAKE_NEW.value:
        return get_perm_flags(new)
    frappe.throw(f"Invalid conflict option: {on_conflict}")


# --- Permission-map building/merging --------------------------------------

def add_perm_to_map(perm_map, perm):
    """Add `perm` to `perm_map`, unioning its flags into any existing entry
    for the same permission key."""
    key = get_perm_key(perm)
    flags = get_perm_flags(perm)
    perm_map[key] = union_perm_flags(perm_map[key], flags) if key in perm_map else flags


def merge_perm_maps(current, new, action_effect, on_conflict=None, notes=None):
    """Combine the result built so far (`current`) with one step's role
    (`new`) according to the step's action (see enums.ActionEffect):
        - Add: every rule from both. Rules both define are resolved by
          `on_conflict` (Combine Actions / Keep Current / Take New).
        - Keep Only Common: only rules both define, with the actions both grant.
        - Remove Actions: take away from `current` the actions `new` grants,
          plus the actions that depend on them. If `notes` is a list, each
          rule that lost dependent actions is appended as (key, [actions]).
        - Remove Doctypes: drop every rule on any doctype `new` covers.
    """
    if action_effect == enums.ActionEffect.ADD.value:
        result = dict(current)
        for key, flags in new.items():
            result[key] = (
                resolve_conflict(current[key], flags, on_conflict) if key in current
                else get_perm_flags(flags)
            )
        return result

    if action_effect == enums.ActionEffect.KEEP_COMMON.value:
        return {
            key: intersect_perm_flags(current[key], new[key])
            for key in current.keys() & new.keys()
        }

    if action_effect == enums.ActionEffect.REMOVE_ACTIONS.value:
        result = dict(current)
        for key, flags in new.items():
            if key in result:
                subtracted = subtract_perm_flags(result[key], flags)
                cascaded = drop_orphaned_flags(result[key], subtracted)
                if notes is not None:
                    extra = [f for f in PERM_FLAGS if subtracted[f] and not cascaded[f]]
                    if extra:
                        notes.append((key, extra))
                result[key] = cascaded
        return result

    if action_effect == enums.ActionEffect.REMOVE_DOCTYPES.value:
        doctypes = {key[0] for key in new}
        return {key: flags for key, flags in current.items() if key[0] not in doctypes}

    frappe.throw(f"Invalid action: {action_effect}")


def shake_perm_tree(perm_map):
    """Drop entries whose permission flags are all 0 - a permission with
    nothing granted isn't a permission worth keeping."""
    return {key: flags for key, flags in perm_map.items() if any(flags.values())}


# --- Reading permissions -------------------------------------------------

def build_source_role_filters(source_role_row):
    """Build the DocPerm/Custom DocPerm filters for a Source Role row, based
    on its Selected Levels / If Owner Status / Included & Excluded Doctype
    fields. Which role to filter by is deliberately not included here."""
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


def filter_perm_map(perm_map, source_role_row):
    """Apply a step's Refine filters to a permission map that didn't come
    from the database (a pasted or snapshotted set): the same filters
    build_source_role_filters gives the database."""
    row = source_role_row
    levels = set(row.selected_levels_tuple or ())

    def keep(key):
        doctype, level, if_owner = key
        if levels and level not in levels:
            return False
        if row.if_owner_status == "If Owner" and not if_owner:
            return False
        if row.if_owner_status == "If Not Owner" and if_owner:
            return False
        if row.included_doctype:
            return doctype == row.included_doctype
        return doctype != row.excluded_doctype

    return {k: v for k, v in perm_map.items() if keep(k)}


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


def get_doctypes_with_custom_perms():
    """Doctypes whose permissions have been customized. On these, Frappe
    ignores every standard DocPerm row, for every role."""
    return set(frappe.get_all("Custom DocPerm", pluck="parent", distinct=True))


def get_effective_perms_map(role, filters=None):
    """The permissions `role` actually has, the way Frappe resolves them
    (frappe.permissions.get_all_perms): Custom DocPerm rows on customized
    doctypes, standard DocPerm rows everywhere else."""
    customized = get_doctypes_with_custom_perms()
    perms = {}
    for perm in get_role_custom_permissions(role, filters):
        add_perm_to_map(perms, perm)
    for perm in get_role_std_permissions(role, filters):
        if perm.parent not in customized:
            add_perm_to_map(perms, perm)
    return perms


def get_role_permissions_map(source_role_row, filters):
    """The permission map contributed by one Source Role row: its role's
    standard rows, custom rows, or (Both) the permissions it actually has."""
    perm_type = source_role_row.perm_type or enums.PermType.BOTH.value
    if perm_type == enums.PermType.BOTH.value:
        return get_effective_perms_map(source_role_row.source_role, filters)

    rows = (
        get_role_std_permissions(source_role_row.source_role, filters)
        if perm_type == enums.PermType.STANDARD.value
        else get_role_custom_permissions(source_role_row.source_role, filters)
    )
    perms = {}
    for perm in rows:
        add_perm_to_map(perms, perm)
    return perms


def count_role_users(role):
    """How many enabled users have `role`."""
    users = frappe.get_all(
        "Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent", distinct=True)
    if not users:
        return 0
    return frappe.db.count("User", {"name": ("in", users), "enabled": 1})


# --- Planning a change to a role --------------------------------------------

def plan_role_perms(result, existing, on_conflict, leftover_action):
    """What the target role's permissions will be after applying `result`:
        - rules only in `result` are added;
        - rules in both are resolved by `on_conflict`, where "current" is the
          role as it is today and "new" is the built result;
        - rules only in `existing` are kept or deleted per `leftover_action`.
    """
    final = {}
    for key, flags in result.items():
        final[key] = (
            resolve_conflict(existing[key], flags, on_conflict) if key in existing
            else get_perm_flags(flags)
        )
    if leftover_action != enums.LeftoverAction.DELETE.value:
        for key, flags in existing.items():
            final.setdefault(key, get_perm_flags(flags))
    return shake_perm_tree(final)


def diff_perm_maps(before, after):
    """Every rule in `before` or `after`, with its status (added, removed,
    changed, unchanged) and both sets of flags - JSON-safe."""
    rows = []
    for key in sorted(before.keys() | after.keys()):
        old = get_perm_flags(before.get(key, {}))
        new = get_perm_flags(after.get(key, {}))
        if key not in before:
            status = "added"
        elif key not in after:
            status = "removed"
        elif old != new:
            status = "changed"
        else:
            status = "unchanged"
        rows.append({
            **dict(zip(ROLE_KEY_FIELDS, key, strict=True)),
            "status": status,
            "before": old,
            "after": new,
        })
    return rows


def summarize_diff(rows):
    summary = {"added": 0, "removed": 0, "changed": 0, "unchanged": 0}
    for row in rows:
        summary[row["status"]] += 1
    return summary


def find_plan_warnings(after, doctypes_to_customize):
    warnings = []
    if not after:
        warnings.append(_("The role will have no permissions at all."))
    for key in sorted(after):
        for problem in find_flag_problems(after[key]):
            where = (
                _("{0} (level {1}, own documents only)") if key[2] else _("{0} (level {1})")
            ).format(_(key[0]), key[1])
            warnings.append(_("{0}: {1}.").format(where, problem))
    if doctypes_to_customize:
        warnings.append(_(
            "{0} doctype(s) still use their standard permissions. Their permissions will be "
            "copied to Custom DocPerm first, the same way Role Permission Manager does, so "
            "other roles keep theirs."
        ).format(len(doctypes_to_customize)))
    return warnings


# --- Writing a role's permissions ------------------------------------------

def write_role_perms(role, before, after):
    """Change `role`'s permissions from `before` to `after` (both maps of the
    role's effective permissions), touching only the rules that differ.

    Only Custom DocPerm rows are ever written. A doctype that still uses its
    standard permissions is first customized with Frappe's own
    setup_custom_perms, which copies every role's standard rows to Custom
    DocPerm. Creating a Custom DocPerm without that would make Frappe ignore
    every other role's standard permissions on that doctype.

    Returns how many Custom DocPerm rows were created, updated and deleted.
    """
    summary = {"created": 0, "updated": 0, "deleted": 0}
    changed_keys = [
        key for key in before.keys() | after.keys()
        if get_perm_flags(before.get(key, {})) != get_perm_flags(after.get(key, {}))
    ]
    doctypes = sorted({key[0] for key in changed_keys})
    for doctype in doctypes:
        setup_custom_perms(doctype)

    for key in sorted(changed_keys):
        rows = frappe.get_all(
            "Custom DocPerm",
            filters={"role": role, **dict(zip(ROLE_KEY_FIELDS, key, strict=True))},
            pluck="name",
            order_by="creation asc",
        )
        if key in after:
            if rows:
                update_custom_perm(rows[0], get_perm_flags(after[key]))
                summary["updated"] += 1
                rows = rows[1:]
            else:
                create_perm_for_role(role, key, after[key])
                summary["created"] += 1
        for name in rows:
            delete_custom_perm(name)
            summary["deleted"] += 1

    for doctype in doctypes:
        frappe.clear_cache(doctype=doctype)
    return summary


def get_doctypes_to_customize(before, after):
    """Doctypes `write_role_perms` would have to customize first."""
    changed = {
        key[0] for key in before.keys() | after.keys()
        if get_perm_flags(before.get(key, {})) != get_perm_flags(after.get(key, {}))
    }
    return sorted(changed - get_doctypes_with_custom_perms())


def create_custom_perm(perm_dict):
    doc = frappe.new_doc("Custom DocPerm")
    doc.update({"parenttype": "DocType", "parentfield": "permissions", **perm_dict})
    return doc.insert(ignore_permissions=True)


def update_custom_perm(name, flags):
    doc = frappe.get_doc("Custom DocPerm", name)
    doc.update(flags)
    return doc.save(ignore_permissions=True)


def delete_custom_perm(name):
    frappe.delete_doc("Custom DocPerm", name, ignore_permissions=True)


def create_perm_for_role(target_role, key, flags):
    """Create a Custom DocPerm for `key`, attached to `target_role` (`key`
    never carries a role of its own - see ROLE_KEY_FIELDS) with the given flags."""
    perm_dict = perm_key_to_dict(key, flags)
    perm_dict["role"] = target_role
    return create_custom_perm(perm_dict)


# --- Snapshots -----------------------------------------------------------

def take_snapshot(role, reason, builder=None):
    """Save `role`'s current effective permissions so they can be restored."""
    perms = get_effective_perms_map(role)
    doc = frappe.get_doc({
        "doctype": "Role Permissions Snapshot",
        "role": role,
        "builder": builder,
        "reason": reason,
        "rule_count": len(perms),
        "permissions": frappe.as_json(perm_map_to_list(perms)),
    })
    doc.insert(ignore_permissions=True)
    return doc.name
