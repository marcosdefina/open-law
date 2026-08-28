"""Evidence-first legal context packs."""

from .evidence import build_snapshot, compare_snapshots
from .model import JurisdictionPack, ValidationIssue
from .navigation import route_context

__all__ = [
	"JurisdictionPack",
	"ValidationIssue",
	"build_snapshot",
	"compare_snapshots",
	"route_context",
]
__version__ = "0.1.0"
