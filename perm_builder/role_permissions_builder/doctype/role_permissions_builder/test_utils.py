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

    def _map(self, key=None, **flags):
        return {key or self.KEY: utils.get_perm_flags(perm(**flags))}

    # --- Add -------------------------------------------------------------

    def test_add_combines_permissions_pulled_from_different_source_roles(self):
        # Core regression: two maps built from two DIFFERENT source roles
        # must still combine for the same doctype/permlevel/owner.
        result = utils.merge_perm_maps(self._map(read=1), self._map(write=1), "Add")
        self.assertEqual(result[self.KEY]["read"], 1)
        self.assertEqual(result[self.KEY]["write"], 1)

    def test_add_keeps_rules_only_one_side_has(self):
        result = utils.merge_perm_maps(
            self._map(("DT1", 0, 0), read=1), self._map(("DT2", 0, 0), read=1), "Add")
        self.assertEqual(set(result), {("DT1", 0, 0), ("DT2", 0, 0)})

    def test_add_keep_current_only_fills_in_missing_rules(self):
        current = {**self._map(read=1), **self._map(("DT2", 0, 0), read=1)}
        new = {**self._map(write=1), **self._map(("DT3", 0, 0), write=1)}
        result = utils.merge_perm_maps(current, new, "Add", "Keep Current")
        self.assertEqual(result[self.KEY]["read"], 1)
        self.assertEqual(result[self.KEY]["write"], 0)  # current rule wins
        self.assertIn(("DT2", 0, 0), result)
        self.assertEqual(result[("DT3", 0, 0)]["write"], 1)  # missing rule filled in

    def test_add_take_new_lets_the_added_role_win_on_shared_rules(self):
        current = {**self._map(read=1), **self._map(("DT2", 0, 0), read=1)}
        result = utils.merge_perm_maps(current, self._map(write=1), "Add", "Take New")
        self.assertEqual(result[self.KEY]["read"], 0)
        self.assertEqual(result[self.KEY]["write"], 1)
        self.assertIn(("DT2", 0, 0), result)  # current-only rules stay

    def test_add_with_no_conflict_option_combines(self):
        result = utils.merge_perm_maps(self._map(read=1), self._map(write=1), "Add", None)
        self.assertEqual(result[self.KEY]["read"], 1)
        self.assertEqual(result[self.KEY]["write"], 1)

    # --- Keep Only Common -------------------------------------------------

    def test_keep_common_keeps_only_flags_common_to_both_maps(self):
        result = utils.merge_perm_maps(
            self._map(read=1, write=1), self._map(write=1), "Keep Only Common")
        self.assertEqual(result[self.KEY]["read"], 0)
        self.assertEqual(result[self.KEY]["write"], 1)

    def test_keep_common_drops_keys_missing_from_either_map(self):
        result = utils.merge_perm_maps(
            self._map(("DT1", 0, 0), read=1), self._map(("DT2", 0, 0), read=1), "Keep Only Common")
        self.assertEqual(result, {})

    # --- Remove Actions -----------------------------------------------------

    def test_remove_actions_subtracts_flags_for_shared_keys(self):
        result = utils.merge_perm_maps(
            self._map(read=1, write=1), self._map(write=1), "Remove Actions")
        self.assertEqual(result[self.KEY]["read"], 1)
        self.assertEqual(result[self.KEY]["write"], 0)

    def test_remove_actions_leaves_keys_missing_from_the_second_map_untouched(self):
        result = utils.merge_perm_maps(self._map(read=1), {}, "Remove Actions")
        self.assertEqual(result[self.KEY]["read"], 1)

    def test_remove_actions_also_removes_actions_that_depend_on_them(self):
        result = utils.merge_perm_maps(
            self._map(read=1, write=1, submit=1, cancel=1, amend=1),
            self._map(write=1),
            "Remove Actions",
        )
        flags = result[self.KEY]
        self.assertEqual(flags["read"], 1)
        self.assertEqual((flags["submit"], flags["cancel"], flags["amend"]), (0, 0, 0))

    def test_removing_read_removes_everything_but_select(self):
        result = utils.merge_perm_maps(
            self._map(select=1, read=1, write=1, report=1, print=1),
            self._map(read=1),
            "Remove Actions",
        )
        flags = result[self.KEY]
        self.assertEqual(flags["select"], 1)
        self.assertFalse(any(flags[f] for f in utils.PERM_FLAGS if f != "select"))

    # --- Remove Doctypes ------------------------------------------------------

    def test_remove_doctypes_drops_every_rule_on_a_covered_doctype(self):
        current = {
            ("DT", 0, 0): utils.get_perm_flags(perm(read=1)),
            ("DT", 1, 0): utils.get_perm_flags(perm(write=1)),
            ("DT", 0, 1): utils.get_perm_flags(perm(delete=1)),
            ("Other", 0, 0): utils.get_perm_flags(perm(read=1)),
        }
        # B only has a level-0 rule on DT: still removes every DT rule.
        result = utils.merge_perm_maps(current, self._map(select=1), "Remove Doctypes")
        self.assertEqual(set(result), {("Other", 0, 0)})

    def test_invalid_action_effect_raises(self):
        self.assertRaises(
            Exception, utils.merge_perm_maps, {}, self._map(read=1), "Not A Real Effect")


class TestFlagProblems(UnitTestCase):
    def test_valid_rule_has_no_problems(self):
        self.assertEqual(utils.find_flag_problems({"read": 1, "write": 1, "submit": 1}), [])

    def test_reports_dependencies_frappe_would_reject(self):
        problems = utils.find_flag_problems({"read": 1, "cancel": 1, "import": 1})
        self.assertIn("Cancel without Submit", problems)
        self.assertIn("Cancel without Write", problems)
        self.assertIn("Import without Create", problems)

    def test_reports_actions_without_read(self):
        self.assertIn("actions without Read", utils.find_flag_problems({"write": 1}))


class TestShakePermTree(UnitTestCase):
    def test_drops_entries_with_all_flags_zero(self):
        perm_map = {("DT", 0, 0): utils.get_perm_flags(perm())}
        self.assertEqual(utils.shake_perm_tree(perm_map), {})

    def test_keeps_entries_with_any_flag_granted(self):
        perm_map = {("DT", 0, 0): utils.get_perm_flags(perm(read=1))}
        self.assertIn(("DT", 0, 0), utils.shake_perm_tree(perm_map))


class TestPermListRoundTrip(UnitTestCase):
    def test_map_to_list_and_back(self):
        perm_map = {
            ("B", 0, 0): utils.get_perm_flags(perm(read=1)),
            ("A", 1, 1): utils.get_perm_flags(perm(write=1)),
        }
        as_list = utils.perm_map_to_list(perm_map)
        self.assertEqual([p["parent"] for p in as_list], ["A", "B"])  # sorted
        self.assertEqual(utils.perm_list_to_map(as_list), perm_map)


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


class TestPlanRolePerms(UnitTestCase):
    def setUp(self):
        f = lambda **k: utils.get_perm_flags(perm(**k))  # noqa: E731
        self.existing = {("Shared", 0, 0): f(read=1), ("Old", 0, 0): f(read=1)}
        self.result = {("Shared", 0, 0): f(write=1), ("New", 0, 0): f(read=1)}

    def plan(self, conflict, leftover):
        return utils.plan_role_perms(self.result, self.existing, conflict, leftover)

    def test_replace_completely_gives_exactly_the_result(self):
        self.assertEqual(self.plan("Take New", "Delete"), self.result)

    def test_update_lets_built_rules_win_and_keeps_the_rest(self):
        after = self.plan("Take New", "Keep")
        self.assertEqual(after[("Shared", 0, 0)]["read"], 0)
        self.assertEqual(after[("Shared", 0, 0)]["write"], 1)
        self.assertIn(("Old", 0, 0), after)
        self.assertIn(("New", 0, 0), after)

    def test_only_add_whats_missing_leaves_existing_rules_alone(self):
        after = self.plan("Keep Current", "Keep")
        self.assertEqual(after[("Shared", 0, 0)]["read"], 1)
        self.assertEqual(after[("Shared", 0, 0)]["write"], 0)
        self.assertIn(("Old", 0, 0), after)
        self.assertIn(("New", 0, 0), after)

    def test_add_to_it_combines_and_never_removes(self):
        after = self.plan("Combine Actions", "Keep")
        self.assertEqual(after[("Shared", 0, 0)]["read"], 1)
        self.assertEqual(after[("Shared", 0, 0)]["write"], 1)
        self.assertIn(("Old", 0, 0), after)

    def test_combine_and_delete_keeps_only_built_rules(self):
        after = self.plan("Combine Actions", "Delete")
        self.assertNotIn(("Old", 0, 0), after)
        self.assertEqual(after[("Shared", 0, 0)]["read"], 1)


class TestDiffPermMaps(UnitTestCase):
    def test_statuses(self):
        f = lambda **k: utils.get_perm_flags(perm(**k))  # noqa: E731
        before = {("Same", 0, 0): f(read=1), ("Gone", 0, 0): f(read=1), ("Edit", 0, 0): f(read=1)}
        after = {("Same", 0, 0): f(read=1), ("New", 0, 0): f(read=1), ("Edit", 0, 0): f(write=1)}
        rows = {r["parent"]: r for r in utils.diff_perm_maps(before, after)}
        self.assertEqual(rows["Same"]["status"], "unchanged")
        self.assertEqual(rows["Gone"]["status"], "removed")
        self.assertEqual(rows["New"]["status"], "added")
        self.assertEqual(rows["Edit"]["status"], "changed")
        self.assertEqual(rows["Edit"]["before"]["read"], 1)
        self.assertEqual(rows["Edit"]["after"]["write"], 1)
        self.assertEqual(
            utils.summarize_diff(rows.values()),
            {"added": 1, "removed": 1, "changed": 1, "unchanged": 1})


class TestCreatePermForRole(UnitTestCase):
    def setUp(self):
        self._original = utils.create_custom_perm
        self.created = []
        utils.create_custom_perm = lambda perm_dict: self.created.append(perm_dict)

    def tearDown(self):
        utils.create_custom_perm = self._original

    def test_create_perm_for_role_always_attaches_the_target_role(self):
        # Regression: creating a permission from a build-result key must
        # never end up attached to a source role.
        utils.create_perm_for_role("TargetRole", ("DT", 0, 0), {"read": 1})
        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0]["role"], "TargetRole")
        self.assertEqual(self.created[0]["parent"], "DT")
        self.assertEqual(self.created[0]["read"], 1)
