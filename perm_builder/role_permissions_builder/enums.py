from enum import Enum


class BuilderBehavior(Enum):
    """Enum for Role Permission Builder Action Effect"""
    OVERRIDE = "Override if Exist"
    SKIP = "Skip if Exist"
    MERGE = "Merge with Exist"


class PermType(Enum):
    """Enum for Role Permission Builder Permission Type"""
    STANDARD = "Standard DocPerm"
    CUSTOM = "Custom DocPerm"
    BOTH = "Both"


class IfOwnerStatus(Enum):
    """Enum for Role Permission Builder If Owner Status"""
    IF_OWNER = "If Owner"
    IF_NOT_OWNER = "If Not Owner"
    BOTH = "Both"


class ActionEffect(Enum):
    """Enum for Role Permission Builder Action Effect"""
    UNION = "Union"
    INTERSECTION = "Intersection"
    DIFFERENCE = "Difference"
