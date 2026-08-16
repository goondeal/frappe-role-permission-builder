# Copyright (c) 2026, Ahmad Salamouny and contributors
# For license information, please see license.txt
import re
import frappe
from frappe.model.document import Document
from . import utils
from perm_builder.role_permissions_builder import enums


class RolePermissionsBuilder(Document):
    PERM_TYPES = (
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
    )

    ROLE_KEY_FIELDS = (
        "role",
        "parent",
        "permlevel",
        "if_owner",
    )

    ROLE_PERMISSION_FIELDS = (
        "name",
        *ROLE_KEY_FIELDS,
        *PERM_TYPES,
    )

    def before_validate(self):
        self.set_permlevels()
        self.get_existing_permissions()

    def set_permlevels(self):
        # Set permlevels for each source role
        for role in self.source_roles:
            selected_levels_str = role.selected_levels or ""
            role.selected_levels_tuple = tuple(
                int(m) for m in re.findall(r'\d+', selected_levels_str))

    def get_existing_permissions(self):
        # Get existing permissions for the target role
        self.existing_std_perms = self._get_std_role_permissions(self.role)
        self.existing_custom_perms = self._get_custom_role_permissions(
            self.role)

    def _get_filters_for_role(self, role):
        filters = {"role": role.source_role}
        if role.selected_levels_tuple:
            filters["permlevel"] = ("in", role.selected_levels_tuple)
        if role.if_owner_status == "If Owner":
            filters["if_owner"] = 1
        elif role.if_owner_status == "If Not Owner":
            filters["if_owner"] = 0
        if role.included_doctype:
            filters["parent"] = role.included_doctype
        elif role.excluded_doctype:
            filters["parent"] = ("!=", role.excluded_doctype)
        return filters

    def _get_std_role_permissions(self, role, filters={}):
        # Get standard permissions for the given role based on filters
        perms = frappe.get_all(
            "DocPerm",
            fields=self.ROLE_PERMISSION_FIELDS,
            filters={"role": role, **filters},
        )
        return perms

    def _get_custom_role_permissions(self, role, filters={}):
        # Get custom permissions for the given role based on filters
        perms = frappe.get_all(
            "Custom DocPerm",
            fields=self.ROLE_PERMISSION_FIELDS,
            filters={"role": role, **filters},
        )
        return perms

    def _get_role_permissions_map(self, role, **kwargs):
        perms = {}
        # Get standard permissions if applicable
        if role.perm_type in {"Standard", "Both"}:
            perms.update({
                self._get_perm_key(p): self._get_perm_types(p) for p in self._get_std_role_permissions(role, **kwargs)
            })
        # Get and merge custom permissions if applicable
        if role.perm_type in {"Custom", "Both"}:
            custom_perms = self._get_custom_role_permissions(role, **kwargs)
            for perm in custom_perms:
                self._add_item_to_perm_dict(perms, perm)
        return perms

    def _add_item_to_perm_dict(self, perm_dict, perm):
        key = self._get_perm_key(perm)
        val = self._get_perm_types(perm)
        if key in perm_dict:
            # Union the permission types
            perm_dict[key] = self._union_perm_types(perm_dict[key], val)
        else:
            perm_dict[key] = val

    def _perm_to_item(self, perm):
        key = self._get_perm_key(perm)
        value = self._get_perm_types(perm)
        return key, value

    def _item_to_perm(self, key, value):
        perm_dict = dict(zip(self.ROLE_KEY_FIELDS, key))
        for perm_type in self.PERM_TYPES:
            perm_dict[perm_type] = value.get(perm_type, 0)
        return perm_dict

    def _get_perm_key(self, perm):
        return tuple(perm.get(field) for field in self.ROLE_KEY_FIELDS)

    def _get_perm_types(self, perm):
        return {perm_type: perm.get(perm_type, 0) for perm_type in self.PERM_TYPES}

    def _union_perm_types(self, perm1, perm2):
        # Union the permission types of two permissions
        result = {}
        for perm_type in self.PERM_TYPES:
            result[perm_type] = perm1.get(
                perm_type, 0) or perm2.get(perm_type, 0)
        return result

    def _intersect_perm_types(self, perm1, perm2):
        # Intersect the permission types of two permissions
        result = {}
        for perm_type in self.PERM_TYPES:
            result[perm_type] = perm1.get(
                perm_type, 0) and perm2.get(perm_type, 0)
        return result

    def _subtract_perm_types(self, perm1, perm2):
        # Subtract the permission types of perm2 from perm1
        result = {}
        for perm_type in self.PERM_TYPES:
            result[perm_type] = perm1.get(
                perm_type, 0) and not perm2.get(perm_type, 0)
        return result

    def merge_role_perm_maps(self, map1, map2, action_effect):
        result = {k: v for k, v in map1.items()}
        for key, perm_dict in map2.items():
            if action_effect == enums.ActionEffect.UNION.value:
                result[key] = self._union_perm_types(
                    result.get(key, {}), perm_dict)
            elif action_effect == enums.ActionEffect.INTERSECTION.value:
                # The key must exist in both maps to be included in the result
                if key in result:
                    result[key] = self._intersect_perm_types(
                        result[key], perm_dict)
            elif action_effect == enums.ActionEffect.DIFFERENCE.value:
                # The key must exist in the first map to be included in the result
                if key in result:
                    result[key] = self._subtract_perm_types(
                        result[key], perm_dict)
            else:
                frappe.throw(f"Invalid action effect: {action_effect}")
        return result

    def shake_perm_tree(self, perms):
        # Remove keys with all permission types set to 0
        return {key: perm_dict for key, perm_dict in perms.items() if any(perm_dict.values())}

    @frappe.whitelist()
    def build_permissions(self):
        # A whitelisted call can load this document fresh from the DB
        # without ever running `before_validate`, so make sure each source
        # role's level filter is parsed before it's used below.
        self.set_permlevels()
        result = {}
        for role in self.source_roles:
            # init filters
            filters = self._get_filters_for_role(role)
            # Get data
            role_perm_map = self._get_role_permissions_map(
                role, filters=filters)
            # Merge data into result based on the action effect
            result = self.merge_role_perm_maps(
                result, role_perm_map, role.action_effect)

        return self.shake_perm_tree(result)


    def before_save(self):
        self._set_builder_result()

    def _set_builder_result(self):
        result = self.build_permissions()
        result = [self._item_to_perm(k, v) for k, v in result.items()]
        # map each item so that drop the fields of perm_types with 0 value
        result = [{k: v for k, v in perm.items() if k not in self.PERM_TYPES or (
            k in self.PERM_TYPES and v != 0)} for perm in result]
        import json
        self.builder_result = json.dumps(result, indent=4)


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
        existing_perms = self._get_existing_perms_map()

        new_perms = {k: v for k, v in result.items()
                     if k not in existing_perms}
        common_perms = {k: v for k, v in result.items() if k in existing_perms}
        leftover_perms = {k: v for k,
                          v in existing_perms.items() if k not in result}

        summary = {"created": 0, "updated": 0, "deleted": 0}
        self._handle_new_perms(new_perms, summary)
        self._handle_common_perms(common_perms, existing_perms, summary)
        self._handle_leftover_perms(leftover_perms, summary)
        return summary

    def _get_existing_perms_map(self):
        # Group the target role's existing standard + custom permissions by
        # permission key (role, doctype, permlevel, if_owner), tagging each
        # entry with its source ("std"/"custom") and document name, so the
        # rest of the apply logic knows what can safely be updated/deleted.
        existing_perms = {}
        for perm in self.existing_std_perms:
            existing_perms.setdefault(self._get_perm_key(perm), []).append({
                "name": perm.name,
                "perm_type": "std",
                **self._get_perm_types(perm),
            })
        for perm in self.existing_custom_perms:
            existing_perms.setdefault(self._get_perm_key(perm), []).append({
                "name": perm.name,
                "perm_type": "custom",
                **self._get_perm_types(perm),
            })
        return existing_perms

    def _handle_new_perms(self, new_perms, summary):
        # Permissions produced by the build that don't exist on the target
        # role yet: always safe to create.
        for key, flags in new_perms.items():
            self._create_perm(key, flags)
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
                summary["deleted"] += self._delete_perm_entries(
                    existing_list, delete_std=self.handle_std_perms)
                self._create_perm(key, result_flags)
                summary["created"] += 1

            elif behavior == enums.BuilderBehavior.MERGE.value:
                # Combine what's already granted with what the build
                # produced - merging never takes permissions away.
                merged_flags = self._union_existing_entries(
                    existing_list, result_flags)
                if self._update_or_create_custom_perm(key, existing_list, merged_flags):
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
            summary["deleted"] += self._delete_perm_entries(
                existing_list, delete_std=self.handle_std_perms)

    def _create_perm(self, key, flags):
        # Build a Custom DocPerm for `key`, always attached to the target
        # role - never to whatever source role's name is baked into `key` -
        # and save it.
        perm_dict = dict(zip(self.ROLE_KEY_FIELDS, key))
        perm_dict["role"] = self.role
        perm_dict.update(flags)
        utils.create_custom_perm(perm_dict)

    def _delete_perm_entries(self, existing_list, delete_std=False):
        # Delete the Custom DocPerm rows in `existing_list`. Standard
        # DocPerm rows are only removed when `delete_std` is explicitly
        # enabled, since that permanently drops the doctype's built-in rule
        # (it only comes back after the next migration). Returns the number
        # of rows actually deleted.
        deleted = 0
        for entry in existing_list:
            if entry["perm_type"] == "custom":
                utils.delete_custom_perm(entry["name"])
                deleted += 1
            elif delete_std:
                utils.delete_std_perm(entry["name"])
                deleted += 1
        return deleted

    def _union_existing_entries(self, existing_list, result_flags):
        # OR the flags of every existing entry (std + custom) for a
        # permission key together with the freshly built flags.
        merged = {}
        for entry in existing_list:
            merged = self._union_perm_types(merged, entry)
        return self._union_perm_types(merged, result_flags)

    def _update_or_create_custom_perm(self, key, existing_list, flags):
        # Write `flags` to the existing Custom DocPerm for this key, if
        # there is one; otherwise create a new Custom DocPerm (standard
        # rows are never edited directly). Returns True if an existing row
        # was updated, False if a new one was created.
        custom_entry = next(
            (entry for entry in existing_list if entry["perm_type"] == "custom"), None)
        if custom_entry:
            utils.update_custom_perm(custom_entry["name"], flags)
            return True
        self._create_perm(key, flags)
        return False
