# Copyright (c) 2026, Ahmad Salamouny and Contributors
# See license.txt
import json

import frappe
from frappe.core.doctype.doctype.test_doctype import new_doctype
from frappe.tests import IntegrationTestCase

from perm_builder import api
from perm_builder.role_permissions_builder import transfer
from perm_builder.role_permissions_builder.doctype.role_permissions_builder import utils

# On IntegrationTestCase, the doctype test records and all
# link-field test record dependencies are recursively loaded
# Use these module variables to add/remove to/from that list
EXTRA_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]
IGNORE_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]


class IntegrationTestRolePermissionsBuilder(IntegrationTestCase):
    """
    Integration tests for RolePermissionsBuilder.

    NOTE: this test runner does not reliably invoke class-level teardown
    (neither tearDownClass nor addClassCleanup fire here - verified with a
    throwaway probe test), which also means IntegrationTestCase's own
    class-level `frappe.db.rollback()` never runs. So every fixture is
    created fresh per test in setUp() and explicitly deleted (and
    committed) in tearDown() - the only hooks confirmed to actually run.
    """

    def setUp(self):
        self._snapshots = []
        self._created_roles = []
        self._created_builders = []
        self.doctype_a = new_doctype().insert(ignore_permissions=True).name
        self.doctype_b = new_doctype().insert(ignore_permissions=True).name

    def tearDown(self):
        for name in self._snapshots:
            frappe.delete_doc("Role Permissions Snapshot", name, ignore_permissions=True, force=True)
        for role in self._created_roles:
            for name in frappe.get_all("Role Permissions Snapshot", {"role": role}, pluck="name"):
                frappe.delete_doc("Role Permissions Snapshot", name, ignore_permissions=True, force=True)
        for doctype in (self.doctype_a, self.doctype_b):
            for name in frappe.get_all("Custom DocPerm", {"parent": doctype}, pluck="name"):
                frappe.delete_doc("Custom DocPerm", name, ignore_permissions=True, force=True)
        for name in self._created_builders:
            frappe.delete_doc("Role Permissions Builder", name, ignore_permissions=True, force=True)
        for doctype in (self.doctype_a, self.doctype_b):
            frappe.delete_doc("DocType", doctype, ignore_permissions=True, force=True)
        for name in self._created_roles:
            frappe.delete_doc("Role", name, ignore_permissions=True, force=True)
        frappe.db.commit()

    # --- fixture helpers ---------------------------------------------------

    def make_role(self):
        role = frappe.get_doc({"doctype": "Role", "role_name": frappe.generate_hash(length=12)})
        role.insert(ignore_permissions=True)
        self._created_roles.append(role.name)
        return role.name

    def _explicit_flags(self, **flags):
        """DocPerm/Custom DocPerm default several permission-type fields
        (read/write/create/delete/report/export/share/print/email) to 1, so
        a row created without specifying every flag would silently grant a
        lot more than intended. Zero every flag out first, then apply
        whatever was explicitly requested."""
        base = {perm_type: 0 for perm_type in utils.PERM_FLAGS}
        base.update(flags)
        return base

    def add_std_perm(self, doctype, role, permlevel=0, if_owner=0, **flags):
        """Add a standard DocPerm row for `role` to an existing test doctype."""
        dt = frappe.get_doc("DocType", doctype)
        dt.append("permissions", {
            "role": role, "permlevel": permlevel, "if_owner": if_owner,
            **self._explicit_flags(**flags),
        })
        dt.save(ignore_permissions=True)

    def add_custom_perm(self, doctype, role, permlevel=0, if_owner=0, **flags):
        """Add a Custom DocPerm row for `role` directly (bypassing the app
        entirely, so fixtures aren't tautologically dependent on the code
        under test)."""
        doc = frappe.get_doc({
            "doctype": "Custom DocPerm",
            "parent": doctype,
            "parenttype": "DocType",
            "parentfield": "permissions",
            "role": role,
            "permlevel": permlevel,
            "if_owner": if_owner,
            **self._explicit_flags(**flags),
        })
        doc.insert(ignore_permissions=True)
        return doc.name

    def make_source_row(self, source_role, action_effect="Add", **fields):
        return {"source_role": source_role, "action_effect": action_effect, **fields}

    def make_builder(self, target_role, source_rows, **fields):
        doc = frappe.get_doc({
            "doctype": "Role Permissions Builder",
            "role": target_role,
            "source_roles": source_rows,
            **fields,
        })
        doc.insert(ignore_permissions=True)
        self._created_builders.append(doc.name)
        return doc

    def custom_perm_name(self, doctype, role, permlevel=0, if_owner=0):
        return frappe.db.exists(
            "Custom DocPerm",
            {"parent": doctype, "role": role, "permlevel": permlevel, "if_owner": if_owner},
        )

    def std_perm_exists(self, doctype, role, permlevel=0, if_owner=0):
        return bool(frappe.db.exists(
            "DocPerm",
            {"parent": doctype, "role": role, "permlevel": permlevel, "if_owner": if_owner},
        ))

    def effective(self, role, doctype=None):
        """`role`'s effective permissions, as Frappe resolves them."""
        perms = utils.get_effective_perms_map(role)
        return {k: v for k, v in perms.items() if doctype is None or k[0] == doctype}

    # --- build_permissions: steps --------------------------------------------

    def test_add_merges_the_same_doctype_granted_by_two_different_roles(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_a, role_b, write=1)

        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b),
        ])
        result = builder.build_permissions()

        key = (self.doctype_a, 0, 0)
        self.assertEqual(result[key]["read"], 1)
        self.assertEqual(result[key]["write"], 1)

    def test_add_across_different_doctypes_keeps_both(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_b, role_b, write=1)

        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b),
        ])
        result = builder.build_permissions()

        self.assertIn((self.doctype_a, 0, 0), result)
        self.assertIn((self.doctype_b, 0, 0), result)

    def test_add_take_new_lets_the_later_role_win(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1, write=1)
        self.add_std_perm(self.doctype_a, role_b, read=1)

        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b, on_conflict="Take New"),
        ])
        result = builder.build_permissions()

        self.assertEqual(result[(self.doctype_a, 0, 0)]["write"], 0)

    def test_first_step_is_always_the_starting_role(self):
        # Regression: the result starts empty, so a first step of Keep Only
        # Common or Remove Actions used to always produce nothing.
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)

        for action in ("Keep Only Common", "Remove Actions", "Remove Doctypes"):
            builder = frappe.get_doc({
                "doctype": "Role Permissions Builder", "role": self.make_role(),
                "source_roles": [self.make_source_row(role_a, action_effect=action)],
            })
            self.assertIn((self.doctype_a, 0, 0), builder.build_permissions(), action)

    def test_keep_common_keeps_only_common_flags(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1, write=1)
        self.add_std_perm(self.doctype_a, role_b, write=1)

        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b, action_effect="Keep Only Common"),
        ])
        result = builder.build_permissions()

        key = (self.doctype_a, 0, 0)
        self.assertEqual(result[key]["write"], 1)
        self.assertEqual(result[key]["read"], 0)

    def test_keep_common_drops_a_doctype_only_the_first_role_has(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_b, role_b, write=1)

        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b, action_effect="Keep Only Common"),
        ])
        self.assertEqual(builder.build_permissions(), {})

    def test_remove_actions_subtracts_and_cascades(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1, write=1, delete=1)
        self.add_std_perm(self.doctype_a, role_b, write=1)
        self.add_std_perm(self.doctype_b, role_a, read=1, write=1)
        self.add_std_perm(self.doctype_b, role_b, read=1)

        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b, action_effect="Remove Actions"),
        ])
        result = builder.build_permissions()

        self.assertEqual(result[(self.doctype_a, 0, 0)]["read"], 1)
        self.assertEqual(result[(self.doctype_a, 0, 0)]["write"], 0)
        self.assertEqual(result[(self.doctype_a, 0, 0)]["delete"], 1)
        # Removing Read leaves nothing that makes sense: the rule goes.
        self.assertNotIn((self.doctype_b, 0, 0), result)

    def test_remove_doctypes_drops_the_whole_doctype(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, permlevel=0, read=1)
        self.add_std_perm(self.doctype_a, role_a, permlevel=1, read=1)
        self.add_std_perm(self.doctype_b, role_a, read=1)
        self.add_std_perm(self.doctype_a, role_b, select=1)

        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b, action_effect="Remove Doctypes"),
        ])
        self.assertEqual(set(builder.build_permissions()), {(self.doctype_b, 0, 0)})

    def test_empty_source_roles_produces_an_empty_result(self):
        builder = frappe.get_doc({
            "doctype": "Role Permissions Builder", "role": self.make_role(), "source_roles": [],
        })
        self.assertEqual(builder.build_permissions(), {})

    # --- build_permissions: per-row filters ---------------------------------

    def test_selected_levels_filters_to_the_chosen_permlevel(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, permlevel=0, read=1)
        self.add_std_perm(self.doctype_a, role_a, permlevel=1, write=1)

        builder = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, selected_levels="1")])
        result = builder.build_permissions()

        self.assertNotIn((self.doctype_a, 0, 0), result)
        self.assertEqual(result[(self.doctype_a, 1, 0)]["write"], 1)

    def test_if_owner_status_filters_to_owner_only_rows(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, if_owner=0, read=1)
        self.add_std_perm(self.doctype_a, role_a, if_owner=1, write=1)

        builder = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, if_owner_status="If Owner")])
        result = builder.build_permissions()

        self.assertNotIn((self.doctype_a, 0, 0), result)
        self.assertEqual(result[(self.doctype_a, 0, 1)]["write"], 1)

    def test_included_and_excluded_doctype(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_b, role_a, write=1)

        included = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, included_doctype=self.doctype_a)])
        self.assertEqual(set(included.build_permissions()), {(self.doctype_a, 0, 0)})

        excluded = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, excluded_doctype=self.doctype_a)])
        self.assertEqual(set(excluded.build_permissions()), {(self.doctype_b, 0, 0)})

    def test_perm_type_standard_custom_and_both(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_custom_perm(self.doctype_a, role_a, write=1)
        self.add_std_perm(self.doctype_b, role_a, read=1)
        key_a, key_b = (self.doctype_a, 0, 0), (self.doctype_b, 0, 0)

        std_only = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, perm_type="Standard")])
        result = std_only.build_permissions()
        self.assertEqual(result[key_a]["read"], 1)
        self.assertEqual(result[key_a]["write"], 0)

        custom_only = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, perm_type="Custom")])
        self.assertEqual(set(custom_only.build_permissions()), {key_a})

        # Both = what the role can actually do: doctype_a is customized, so
        # its standard rule is ignored (Frappe's own rule); doctype_b isn't.
        both = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, perm_type="Both")])
        result = both.build_permissions()
        self.assertEqual(result[key_a]["read"], 0)
        self.assertEqual(result[key_a]["write"], 1)
        self.assertEqual(result[key_b]["read"], 1)

    def test_build_permissions_works_on_a_freshly_loaded_document(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        builder = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, selected_levels="0")])

        fresh = frappe.get_doc("Role Permissions Builder", builder.name)
        self.assertIn((self.doctype_a, 0, 0), fresh.build_permissions())

    # --- preview -------------------------------------------------------------

    def test_preview_works_on_an_unsaved_document(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        self.add_custom_perm(self.doctype_b, target, read=1)

        builder = frappe.get_doc({
            "doctype": "Role Permissions Builder", "role": target,
            "source_roles": [self.make_source_row(role_a)],
            "builder_behavior": "Take New", "action_on_left_perms": "Delete",
        })
        preview = builder.get_preview()

        frappe.as_json(preview)  # must be JSON-safe
        rows = {r["parent"]: r for r in preview["rows"]}
        self.assertEqual(rows[self.doctype_a]["status"], "added")
        self.assertEqual(rows[self.doctype_b]["status"], "removed")
        self.assertEqual(preview["summary"]["added"], 1)
        self.assertEqual(preview["users"], 0)

    def test_preview_warns_when_the_role_would_be_left_with_nothing(self):
        target = self.make_role()
        self.add_custom_perm(self.doctype_a, target, read=1)
        builder = self.make_builder(target, [self.make_source_row(self.make_role())])
        self.assertTrue(any("no permissions" in w for w in builder.get_preview()["warnings"]))

    # --- apply ------------------------------------------------------------------

    def test_apply_creates_new_permission_attached_to_the_target_role(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        builder = self.make_builder(target, [self.make_source_row(role_a)])

        res = frappe.get_doc("Role Permissions Builder", builder.name).apply_builder_result()

        self.assertEqual((res["created"], res["updated"], res["deleted"]), (1, 0, 0))
        self.assertTrue(self.custom_perm_name(self.doctype_a, target))
        # Regression: must never end up attached to the source role instead.
        self.assertEqual(self.effective(role_a)[(self.doctype_a, 0, 0)]["read"], 1)
        self.assertTrue(frappe.db.exists("Role Permissions Snapshot", res["snapshot"]))

    def test_apply_is_idempotent(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        builder = self.make_builder(self.make_role(), [self.make_source_row(role_a)])

        builder.apply_builder_result()
        second = builder.apply_builder_result()

        self.assertEqual((second["created"], second["updated"], second["deleted"]), (0, 0, 0))

    def test_apply_never_takes_standard_permissions_away_from_other_roles(self):
        # Regression: a Custom DocPerm on a doctype makes Frappe ignore every
        # standard DocPerm of that doctype, for every role. Applying used to
        # create one directly, silently stripping other roles' access.
        bystander, role_a = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, bystander, read=1, write=1)
        self.add_std_perm(self.doctype_a, role_a, read=1)
        builder = self.make_builder(self.make_role(), [self.make_source_row(role_a)])

        builder.apply_builder_result()

        flags = self.effective(bystander)[(self.doctype_a, 0, 0)]
        self.assertEqual((flags["read"], flags["write"]), (1, 1))

    def _seed_conflict(self):
        """Source builds {write} on doctype_a; the target already has {read}
        there, plus a rule on doctype_b that the build doesn't produce."""
        role_a = self.make_role()
        # Custom, not standard: once doctype_a has any Custom DocPerm (the
        # target's below), Frappe ignores its standard rows for every role.
        self.add_custom_perm(self.doctype_a, role_a, write=1)
        target = self.make_role()
        self.add_custom_perm(self.doctype_a, target, read=1)
        self.add_custom_perm(self.doctype_b, target, read=1)
        return role_a, target

    def _apply(self, conflict, leftover):
        role_a, target = self._seed_conflict()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)],
            builder_behavior=conflict, action_on_left_perms=leftover)
        builder.apply_builder_result()
        return self.effective(target)

    def test_replace_completely(self):
        after = self._apply("Take New", "Delete")
        self.assertEqual(set(after), {(self.doctype_a, 0, 0)})
        self.assertEqual(after[(self.doctype_a, 0, 0)]["read"], 0)
        self.assertEqual(after[(self.doctype_a, 0, 0)]["write"], 1)

    def test_update_built_rules_win(self):
        after = self._apply("Take New", "Keep")
        self.assertEqual(after[(self.doctype_a, 0, 0)]["read"], 0)
        self.assertEqual(after[(self.doctype_a, 0, 0)]["write"], 1)
        self.assertIn((self.doctype_b, 0, 0), after)

    def test_only_add_whats_missing(self):
        after = self._apply("Keep Current", "Keep")
        self.assertEqual(after[(self.doctype_a, 0, 0)]["read"], 1)
        self.assertEqual(after[(self.doctype_a, 0, 0)]["write"], 0)
        self.assertIn((self.doctype_b, 0, 0), after)

    def test_add_to_it(self):
        after = self._apply("Combine Actions", "Keep")
        self.assertEqual(after[(self.doctype_a, 0, 0)]["read"], 1)
        self.assertEqual(after[(self.doctype_a, 0, 0)]["write"], 1)
        self.assertIn((self.doctype_b, 0, 0), after)

    def test_deleting_a_standard_rule_customizes_instead_of_deleting_docperm(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target, bystander = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_b, target, write=1)
        self.add_std_perm(self.doctype_b, bystander, read=1)

        builder = self.make_builder(
            target, [self.make_source_row(role_a)],
            builder_behavior="Take New", action_on_left_perms="Delete")
        builder.apply_builder_result()

        self.assertNotIn((self.doctype_b, 0, 0), self.effective(target))
        self.assertTrue(self.std_perm_exists(self.doctype_b, target))  # DocPerm untouched
        self.assertIn((self.doctype_b, 0, 0), self.effective(bystander))

    # --- snapshots ----------------------------------------------------------------

    def test_restoring_the_snapshot_undoes_an_apply(self):
        role_a, target = self._seed_conflict()
        before = self.effective(target)
        builder = self.make_builder(
            target, [self.make_source_row(role_a)],
            builder_behavior="Take New", action_on_left_perms="Delete")
        res = builder.apply_builder_result()
        self.assertNotEqual(self.effective(target), before)

        snapshot = frappe.get_doc("Role Permissions Snapshot", res["snapshot"])
        undo = snapshot.restore()

        self.assertEqual(self.effective(target), before)
        # Restoring takes its own snapshot, so it can be undone too.
        self.assertTrue(frappe.db.exists("Role Permissions Snapshot", undo["snapshot"]))
        self.assertEqual(builder.get_last_snapshot().name, undo["snapshot"])

    # --- compare ---------------------------------------------------------------------

    def test_compare_roles(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1, write=1)
        self.add_std_perm(self.doctype_a, role_b, read=1)
        self.add_std_perm(self.doctype_b, role_b, read=1)

        out = api.compare_roles(role_a, role_b)
        rows = {r["parent"]: r for r in out["rows"]}

        self.assertEqual(rows[self.doctype_a]["status"], "differs")
        self.assertEqual(rows[self.doctype_a]["a"]["write"], 1)
        self.assertEqual(rows[self.doctype_a]["b"]["write"], 0)
        self.assertEqual(rows[self.doctype_b]["status"], "only_b")
        self.assertEqual(out["summary"]["only_b"], 1)

    # --- copy / paste between sites ---------------------------------------------------

    def copy_text(self, role, edit=None):
        """Copy `role` as text, optionally editing the copy the way another
        site's permissions would differ (and re-signing it, as a real copy
        from that site would be)."""
        data = transfer.export_role(role)
        if edit:
            edit(data)
            data["checksum"] = transfer.rules_checksum(data["rules"])
        return frappe.as_json(data)

    def paste_builder(self, text, target=None, **step):
        snapshot = transfer.import_text(text)
        self._snapshots.append(snapshot)
        return self.make_builder(target or self.make_role(), [{
            "source_type": "Pasted Permissions", "snapshot": snapshot, "action_effect": "Add", **step,
        }])

    def with_missing_doctype(self, data):
        data["rules"].append({"doctype": "Ghost DocType", "level": 0, "if_owner": 0, "actions": ["read"]})
        data["doctypes"]["Ghost DocType"] = {"app": "ghost_app", "custom": 0}

    def with_submit_on(self, doctype):
        def edit(data):
            for rule in data["rules"]:
                if rule["doctype"] == doctype:
                    rule["actions"] += ["submit", "cancel"]
        return edit

    def test_copy_and_paste_round_trip(self):
        source = self.make_role()
        self.add_std_perm(self.doctype_a, source, read=1, write=1)
        self.add_std_perm(self.doctype_b, source, if_owner=1, read=1)

        builder = self.paste_builder(self.copy_text(source))

        self.assertEqual(builder.build_permissions(), self.effective(source))
        self.assertFalse(builder.blocked)

    def test_paste_rejects_text_that_isnt_a_whole_copy(self):
        good = json.loads(self.copy_text(self.make_role()))
        self.assertRaises(frappe.ValidationError, transfer.parse, "not json")
        self.assertRaises(frappe.ValidationError, transfer.parse, json.dumps({"format": "other"}))
        self.assertRaises(frappe.ValidationError, transfer.parse, json.dumps({**good, "version": 99}))
        tampered = {**good, "rules": [{"doctype": "X", "level": 0, "if_owner": 0, "actions": ["read"]}]}
        self.assertRaises(frappe.ValidationError, transfer.parse, json.dumps(tampered))
        self.assertIn("error", api.inspect_pasted_permissions("not json"))

    def test_inspect_reports_what_doesnt_fit_this_site(self):
        source = self.make_role()
        self.add_std_perm(self.doctype_a, source, read=1)
        self.add_std_perm(self.doctype_a, source, permlevel=1, read=1)

        def edit(data):
            self.with_missing_doctype(data)
            self.with_submit_on(self.doctype_a)(data)
        info = api.inspect_pasted_permissions(self.copy_text(source, edit))

        self.assertIn("ghost_app", info["missing"]["Ghost DocType"])
        self.assertEqual(set(info["unsupported"][self.doctype_a]), {"submit", "cancel"})
        self.assertEqual(info["levels"][self.doctype_a], [1])

    def test_missing_doctypes_block_until_skipped(self):
        source = self.make_role()
        self.add_std_perm(self.doctype_a, source, read=1)
        text = self.copy_text(source, self.with_missing_doctype)

        blocked = self.paste_builder(text)
        preview = blocked.get_preview()
        self.assertTrue(preview["blocked"])
        self.assertTrue(any(i["level"] == "block" and "Ghost DocType" in i["items"][0] for i in preview["issues"]))
        self.assertRaises(frappe.ValidationError, blocked.apply_builder_result)

        skipped = self.paste_builder(text, skip_missing_doctypes=1)
        result = skipped.build_permissions()
        self.assertFalse(skipped.blocked)
        self.assertNotIn(("Ghost DocType", 0, 0), result)
        self.assertIn((self.doctype_a, 0, 0), result)
        # Still reported, as information.
        self.assertTrue(any(i["level"] == "info" for i in skipped.build_issues))

    def test_unsupported_actions_block_until_skipped_and_skip_keeps_the_rule(self):
        source = self.make_role()
        self.add_std_perm(self.doctype_a, source, read=1, write=1)
        text = self.copy_text(source, self.with_submit_on(self.doctype_a))

        self.assertTrue(self.paste_builder(text).get_preview()["blocked"])

        skipped = self.paste_builder(text, skip_unsupported_actions=1)
        flags = skipped.build_permissions()[(self.doctype_a, 0, 0)]
        self.assertEqual((flags["read"], flags["write"]), (1, 1))
        self.assertEqual((flags["submit"], flags["cancel"]), (0, 0))

    def test_pasted_permission_levels_are_a_warning_not_a_block(self):
        source = self.make_role()
        self.add_std_perm(self.doctype_a, source, permlevel=0, read=1)
        self.add_std_perm(self.doctype_a, source, permlevel=1, read=1)
        builder = self.paste_builder(self.copy_text(source))

        builder.build_permissions()
        self.assertFalse(builder.blocked)
        self.assertTrue(any(i["level"] == "warn" for i in builder.build_issues))

    def test_pasted_steps_honour_refine_filters(self):
        source = self.make_role()
        self.add_std_perm(self.doctype_a, source, read=1)
        self.add_std_perm(self.doctype_b, source, read=1)
        builder = self.paste_builder(self.copy_text(source), included_doctype=self.doctype_a)
        self.assertEqual(set(builder.build_permissions()), {(self.doctype_a, 0, 0)})

    def test_pasted_permissions_cant_be_restored_directly(self):
        snapshot = transfer.import_text(self.copy_text(self.make_role()))
        self._snapshots.append(snapshot)
        doc = frappe.get_doc("Role Permissions Snapshot", snapshot)
        self.assertEqual(doc.origin, "Imported")
        self.assertRaises(frappe.ValidationError, doc.restore)

    def test_paste_apply_writes_the_copied_permissions(self):
        source, target = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, source, read=1, write=1)
        builder = self.paste_builder(self.copy_text(source), target=target)

        builder.apply_builder_result()

        self.assertEqual(self.effective(target, self.doctype_a), self.effective(source, self.doctype_a))

    # --- telling the user what happened --------------------------------------------------

    def test_dependent_actions_removed_by_remove_actions_are_reported(self):
        role_a, role_b = self.make_role(), self.make_role()
        # Custom rows: Frappe won't save Import on a non-importable test doctype.
        self.add_custom_perm(self.doctype_a, role_a, read=1, write=1, create=1, **{"import": 1})
        self.add_custom_perm(self.doctype_a, role_b, create=1)
        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b, action_effect="Remove Actions"),
        ])

        builder.build_permissions()

        note = next(i for i in builder.build_issues if i["step"] == 2)
        self.assertEqual(note["level"], "info")
        self.assertIn("Import", note["items"][0])

    def test_rules_left_with_no_actions_are_reported(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_a, role_b, read=1)
        builder = self.make_builder(self.make_role(), [
            self.make_source_row(role_a),
            self.make_source_row(role_b, action_effect="Remove Actions"),
        ])

        self.assertEqual(builder.build_permissions(), {})
        self.assertTrue(any(self.doctype_a in " ".join(i["items"]) and i["step"] is None for i in builder.build_issues))
