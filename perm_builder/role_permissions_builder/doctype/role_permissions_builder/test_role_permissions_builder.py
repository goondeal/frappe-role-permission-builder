# Copyright (c) 2026, Ahmad Salamouny and Contributors
# See license.txt
import json

import frappe
from frappe.core.doctype.doctype.test_doctype import new_doctype
from frappe.tests import IntegrationTestCase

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
        self._created_roles = []
        self._created_builders = []
        self.doctype_a = new_doctype().insert(ignore_permissions=True).name
        self.doctype_b = new_doctype().insert(ignore_permissions=True).name

    def tearDown(self):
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

    def make_source_row(self, source_role, action_effect="Union", **fields):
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

    # --- build_permissions: action effects across different source roles ---

    def test_union_merges_the_same_doctype_granted_by_two_different_roles(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_a, role_b, write=1)
        target = self.make_role()

        builder = self.make_builder(target, [
            self.make_source_row(role_a),
            self.make_source_row(role_b),
        ])
        result = builder.build_permissions()

        key = (self.doctype_a, 0, 0)
        self.assertIn(key, result)
        self.assertEqual(result[key]["read"], 1)
        self.assertEqual(result[key]["write"], 1)

    def test_union_across_different_doctypes_keeps_both(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_b, role_b, write=1)
        target = self.make_role()

        builder = self.make_builder(target, [
            self.make_source_row(role_a),
            self.make_source_row(role_b),
        ])
        result = builder.build_permissions()

        self.assertIn((self.doctype_a, 0, 0), result)
        self.assertIn((self.doctype_b, 0, 0), result)

    def test_intersection_across_different_roles_keeps_only_common_flags(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1, write=1)
        self.add_std_perm(self.doctype_a, role_b, write=1)
        target = self.make_role()

        builder = self.make_builder(target, [
            self.make_source_row(role_a, action_effect="Union"),
            self.make_source_row(role_b, action_effect="Intersection"),
        ])
        result = builder.build_permissions()

        key = (self.doctype_a, 0, 0)
        self.assertEqual(result[key]["write"], 1)
        self.assertEqual(result[key]["read"], 0)  # only role_a granted read - dropped

    def test_intersection_drops_a_doctype_only_granted_by_the_first_role(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_b, role_b, write=1)
        target = self.make_role()

        builder = self.make_builder(target, [
            self.make_source_row(role_a, action_effect="Union"),
            self.make_source_row(role_b, action_effect="Intersection"),
        ])
        result = builder.build_permissions()

        self.assertNotIn((self.doctype_a, 0, 0), result)

    def test_difference_across_different_roles_subtracts_common_flags(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1, write=1)
        self.add_std_perm(self.doctype_a, role_b, write=1)
        target = self.make_role()

        builder = self.make_builder(target, [
            self.make_source_row(role_a, action_effect="Union"),
            self.make_source_row(role_b, action_effect="Difference"),
        ])
        result = builder.build_permissions()

        key = (self.doctype_a, 0, 0)
        self.assertEqual(result[key]["read"], 1)
        self.assertEqual(result[key]["write"], 0)

    def test_result_entries_left_with_no_granted_flags_are_dropped_entirely(self):
        role_a, role_b = self.make_role(), self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_a, role_b, read=1)
        target = self.make_role()

        builder = self.make_builder(target, [
            self.make_source_row(role_a, action_effect="Union"),
            self.make_source_row(role_b, action_effect="Difference"),
        ])
        result = builder.build_permissions()

        self.assertNotIn((self.doctype_a, 0, 0), result)

    def test_empty_source_roles_produces_an_empty_result(self):
        target = self.make_role()
        builder = frappe.get_doc({
            "doctype": "Role Permissions Builder", "role": target, "source_roles": [],
        })
        self.assertEqual(builder.build_permissions(), {})

    # --- build_permissions: per-row filters ---------------------------------

    def test_selected_levels_filters_to_the_chosen_permlevel(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, permlevel=0, read=1)
        self.add_std_perm(self.doctype_a, role_a, permlevel=1, write=1)
        target = self.make_role()

        builder = self.make_builder(target, [self.make_source_row(role_a, selected_levels="1")])
        result = builder.build_permissions()

        self.assertNotIn((self.doctype_a, 0, 0), result)
        self.assertEqual(result[(self.doctype_a, 1, 0)]["write"], 1)

    def test_empty_selected_levels_means_no_level_filter(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, permlevel=0, read=1)
        self.add_std_perm(self.doctype_a, role_a, permlevel=1, write=1)
        target = self.make_role()

        builder = self.make_builder(target, [self.make_source_row(role_a, selected_levels="")])
        result = builder.build_permissions()

        self.assertIn((self.doctype_a, 0, 0), result)
        self.assertIn((self.doctype_a, 1, 0), result)

    def test_if_owner_status_filters_to_owner_only_rows(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, if_owner=0, read=1)
        self.add_std_perm(self.doctype_a, role_a, if_owner=1, write=1)
        target = self.make_role()

        builder = self.make_builder(
            target, [self.make_source_row(role_a, if_owner_status="If Owner")])
        result = builder.build_permissions()

        self.assertNotIn((self.doctype_a, 0, 0), result)
        self.assertEqual(result[(self.doctype_a, 0, 1)]["write"], 1)

    def test_included_doctype_restricts_to_that_doctype_only(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_b, role_a, write=1)
        target = self.make_role()

        builder = self.make_builder(
            target, [self.make_source_row(role_a, included_doctype=self.doctype_a)])
        result = builder.build_permissions()

        self.assertIn((self.doctype_a, 0, 0), result)
        self.assertNotIn((self.doctype_b, 0, 0), result)

    def test_excluded_doctype_removes_just_that_doctype(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_std_perm(self.doctype_b, role_a, write=1)
        target = self.make_role()

        builder = self.make_builder(
            target, [self.make_source_row(role_a, excluded_doctype=self.doctype_a)])
        result = builder.build_permissions()

        self.assertNotIn((self.doctype_a, 0, 0), result)
        self.assertIn((self.doctype_b, 0, 0), result)

    def test_perm_type_standard_custom_and_both(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        self.add_custom_perm(self.doctype_a, role_a, write=1)
        key = (self.doctype_a, 0, 0)

        std_only = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, perm_type="Standard")])
        result = std_only.build_permissions()
        self.assertEqual(result[key]["read"], 1)
        self.assertEqual(result[key]["write"], 0)

        custom_only = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, perm_type="Custom")])
        result = custom_only.build_permissions()
        self.assertEqual(result[key]["read"], 0)
        self.assertEqual(result[key]["write"], 1)

        both = self.make_builder(
            self.make_role(), [self.make_source_row(role_a, perm_type="Both")])
        result = both.build_permissions()
        self.assertEqual(result[key]["read"], 1)
        self.assertEqual(result[key]["write"], 1)

    # --- whitelisted methods must work on a freshly loaded document ---------
    # (a real `frm.call` loads the doc fresh from the DB without ever
    # running before_validate - see build_permissions/apply_builder_result)

    def test_build_permissions_works_on_a_freshly_loaded_document(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        builder = self.make_builder(target, [self.make_source_row(role_a, selected_levels="0")])

        fresh = frappe.get_doc("Role Permissions Builder", builder.name)
        result = fresh.build_permissions()

        self.assertIn((self.doctype_a, 0, 0), result)

    def test_apply_builder_result_works_on_a_freshly_loaded_document(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        builder = self.make_builder(target, [self.make_source_row(role_a)])

        fresh = frappe.get_doc("Role Permissions Builder", builder.name)
        summary = fresh.apply_builder_result()

        self.assertEqual(summary["created"], 1)
        self.assertTrue(self.custom_perm_name(self.doctype_a, target))

    # --- apply_builder_result: new permissions ------------------------------

    def test_apply_creates_new_permission_attached_to_the_target_role(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        builder = self.make_builder(target, [self.make_source_row(role_a)])

        summary = builder.apply_builder_result()

        self.assertEqual(summary, {"created": 1, "updated": 0, "deleted": 0})
        self.assertTrue(self.custom_perm_name(self.doctype_a, target))
        # Regression: must never end up attached to the source role instead.
        self.assertFalse(self.custom_perm_name(self.doctype_a, role_a))

    def test_apply_is_idempotent_under_skip_behavior(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)], builder_behavior="Skip if Exist")

        first = builder.apply_builder_result()
        self.assertEqual(first["created"], 1)

        second = builder.apply_builder_result()
        self.assertEqual(second, {"created": 0, "updated": 0, "deleted": 0})
        self.assertEqual(
            frappe.db.count("Custom DocPerm", {"parent": self.doctype_a, "role": target}), 1)

    # --- apply_builder_result: builder_behavior for "common" permissions ----

    def _seed_conflicting_common_permission(self):
        """A source role that will build to {write: 1} for doctype_a, and a
        target role that already has a DIFFERENT custom permission
        ({read: 1}) at that exact same key."""
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, write=1)
        target = self.make_role()
        pre_existing_name = self.add_custom_perm(self.doctype_a, target, read=1)
        return role_a, target, pre_existing_name

    def test_override_behavior_replaces_the_common_permission_exactly(self):
        role_a, target, pre_existing_name = self._seed_conflicting_common_permission()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)], builder_behavior="Override if Exist")

        summary = builder.apply_builder_result()

        self.assertEqual(summary, {"created": 1, "updated": 0, "deleted": 1})
        self.assertFalse(frappe.db.exists("Custom DocPerm", pre_existing_name))
        name = self.custom_perm_name(self.doctype_a, target)
        perm = frappe.get_doc("Custom DocPerm", name)
        self.assertEqual(perm.read, 0)  # pre-existing flag discarded
        self.assertEqual(perm.write, 1)  # matches the build result exactly

    def test_skip_behavior_leaves_the_common_permission_untouched(self):
        role_a, target, pre_existing_name = self._seed_conflicting_common_permission()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)], builder_behavior="Skip if Exist")

        summary = builder.apply_builder_result()

        self.assertEqual(summary, {"created": 0, "updated": 0, "deleted": 0})
        perm = frappe.get_doc("Custom DocPerm", pre_existing_name)
        self.assertEqual(perm.read, 1)
        self.assertEqual(perm.write, 0)

    def test_merge_behavior_unions_the_common_permission_in_place(self):
        role_a, target, pre_existing_name = self._seed_conflicting_common_permission()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)], builder_behavior="Merge with Exist")

        summary = builder.apply_builder_result()

        self.assertEqual(summary, {"created": 0, "updated": 1, "deleted": 0})
        perm = frappe.get_doc("Custom DocPerm", pre_existing_name)
        self.assertEqual(perm.read, 1)
        self.assertEqual(perm.write, 1)

    # --- apply_builder_result: leftover permissions -------------------------

    def _seed_leftover_permission(self):
        """A source role granting doctype_a, and an unrelated custom
        permission on doctype_b that no source role will ever produce."""
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        leftover_name = self.add_custom_perm(self.doctype_b, target, write=1)
        return role_a, target, leftover_name

    def test_override_behavior_deletes_leftover_custom_permission(self):
        role_a, target, leftover_name = self._seed_leftover_permission()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)], builder_behavior="Override if Exist")

        builder.apply_builder_result()

        self.assertFalse(frappe.db.exists("Custom DocPerm", leftover_name))

    def test_skip_behavior_keeps_leftover_by_default(self):
        role_a, target, leftover_name = self._seed_leftover_permission()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)],
            builder_behavior="Skip if Exist", action_on_left_perms="Keep",
        )

        builder.apply_builder_result()

        self.assertTrue(frappe.db.exists("Custom DocPerm", leftover_name))

    def test_skip_behavior_deletes_leftover_when_configured_to(self):
        role_a, target, leftover_name = self._seed_leftover_permission()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)],
            builder_behavior="Skip if Exist", action_on_left_perms="Delete",
        )

        builder.apply_builder_result()

        self.assertFalse(frappe.db.exists("Custom DocPerm", leftover_name))

    def test_merge_behavior_always_keeps_leftover_regardless_of_action_on_left_perms(self):
        role_a, target, leftover_name = self._seed_leftover_permission()
        builder = self.make_builder(
            target, [self.make_source_row(role_a)],
            builder_behavior="Merge with Exist", action_on_left_perms="Delete",
        )

        builder.apply_builder_result()

        self.assertTrue(frappe.db.exists("Custom DocPerm", leftover_name))

    # --- apply_builder_result: handle_std_perms -----------------------------

    def test_standard_permissions_are_never_touched_by_default(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        # Leftover this time is a STANDARD permission, not a custom one.
        self.add_std_perm(self.doctype_b, target, write=1)

        builder = self.make_builder(
            target, [self.make_source_row(role_a)], builder_behavior="Override if Exist")
        builder.apply_builder_result()

        self.assertTrue(self.std_perm_exists(self.doctype_b, target))

    def test_standard_permissions_are_deleted_when_handle_std_perms_is_enabled(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        self.add_std_perm(self.doctype_b, target, write=1)

        builder = self.make_builder(
            target, [self.make_source_row(role_a)],
            builder_behavior="Override if Exist", handle_std_perms=1,
        )
        builder.apply_builder_result()

        self.assertFalse(self.std_perm_exists(self.doctype_b, target))

    # --- preview (before_save / builder_result) -----------------------------

    def test_saving_populates_a_json_safe_builder_result_preview(self):
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()

        builder = self.make_builder(target, [self.make_source_row(role_a)])
        preview = json.loads(builder.builder_result)

        self.assertEqual(len(preview), 1)
        self.assertEqual(preview[0]["role"], target)
        self.assertEqual(preview[0]["parent"], self.doctype_a)
        self.assertEqual(preview[0]["read"], 1)
        self.assertNotIn("write", preview[0])  # zero-value flags are dropped

    # --- Show Result dialog (get_result_table) ------------------------------

    def test_get_result_table_is_json_safe_and_keeps_every_flag(self):
        # build_permissions() itself returns a dict keyed by tuples, which
        # can't cross the whitelist boundary - get_result_table must return
        # a plain JSON-safe list instead (this is what the "Show Result"
        # button in the client JS calls).
        role_a = self.make_role()
        self.add_std_perm(self.doctype_a, role_a, read=1)
        target = self.make_role()
        builder = self.make_builder(target, [self.make_source_row(role_a)])

        table = builder.get_result_table()
        json.dumps(table)  # must not raise

        self.assertEqual(len(table), 1)
        row = table[0]
        self.assertEqual(row["parent"], self.doctype_a)
        self.assertEqual(row["permlevel"], 0)
        self.assertEqual(row["if_owner"], 0)
        self.assertEqual(row["read"], 1)
        self.assertEqual(row["write"], 0)  # unlike the JSON preview, zero flags are kept
        self.assertNotIn("role", row)  # dialog is already scoped to the target role

    def test_get_result_table_is_empty_when_nothing_would_be_granted(self):
        target = self.make_role()
        builder = self.make_builder(target, [self.make_source_row(self.make_role())])
        self.assertEqual(builder.get_result_table(), [])
