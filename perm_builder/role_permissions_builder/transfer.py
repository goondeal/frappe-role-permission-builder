# Copyright (c) 2026, Ahmad Salamouny and contributors
# For license information, please see license.txt
"""Copying a role's permissions from one site and pasting them on another.

The copied text is readable JSON:

    {
      "format": "perm_builder/role-permissions",
      "version": 1,
      "role": "Accounts User",
      "site": "erp.example.com",
      "exported_at": "2026-12-21 10:00:00",
      "apps": {"frappe": "16.25.0", "erpnext": "16.3.0"},
      "doctypes": {"Journal Entry": {"app": "erpnext", "custom": 0}},
      "rules": [{"doctype": "Journal Entry", "level": 0, "if_owner": 0,
                 "actions": ["read", "write", "submit"]}],
      "checksum": "<sha256 of the rules>"
    }

A paste is never written to a role directly. It is stored as an imported
Role Permissions Snapshot and used as a builder step, so the preview, the
confirmation and undo all apply. Whatever doesn't fit this site is
reported, and blocks the build unless the step opts into skipping it.
"""
import hashlib
import json

import frappe
from frappe import _
from frappe.utils import now

from perm_builder.role_permissions_builder.doctype.role_permissions_builder import utils

FORMAT = "perm_builder/role-permissions"
VERSION = 1


# --- Copy -------------------------------------------------------------------

def rules_checksum(rules):
    canonical = json.dumps(rules, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def perm_map_to_rules(perm_map):
    return [
        {
            "doctype": key[0],
            "level": key[1],
            "if_owner": key[2],
            "actions": [f for f in utils.PERM_FLAGS if perm_map[key].get(f)],
        }
        for key in sorted(perm_map)
    ]


def rules_to_perm_map(rules):
    return {
        (r["doctype"], int(r.get("level") or 0), int(r.get("if_owner") or 0)):
            {f: 1 if f in r.get("actions", []) else 0 for f in utils.PERM_FLAGS}
        for r in rules
    }


def get_app_versions():
    versions = {}
    for app in frappe.get_installed_apps():
        try:
            versions[app] = frappe.get_attr(app + ".__version__")
        except Exception:
            versions[app] = None
    return versions


def get_doctype_origins(doctypes):
    """For each doctype: the app it comes from and whether it's custom, so
    the target site can say *why* a doctype is missing."""
    rows = frappe.get_all(
        "DocType",
        filters={"name": ("in", list(doctypes))},
        fields=["name", "module", "custom"],
    ) if doctypes else []
    module_apps = dict(frappe.get_all("Module Def", fields=["name", "app_name"], as_list=True))
    return {
        r.name: {"app": module_apps.get(r.module), "module": r.module, "custom": r.custom}
        for r in rows
    }


def export_role(role, modules=None):
    """The copy of `role`'s effective permissions, optionally only for the
    doctypes of some modules."""
    perm_map = utils.get_effective_perms_map(role)
    if modules:
        in_modules = set(frappe.get_all(
            "DocType", filters={"module": ("in", modules)}, pluck="name"))
        perm_map = {k: v for k, v in perm_map.items() if k[0] in in_modules}
    rules = perm_map_to_rules(utils.shake_perm_tree(perm_map))
    return {
        "format": FORMAT,
        "version": VERSION,
        "role": role,
        "site": frappe.local.site,
        "exported_at": now(),
        "apps": get_app_versions(),
        "doctypes": get_doctype_origins({r["doctype"] for r in rules}),
        "rules": rules,
        "checksum": rules_checksum(rules),
    }


# --- Paste ------------------------------------------------------------------

def parse(text):
    """Parse and verify pasted text. Throws with a plain explanation if it
    isn't a copy made by this app, comes from a newer version, or was cut
    short or edited."""
    try:
        data = json.loads(text or "")
    except ValueError:
        frappe.throw(_("This isn't a permissions copy. Paste the whole text you copied, from the first { to the last }."))
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        frappe.throw(_("This isn't a permissions copy made by Role Permissions Builder."))
    if int(data.get("version") or 0) > VERSION:
        frappe.throw(_("This copy was made by a newer version of Role Permissions Builder. Update the app on this site first."))
    rules = data.get("rules")
    if not isinstance(rules, list):
        frappe.throw(_("The copy has no permission rules."))
    if data.get("checksum") != rules_checksum(rules):
        frappe.throw(_("The copy was cut short or edited after copying. Copy it again from the source site."))
    return data


def unsupported_actions(doctype):
    """Actions this site's `doctype` can't have, with the reason, the way
    Frappe validates permissions (validate_permissions in doctype.py)."""
    meta = frappe.get_meta(doctype)
    out = {}
    if not meta.is_submittable:
        for f in ("submit", "cancel", "amend"):
            out[f] = _("not submittable here")
    if meta.issingle:
        for f in ("report", "import", "export"):
            out[f] = _("a single doctype here")
    elif not meta.allow_import:
        out["import"] = _("import isn't allowed here")
    return out


def check_against_site(perm_map, origins=None):
    """What in `perm_map` doesn't fit this site:
        missing:     {doctype: reason}
        unsupported: {doctype: {action: reason}}  (only actions the rules grant)
        levels:      {doctype: [levels above 0]}
    """
    origins = origins or {}
    installed = set(frappe.get_installed_apps())
    missing, unsupported, levels = {}, {}, {}
    for doctype in sorted({k[0] for k in perm_map}):
        if not frappe.db.exists("DocType", doctype):
            origin = origins.get(doctype) or {}
            if origin.get("app") and origin["app"] not in installed:
                missing[doctype] = _("app {0} isn't installed here").format(origin["app"])
            elif origin.get("custom"):
                missing[doctype] = _("custom doctype on the source site")
            else:
                missing[doctype] = _("doesn't exist on this site")
            continue
        granted = {f for k, flags in perm_map.items() if k[0] == doctype for f in utils.PERM_FLAGS if flags.get(f)}
        bad = {f: why for f, why in unsupported_actions(doctype).items() if f in granted}
        if bad:
            unsupported[doctype] = bad
        lv = sorted({k[1] for k in perm_map if k[0] == doctype and k[1]})
        if lv:
            levels[doctype] = lv
    return {"missing": missing, "unsupported": unsupported, "levels": levels}


def fit_to_site(perm_map, report, skip_missing, skip_unsupported):
    """`perm_map` with whatever the user chose to skip taken out. Returns the
    map and whether anything still blocks it."""
    result = {}
    for key, flags in perm_map.items():
        if key[0] in report["missing"]:
            if skip_missing:
                continue
            result[key] = flags
            continue
        bad = report["unsupported"].get(key[0], {})
        if bad and skip_unsupported:
            flags = {f: 0 if f in bad else v for f, v in flags.items()}
        result[key] = flags
    blocked = bool(
        (report["missing"] and not skip_missing)
        or (report["unsupported"] and not skip_unsupported))
    return utils.shake_perm_tree(result), blocked


def compare_versions(apps):
    """Apps whose version differs between the source site and this one."""
    here = get_app_versions()
    diffs = []
    for app, version in sorted((apps or {}).items()):
        if app in here and here[app] != version:
            diffs.append({"app": app, "source": version, "here": here[app]})
    return diffs


def inspect(text):
    """Everything the paste dialog shows about pasted text."""
    data = parse(text)
    perm_map = rules_to_perm_map(data["rules"])
    report = check_against_site(perm_map, data.get("doctypes"))
    return {
        "role": data.get("role"),
        "site": data.get("site"),
        "exported_at": data.get("exported_at"),
        "rule_count": len(perm_map),
        "doctype_count": len({k[0] for k in perm_map}),
        "role_exists": bool(data.get("role") and frappe.db.exists("Role", data["role"])),
        "versions": compare_versions(data.get("apps")),
        **report,
    }


def import_text(text):
    """Store pasted text as an imported snapshot, to use as a builder step."""
    data = parse(text)
    perm_map = rules_to_perm_map(data["rules"])
    doc = frappe.get_doc({
        "doctype": "Role Permissions Snapshot",
        "origin": "Imported",
        "source_role": data.get("role"),
        "source_site": data.get("site"),
        "exported_at": data.get("exported_at"),
        "reason": _("Pasted from {0}").format(data.get("site") or _("another site")),
        "rule_count": len(perm_map),
        "permissions": frappe.as_json(utils.perm_map_to_list(perm_map)),
        "source_info": frappe.as_json({
            "apps": data.get("apps") or {},
            "doctypes": data.get("doctypes") or {},
        }),
    })
    doc.insert(ignore_permissions=True)
    return doc.name
