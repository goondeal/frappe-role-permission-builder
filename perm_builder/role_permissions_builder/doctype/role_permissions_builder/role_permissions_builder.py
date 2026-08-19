# Copyright (c) 2026, Ahmad Salamouny and contributors
# For license information, please see license.txt
import json

import frappe
from frappe.model.document import Document

from . import utils
from perm_builder.role_permissions_builder import enums


class RolePermissionsBuilder(Document):
    def before_validate(self):
        self.set_permlevels()
        self.get_existing_permissions()

    def set_permlevels(self):
        # Parse each source role's "Selected Levels" text into a tuple of
        # permlevel integers, used to filter which permissions are pulled.
        for row in self.source_roles:
            row.selected_levels_tuple = utils.parse_levels(row.selected_levels)

    def get_existing_permissions(self):
        # Load the target role's current standard + custom permissions -
        # used both to preview the build result and to diff against it when
        # applying it.
        self.existing_std_perms = utils.get_role_std_permissions(self.role)
        self.existing_custom_perms = utils.get_role_custom_permissions(self.role)

    @frappe.whitelist()
    def build_permissions(self):
        # A whitelisted call can load this document fresh from the DB
        # without ever running `before_validate`, so make sure each source
        # role's level filter is parsed before it's used below.
        self.set_permlevels()
        result = {}
        for row in self.source_roles:
            filters = utils.build_source_role_filters(row)
            role_perm_map = utils.get_role_permissions_map(row, filters)
            # Merge this row's permissions into the running result based on
            # its Action Effect (Union/Intersection/Difference).
            result = utils.merge_perm_maps(result, role_perm_map, row.action_effect)
        return utils.shake_perm_tree(result)

    @frappe.whitelist()
    def get_result_table(self):
        """The computed permissions as a JSON-safe list of plain dicts (one
        per doctype/permlevel/if_owner), for rendering in the "Show Result"
        dialog - build_permissions()'s own dict is keyed by tuples, which
        can't cross the whitelist boundary as-is."""
        result = self.build_permissions()
        return [utils.perm_key_to_dict(key, flags) for key, flags in result.items()]

    def before_save(self):
        self.builder_result = self._build_result_preview()

    def _build_result_preview(self):
        result = self.build_permissions()
        perms = []
        for key, flags in result.items():
            perm = utils.perm_key_to_dict(key, flags)
            # The key doesn't carry a role (see ROLE_KEY_FIELDS) - attach the
            # target role explicitly so the preview reads like the Custom
            # DocPerm rows it will turn into once applied.
            perm["role"] = self.role
            # Drop the zero-value permission type fields so the preview only
            # shows what's actually granted.
            perm = {k: v for k, v in perm.items() if k not in utils.PERM_FLAGS or v}
            perms.append(perm)
        return json.dumps(perms, indent=4)

    @frappe.whitelist()
    def apply_builder_result(self):
        """
        Apply the computed permission set to the target role.

        The result of `build_permissions` is split against the role's
        current permissions into three categories:
            - new: produced by the build, not present on the role yet.
            - common: present on both the build result and the role today.
            - leftover: present on the role today, but not produced by the
              build.

        `common` and `leftover` are resolved according to `builder_behavior`:
            - Override if Exist: common is force-replaced with the built
              result (delete then recreate); leftover is deleted.
            - Skip if Exist: common is left untouched; leftover is kept or
              deleted depending on `action_on_left_perms`.
            - Merge with Exist: common is merged (union) with the built
              result; leftover is always kept.

        Deleting a permission only ever removes a Custom DocPerm, never a
        standard DocPerm, unless `handle_std_perms` is explicitly enabled.

        Returns a summary of how many permission rows were created,
        updated, and deleted, so the caller can report it to the user.
        """
        # A whitelisted call can load this document fresh from the DB
        # without ever running `before_validate`, so make sure the target
        # role's existing permissions are loaded before we diff against them.
        self.get_existing_permissions()

        result = self.build_permissions()
        existing_perms = utils.build_existing_perms_map(
            self.existing_std_perms, self.existing_custom_perms)

        new_perms = {k: v for k, v in result.items() if k not in existing_perms}
        common_perms = {k: v for k, v in result.items() if k in existing_perms}
        leftover_perms = {k: v for k, v in existing_perms.items() if k not in result}

        summary = {"created": 0, "updated": 0, "deleted": 0}
        self._handle_new_perms(new_perms, summary)
        self._handle_common_perms(common_perms, existing_perms, summary)
        self._handle_leftover_perms(leftover_perms, summary)
        return summary

    def _handle_new_perms(self, new_perms, summary):
        # Permissions produced by the build that don't exist on the target
        # role yet: always safe to create.
        for key, flags in new_perms.items():
            utils.create_perm_for_role(self.role, key, flags)
            summary["created"] += 1

    def _handle_common_perms(self, common_perms, existing_perms, summary):
        # Permissions that exist on both the built result and the target
        # role already: how to reconcile them depends on builder_behavior.
        behavior = self.builder_behavior
        for key, result_flags in common_perms.items():
            existing_list = existing_perms[key]

            if behavior == enums.BuilderBehavior.SKIP.value:
                # Leave whatever is already configured on the role as-is.
                continue

            elif behavior == enums.BuilderBehavior.OVERRIDE.value:
                # Force the role to exactly match the built result: wipe out
                # what's there today (respecting handle_std_perms for
                # standard rows) and recreate it from scratch.
                summary["deleted"] += utils.delete_perm_entries(
                    existing_list, delete_std=self.handle_std_perms)
                utils.create_perm_for_role(self.role, key, result_flags)
                summary["created"] += 1

            elif behavior == enums.BuilderBehavior.MERGE.value:
                # Combine what's already granted with what the build
                # produced - merging never takes permissions away.
                merged_flags = utils.union_existing_entries(existing_list, result_flags)
                if utils.update_or_create_custom_perm(self.role, key, existing_list, merged_flags):
                    summary["updated"] += 1
                else:
                    summary["created"] += 1

            else:
                frappe.throw(f"Invalid builder behavior: {behavior}")

    def _handle_leftover_perms(self, leftover_perms, summary):
        # Permissions that exist on the target role today but were not
        # produced by this build at all.
        behavior = self.builder_behavior

        if behavior == enums.BuilderBehavior.MERGE.value:
            # Merge only ever adds/combines permissions, it never removes.
            return

        should_delete = (
            behavior == enums.BuilderBehavior.OVERRIDE.value
            or (
                behavior == enums.BuilderBehavior.SKIP.value
                and self.action_on_left_perms == "Delete"
            )
        )
        if not should_delete:
            return

        for existing_list in leftover_perms.values():
            summary["deleted"] += utils.delete_perm_entries(
                existing_list, delete_std=self.handle_std_perms)
