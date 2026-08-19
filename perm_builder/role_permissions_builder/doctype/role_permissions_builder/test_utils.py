# Copyright (c) 2026, Ahmad Salamouny and Contributors
# See license.txt

import frappe
from frappe.tests import UnitTestCase

from perm_builder.role_permissions_builder.doctype.role_permissions_builder import utils


def perm(**fields):
    """A DocPerm/Custom DocPerm-like row: supports both dict and attribute
    access, same as what frappe.get_all actually returns."""
    return frappe._dict(fields)


class TestParseLevels(UnitTestCase):
    def test_empty_and_missing_input_means_no_filter(self):
        self.assertEqual(utils.parse_levels(""), ())
        self.assertEqual(utils.parse_levels(None), ())

    def test_single_level(self):
        self.assertEqual(utils.parse_levels("1"), (1,))

    def test_multiple_levels_regardless_of_separator(self):
        self.assertEqual(utils.parse_levels("0 1"), (0, 1))
        self.assertEqual(utils.parse_levels("0,1,2"), (0, 1, 2))
        self.assertEqual(utils.parse_levels("0/1"), (0, 1))
        self.assertEqual(utils.parse_levels("  0   1  "), (0, 1))


class TestPermKeyAndFlags(UnitTestCase):
    def test_get_perm_key_extracts_doctype_permlevel_owner(self):
        key = utils.get_perm_key(perm(role="RoleA", parent="DT", permlevel=1, if_owner=1))
        self.assertEqual(key, ("DT", 1, 1))

    def test_get_perm_key_ignores_which_role_the_row_belongs_to(self):
        # Regression: two rows for the same doctype/permlevel/owner but
        # different roles must produce the SAME key - otherwise Union/
        # Intersection/Difference could never combine rules pulled from
        # different source roles, and the apply step could never recognize
        # its own previously-created rows on the target role.
        key_a = utils.get_perm_key(perm(role="RoleA", parent="DT", permlevel=0, if_owner=0))
        key_b = utils.get_perm_key(perm(role="RoleB", parent="DT", permlevel=0, if_owner=0))
        self.assertEqual(key_a, key_b)

    def test_get_perm_flags_defaults_missing_flags_to_zero(self):
        flags = utils.get_perm_flags(perm(read=1))
        self.assertEqual(flags["read"], 1)
        self.assertEqual(flags["write"], 0)
        self.assertEqual(set(flags), set(utils.PERM_FLAGS))

    def test_perm_key_to_dict_round_trip(self):
        result = utils.perm_key_to_dict(("DT", 1, 1), {"read": 1, "write": 1})
        self.assertEqual(result["parent"], "DT")
        self.assertEqual(result["permlevel"], 1)
        self.assertEqual(result["if_owner"], 1)
        self.assertEqual(result["read"], 1)
        self.assertEqual(result["write"], 1)
        self.assertEqual(result["create"], 0)  # missing flags default to 0

    def test_perm_key_to_dict_never_sets_a_role(self):
        # The key doesn't carry a role - callers must attach whichever role
        # the dict is meant for themselves.
        result = utils.perm_key_to_dict(("DT", 0, 0), {"read": 1})
        self.assertNotIn("role", result)


class TestPermFlagAlgebra(UnitTestCase):
    def test_union_grants_anything_either_side_grants(self):
        result = utils.union_perm_flags({"read": 1}, {"write": 1})
        self.assertEqual(result["read"], 1)
        self.assertEqual(result["write"], 1)

    def test_union_of_two_empty_dicts_grants_nothing(self):
        result = utils.union_perm_flags({}, {})
        self.assertTrue(all(v == 0 for v in result.values()))

    def test_intersection_keeps_only_flags_granted_by_both(self):
        result = utils.intersect_perm_flags({"read": 1, "write": 1}, {"write": 1})
        self.assertEqual(result["read"], 0)
        self.assertEqual(result["write"], 1)

    def test_subtract_removes_flags_granted_by_the_second_argument(self):
        result = utils.subtract_perm_flags({"read": 1, "write": 1}, {"write": 1})
        self.assertEqual(result["read"], 1)
        self.assertEqual(result["write"], 0)

    def test_subtract_is_a_no_op_when_second_argument_is_empty(self):
        result = utils.subtract_perm_flags({"read": 1}, {})
        self.assertEqual(result["read"], 1)


class TestAddPermToMap(UnitTestCase):
    def test_new_key_is_added_as_is(self):
        perm_map = {}
        utils.add_perm_to_map(perm_map, perm(parent="DT", permlevel=0, if_owner=0, read=1))
        self.assertEqual(perm_map[("DT", 0, 0)]["read"], 1)

    def test_existing_key_has_its_flags_unioned_in(self):
        perm_map = {("DT", 0, 0): utils.get_perm_flags(perm(read=1))}
        utils.add_perm_to_map(perm_map, perm(parent="DT", permlevel=0, if_owner=0, write=1))
        self.assertEqual(perm_map[("DT", 0, 0)]["read"], 1)
        self.assertEqual(perm_map[("DT", 0, 0)]["write"], 1)


class TestMergePermMaps(UnitTestCase):
    KEY = ("DT", 0, 0)

    def _map(self, **flags):
        return {self.KEY: utils.get_perm_flags(perm(**flags))}

    def test_union_combines_permissions_pulled_from_different_source_roles(self):
        # This is the core regression: two maps built from two DIFFERENT
        # source roles must still combine for the same doctype/permlevel/owner.
        result = utils.merge_perm_maps(self._map(read=1), self._map(write=1), "Union")
        self.assertEqual(result[self.KEY]["read"], 1)
        self.assertEqual(result[self.KEY]["write"], 1)

    def test_union_adds_keys_only_present_in_the_second_map(self):
        other_key = ("DT2", 0, 0)
        map2 = {other_key: utils.get_perm_flags(perm(read=1))}
        result = utils.merge_perm_maps({}, map2, "Union")
        self.assertIn(other_key, result)

    def test_intersection_keeps_only_flags_common_to_both_maps(self):
        result = utils.merge_perm_maps(self._map(read=1, write=1), self._map(write=1), "Intersection")
        self.assertEqual(result[self.KEY]["read"], 0)
        self.assertEqual(result[self.KEY]["write"], 1)

    def test_intersection_drops_keys_missing_from_the_second_map(self):
        only_in_first = ("DT2", 0, 0)
        map1 = {only_in_first: utils.get_perm_flags(perm(read=1))}
        result = utils.merge_perm_maps(map1, {}, "Intersection")
        self.assertNotIn(only_in_first, result)

    def test_difference_subtracts_flags_for_keys_present_in_both_maps(self):
        result = utils.merge_perm_maps(self._map(read=1, write=1), self._map(write=1), "Difference")
        self.assertEqual(result[self.KEY]["read"], 1)
        self.assertEqual(result[self.KEY]["write"], 0)

    def test_difference_leaves_keys_missing_from_the_second_map_untouched(self):
        only_in_first = ("DT2", 0, 0)
        map1 = {only_in_first: utils.get_perm_flags(perm(read=1))}
        result = utils.merge_perm_maps(map1, {}, "Difference")
        self.assertEqual(result[only_in_first]["read"], 1)

    def test_invalid_action_effect_raises(self):
        self.assertRaises(
            Exception, utils.merge_perm_maps, {}, self._map(read=1), "Not A Real Effect")


class TestShakePermTree(UnitTestCase):
    def test_drops_entries_with_all_flags_zero(self):
        perm_map = {("DT", 0, 0): utils.get_perm_flags(perm())}
        self.assertEqual(utils.shake_perm_tree(perm_map), {})

    def test_keeps_entries_with_any_flag_granted(self):
        perm_map = {("DT", 0, 0): utils.get_perm_flags(perm(read=1))}
        self.assertIn(("DT", 0, 0), utils.shake_perm_tree(perm_map))


class TestBuildSourceRoleFilters(UnitTestCase):
    def _row(self, **fields):
        defaults = dict(
            selected_levels_tuple=(),
            if_owner_status="Both",
            included_doctype=None,
            excluded_doctype=None,
        )
        defaults.update(fields)
        return frappe._dict(defaults)

    def test_no_filters_by_default(self):
        self.assertEqual(utils.build_source_role_filters(self._row()), {})

    def test_selected_levels_becomes_an_in_filter(self):
        filters = utils.build_source_role_filters(self._row(selected_levels_tuple=(0, 1)))
        self.assertEqual(filters["permlevel"], ("in", (0, 1)))

    def test_if_owner_status_if_owner(self):
        filters = utils.build_source_role_filters(self._row(if_owner_status="If Owner"))
        self.assertEqual(filters["if_owner"], 1)

    def test_if_owner_status_if_not_owner(self):
        filters = utils.build_source_role_filters(self._row(if_owner_status="If Not Owner"))
        self.assertEqual(filters["if_owner"], 0)

    def test_if_owner_status_both_means_no_filter(self):
        filters = utils.build_source_role_filters(self._row(if_owner_status="Both"))
        self.assertNotIn("if_owner", filters)

    def test_included_doctype(self):
        filters = utils.build_source_role_filters(self._row(included_doctype="DT1"))
        self.assertEqual(filters["parent"], "DT1")

    def test_excluded_doctype(self):
        filters = utils.build_source_role_filters(self._row(excluded_doctype="DT1"))
        self.assertEqual(filters["parent"], ("!=", "DT1"))

    def test_included_doctype_takes_precedence_over_excluded(self):
        filters = utils.build_source_role_filters(
            self._row(included_doctype="DT1", excluded_doctype="DT2"))
        self.assertEqual(filters["parent"], "DT1")


class TestBuildExistingPermsMap(UnitTestCase):
    def test_groups_and_tags_std_and_custom_entries_by_key(self):
        std = [perm(name="STD-1", parent="DT", permlevel=0, if_owner=0, read=1)]
        custom = [perm(name="CUST-1", parent="DT", permlevel=0, if_owner=0, write=1)]
        existing = utils.build_existing_perms_map(std, custom)

        entries = existing[("DT", 0, 0)]
        self.assertEqual(len(entries), 2)
        self.assertEqual({e["perm_type"] for e in entries}, {"std", "custom"})

    def test_different_keys_are_kept_separate(self):
        std = [perm(name="STD-1", parent="DT1", permlevel=0, if_owner=0, read=1)]
        existing = utils.build_existing_perms_map(std, [])
        self.assertIn(("DT1", 0, 0), existing)
        self.assertNotIn(("DT2", 0, 0), existing)


class TestUnionExistingEntries(UnitTestCase):
    def test_unions_every_existing_entry_with_the_result_flags(self):
        existing_list = [{"perm_type": "custom", "name": "X", "read": 1}]
        merged = utils.union_existing_entries(existing_list, {"write": 1})
        self.assertEqual(merged["read"], 1)
        self.assertEqual(merged["write"], 1)


class TestApplyPathHelpers(UnitTestCase):
    """These monkeypatch the Custom/Standard DocPerm CRUD functions so the
    apply-path orchestration primitives can be tested without a database."""

    def setUp(self):
        self._originals = {
            "create_custom_perm": utils.create_custom_perm,
            "update_custom_perm": utils.update_custom_perm,
            "delete_custom_perm": utils.delete_custom_perm,
            "delete_std_perm": utils.delete_std_perm,
        }
        self.created = []
        self.updated = []
        self.deleted_custom = []
        self.deleted_std = []
        utils.create_custom_perm = lambda perm_dict: self.created.append(perm_dict)
        utils.update_custom_perm = lambda name, flags: self.updated.append((name, flags))
        utils.delete_custom_perm = lambda name: self.deleted_custom.append(name)
        utils.delete_std_perm = lambda name: self.deleted_std.append(name)

    def tearDown(self):
        for name, fn in self._originals.items():
            setattr(utils, name, fn)

    def test_create_perm_for_role_always_attaches_the_target_role(self):
        # Regression: creating a permission from a build-result key must
        # never end up attached to a source role.
        utils.create_perm_for_role("TargetRole", ("DT", 0, 0), {"read": 1})
        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0]["role"], "TargetRole")
        self.assertEqual(self.created[0]["parent"], "DT")
        self.assertEqual(self.created[0]["read"], 1)

    def test_delete_perm_entries_only_deletes_custom_rows_by_default(self):
        entries = [
            {"perm_type": "custom", "name": "C-1"},
            {"perm_type": "std", "name": "S-1"},
        ]
        count = utils.delete_perm_entries(entries)
        self.assertEqual(count, 1)
        self.assertEqual(self.deleted_custom, ["C-1"])
        self.assertEqual(self.deleted_std, [])

    def test_delete_perm_entries_also_deletes_std_rows_when_enabled(self):
        entries = [{"perm_type": "std", "name": "S-1"}]
        count = utils.delete_perm_entries(entries, delete_std=True)
        self.assertEqual(count, 1)
        self.assertEqual(self.deleted_std, ["S-1"])

    def test_update_or_create_updates_the_existing_custom_entry(self):
        entries = [{"perm_type": "custom", "name": "C-1", "read": 1}]
        updated = utils.update_or_create_custom_perm(
            "TargetRole", ("DT", 0, 0), entries, {"read": 1, "write": 1})
        self.assertTrue(updated)
        self.assertEqual(self.updated, [("C-1", {"read": 1, "write": 1})])
        self.assertEqual(self.created, [])

    def test_update_or_create_creates_a_new_perm_when_no_custom_entry_exists(self):
        entries = [{"perm_type": "std", "name": "S-1", "read": 1}]
        updated = utils.update_or_create_custom_perm(
            "TargetRole", ("DT", 0, 0), entries, {"read": 1})
        self.assertFalse(updated)
        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0]["role"], "TargetRole")
