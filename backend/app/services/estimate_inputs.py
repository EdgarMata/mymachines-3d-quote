"""Pin immutable configuration and profile inputs for a single operation."""

from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import json
from pathlib import Path


APP_VERSION = "0.3.0"
current_inputs = ContextVar("estimate_inputs", default=None)


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(contents):
    return hashlib.sha256(contents).hexdigest()


@lru_cache(maxsize=1)
def application_provenance():
    root = Path(__file__).resolve().parents[1]
    files = {str(path.relative_to(root)): digest(path.read_bytes())
             for path in sorted(root.rglob("*.py"))}
    return {"version": APP_VERSION, "source_sha256": digest(canonical_json(files).encode())}


@dataclass
class EstimateInputs:
    catalogue_json: str
    commercial: object
    profiles: dict = field(default_factory=dict)
    slicer: dict = field(default_factory=dict)
    revision_id: str | None = None
    profile_bundle: dict[str, bytes] | None = None
    profile_engine: dict | None = None

    @classmethod
    def capture(cls):
        from app.services.printing_config import load_printing_config
        from app.services.commercial_config import get_commercial_config
        # Preserve catalogue insertion order: it is part of machine tie-breaking.
        catalogue = json.dumps(load_printing_config(), separators=(",", ":"), allow_nan=False)
        return cls(catalogue, get_commercial_config())

    def profile_copy(self, source, destination, kind):
        if self.profile_bundle is None:
            contents = Path(source).read_bytes()
        else:
            directory = {"printer": "printers", "process": "processes", "filament": "filaments"}[kind]
            contents = self.profile_bundle[f"{directory}/{Path(source).name}"]
        destination.write_bytes(contents)
        self.profiles[kind] = digest(contents)
        return destination

    def provenance(self):
        if set(self.profiles) != {"printer", "process", "filament"}:
            raise ValueError("Incomplete slicing provenance.")
        return {
            "application": application_provenance(),
            "slicer": self.slicer,
            "technical_configuration_sha256": digest(self.catalogue_json.encode()),
            "profiles_sha256": self.profiles,
            **({"managed_configuration_revision": self.revision_id} if self.revision_id else {}),
        }
