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
    ROLE_PERMISSION_FIELDS = (
        "name",
        "parent",
        "role",
        "permlevel",
        "if_owner",

        *PERM_TYPES,
    )

    def before_validate(self):
        self.set_permlevels()
        self.get_existing_permissions()

    def set_permlevels(self):
        # Set permlevels for each source role
        for role in self.source_roles:
            selected_levels_str = role.selected_levels or ""
            sls = [re.match(r'\d+', l)
                   for l in selected_levels_str.strip().split(" ")]
            # list of ints after regex extract digits from sls
            role.selected_levels_tuple = tuple(
                int(l.group()) for l in sls if l)

    def get_existing_permissions(self):
        # Get existing permissions for the target role
        self.existing_std_perms = self._get_std_role_permissions(self.role)
        self.existing_custom_perms = self._get_custom_role_permissions(self.role)
        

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
        if role.excluded_doctype:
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
        role, parent, permlevel, if_owner = key
        perm_dict = {
            "role": role,
            "parent": parent,
            "permlevel": permlevel,
            "if_owner": if_owner,
        }
        for perm_type in self.PERM_TYPES:
            perm_dict[perm_type] = value.get(perm_type, 0)
        return perm_dict

    def _get_perm_key(self, perm):
        return (perm.role, perm.parent, perm.permlevel, perm.if_owner)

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

    @frappe.whitelist()
    def apply_builder_result(self):
        result = self.build_permissions()

    def before_save(self):
        res = self.build_permissions()
        res = [self._item_to_perm(key, value) for key, value in res.items()]
        # map each item so that drop the fields of perm_types with 0 value
        res = [{k: v for k, v in perm.items() if k not in self.PERM_TYPES or (k in self.PERM_TYPES and v != 0)} for perm in res]
        import json
        self.builder_result = json.dumps(res, indent=4)
