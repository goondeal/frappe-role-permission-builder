from enum import Enum


class Conflict(Enum):
    """What to do with a permission rule that both sides already define.

    Used in two places with the same meaning:
        - an "Add" step: "current" is the result built so far, "new" is the
          role being added;
        - applying the build: "current" is the target role as it is today,
          "new" is the built result.
    """
    COMBINE = "Combine Actions"
    KEEP_CURRENT = "Keep Current"
    TAKE_NEW = "Take New"


class LeftoverAction(Enum):
    """What to do with the target role's rules that the build doesn't produce."""
    KEEP = "Keep"
    DELETE = "Delete"


class PermType(Enum):
    """Which of a source role's permission rows to read."""
    STANDARD = "Standard"
    CUSTOM = "Custom"
    # The permissions the role actually has: Custom DocPerm on doctypes that
    # have any, standard DocPerm everywhere else (Frappe's own rule).
    BOTH = "Both"


class IfOwnerStatus(Enum):
    IF_OWNER = "If Owner"
    IF_NOT_OWNER = "If Not Owner"
    BOTH = "Both"


class ActionEffect(Enum):
    """What a step does with its role. The first step is always "start
    from", whatever its action says."""
    ADD = "Add"
    KEEP_COMMON = "Keep Only Common"
    REMOVE_ACTIONS = "Remove Actions"
    REMOVE_DOCTYPES = "Remove Doctypes"
