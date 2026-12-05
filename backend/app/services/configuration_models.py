"""Strict, versioned configuration documents and approved profile verification."""

import json
import math
import os
import re
import stat
from itertools import islice
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from app.services.campaign_attribution import MAX_CAMPAIGN_COMBINATIONS, VALUE as CAMPAIGN_VALUE, campaign_key
from app.services.commercial_config import CommercialConfig, SettingsModel, validate_commercial_config
from app.services.commercial_features import (
    MAX_ANALYTICS_DATABASE_BYTES, MAX_ANALYTICS_RETENTION, MIN_ANALYTICS_DATABASE_BYTES, MIN_ANALYTICS_RETENTION,
    MAX_COMMERCIAL_SETTING, MIN_COMMERCIAL_DATABASE_BYTES,
)
from app.services.estimate_inputs import digest
from app.services.printing_config import PROJECT_ROOT
from app.services.temp_storage import TEMP_CLEANUP_MAX_SECONDS

MAX_DOCUMENT_BYTES = 64 * 1024
MAX_PROFILE_BYTES = 256 * 1024
MAX_BUNDLE_BYTES = 2 * 1024 * 1024
MachineKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,47}$")]
MATERIAL_KEY_PATTERN = r"^[A-Z][A-Z0-9_]{0,47}$"
PROFILE_NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\.json$"
MaterialKey = Annotated[str, StringConstraints(pattern=MATERIAL_KEY_PATTERN)]
ProfileName = Annotated[str, StringConstraints(pattern=PROFILE_NAME_PATTERN)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")]
ProfileKey = Annotated[str, StringConstraints(pattern=r"^(printers|processes|filaments)/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\.json$")]
ProfileHash = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Version = Annotated[int, Field(ge=1, le=1)]


class ConfigurationInvalid(ValueError):
    """Fixed validation diagnostics safe to show to an authenticated operator."""


class ReservedSection(SettingsModel):
    schema_version: Version


CampaignSlug = Annotated[str, StringConstraints(pattern=f"^{CAMPAIGN_VALUE.pattern}$")]


class Campaign(SettingsModel):
    utm_source: CampaignSlug
    utm_medium: CampaignSlug | None = None
    utm_campaign: CampaignSlug | None = None
    utm_content: CampaignSlug | None = None
    utm_term: CampaignSlug | None = None


class AnalyticsPreferences(SettingsModel):
    measurement: bool
    campaign_attribution: bool
    campaigns: list[Campaign] = Field(max_length=MAX_CAMPAIGN_COMBINATIONS)
    retention_seconds: int = Field(ge=MIN_ANALYTICS_RETENTION, le=MAX_ANALYTICS_RETENTION)
    database_bytes: int = Field(ge=MIN_ANALYTICS_DATABASE_BYTES, le=MAX_ANALYTICS_DATABASE_BYTES)

    @model_validator(mode="after")
    def unique_campaigns(self):
        keys = {campaign_key(campaign.model_dump(exclude_none=True)) for campaign in self.campaigns}
        if len(keys) != len(self.campaigns):
            raise ValueError("Campaign combinations must be unique.")
        return self


class AnalyticsSection(ReservedSection):
    preferences: AnalyticsPreferences | None = None


CommercialSetting = Annotated[int, Field(ge=1, le=MAX_COMMERCIAL_SETTING)]


class StoragePreferences(SettingsModel):
    estimate_retention_seconds: CommercialSetting
    manufacturing_retention_seconds: CommercialSetting
    manufacturing_bytes: CommercialSetting
    commercial_database_bytes: int = Field(ge=MIN_COMMERCIAL_DATABASE_BYTES, le=MAX_COMMERCIAL_SETTING)
    temporary_retention_seconds: int = Field(gt=0, le=9_007_199_254_740_991)
    temporary_cleanup_interval_seconds: int = Field(gt=0, le=TEMP_CLEANUP_MAX_SECONDS)


class StorageSection(ReservedSection):
    preferences: StoragePreferences | None = None


class Volume(SettingsModel):
    x: float = Field(gt=0, le=10000)
    y: float = Field(gt=0, le=10000)
    z: float = Field(gt=0, le=10000)


class Machine(SettingsModel):
    label: Label
    pricing_name: Label
    nozzle_diameter_mm: float = Field(gt=0, le=10)
    build_volume_mm: Volume
    machine_profile: ProfileName | None = None
    quoting_enabled: bool
    profile_ready: bool
    operational: bool


class Material(SettingsModel):
    label: Label
    filament_profile: ProfileName
    qualities: list[MachineKey] = Field(min_length=1, max_length=32)


class Quality(SettingsModel):
    label: Label
    layer_height_mm: float = Field(gt=0, le=10)
    process_profile: ProfileName


class Catalogue(SettingsModel):
    default_machine: MachineKey
    default_material: MaterialKey
    default_quality: MachineKey
    machines: dict[MachineKey, Machine] = Field(min_length=1, max_length=32)
    materials: dict[MaterialKey, Material] = Field(min_length=1, max_length=32)
    qualities: dict[MachineKey, Quality] = Field(min_length=1, max_length=32)


class Configuration(SettingsModel):
    schema_version: Version
    pricing: CommercialConfig
    catalogue: Catalogue
    machine_order: list[MachineKey] = Field(min_length=1, max_length=32)
    integrations: ReservedSection
    analytics: AnalyticsSection
    storage: StorageSection

    def ordered_catalogue(self):
        data = self.catalogue.model_dump(mode="json", exclude_none=True)
        data["machines"] = {key: data["machines"][key] for key in self.machine_order}
        return data


class ConfigurationExport(SettingsModel):
    format_version: Version
    configuration: Configuration
    profile_hashes: dict[ProfileKey, ProfileHash] = Field(max_length=96)


class FilamentProfile(SettingsModel):
    name: ProfileName
    material_id: MaterialKey


class ManagedFilamentProfile(FilamentProfile):
    label: Label


def strict_json(data):
    def unique(pairs):
        values = dict(pairs)
        if len(pairs) != len(values):
            raise ConfigurationInvalid("Duplicate JSON fields are unsupported.")
        return values

    def invalid(_):
        raise ConfigurationInvalid("JSON numbers must be finite.")

    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)


def profile_bytes(category, name, root):
    # The strict name type admits basenames only. Pin the approved directories
    # and open the final regular file without following symlinks.
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    base = os.open(root, directory_flags)
    try:
        directory = os.open(category, directory_flags, dir_fd=base)
        try:
            descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PROFILE_BYTES:
                    raise ConfigurationInvalid("A profile is invalid or exceeds its size limit.")
                data = stream.read(MAX_PROFILE_BYTES + 1)
                if len(data) > MAX_PROFILE_BYTES:
                    raise ConfigurationInvalid("A profile exceeds its size limit.")
                return data
        finally:
            os.close(directory)
    finally:
        os.close(base)


def available_filament_profiles(root):
    """Offer bounded, read-only choices from the installed profile directory."""
    root = root if root is not None else PROJECT_ROOT / "profiles"
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        base = os.open(root, flags)
        try:
            directory = os.open("filaments", flags, dir_fd=base)
            try:
                with os.scandir(directory) as entries:
                    names = {entry.name for entry in islice(entries, 128)
                             if re.fullmatch(PROFILE_NAME_PATTERN, entry.name) and entry.is_file(follow_symlinks=False)}
            finally:
                os.close(directory)
        finally:
            os.close(base)
    except OSError:
        return []

    choices = []
    remaining = MAX_BUNDLE_BYTES
    for name in sorted(names):
        if remaining < MAX_PROFILE_BYTES or len(choices) >= 64:
            break
        try:
            data = profile_bytes("filaments", name, root)
            remaining -= len(data)
            profile = strict_json(data)
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(profile, dict) or profile.get("type") != "filament":
            continue
        materials = profile.get("filament_type")
        if (isinstance(materials, list) and len(materials) == 1 and isinstance(materials[0], str)
                and re.fullmatch(MATERIAL_KEY_PATTERN, materials[0])):
            choices.append(FilamentProfile(name=name, material_id=materials[0]))
    return choices


def profile_references(config):
    catalogue = config.catalogue
    return {
        "printers": {machine.machine_profile for machine in catalogue.machines.values() if machine.machine_profile},
        "processes": {quality.process_profile for quality in catalogue.qualities.values()},
        "filaments": {material.filament_profile for material in catalogue.materials.values()},
    }


def validate_configuration(config, *, production=False, expected=None, root=None, loader=None):
    catalogue = config.catalogue
    if len(config.machine_order) != len(catalogue.machines) or set(config.machine_order) != set(catalogue.machines):
        raise ConfigurationInvalid("Machine order must contain each configured machine exactly once.")
    if (catalogue.default_machine not in catalogue.machines or catalogue.default_material not in catalogue.materials
            or catalogue.default_quality not in catalogue.materials[catalogue.default_material].qualities):
        raise ConfigurationInvalid("The default machine, material and quality must form valid catalogue selections.")
    try:
        validate_commercial_config(config.pricing, config.ordered_catalogue(), production=production)
    except ValueError as exc:
        raise ConfigurationInvalid(str(exc)) from None

    root = root if root is not None else PROJECT_ROOT / "profiles"
    profiles = {}
    bytes_by_key = {}
    size = 0
    try:
        for category, names in profile_references(config).items():
            for name in sorted(names):
                key = f"{category}/{name}"
                data = loader(category, name) if loader is not None else profile_bytes(category, name, root)
                size += len(data)
                if size > MAX_BUNDLE_BYTES:
                    raise ConfigurationInvalid("The profile bundle exceeds its size limit.")
                profile = strict_json(data)
                if not isinstance(profile, dict):
                    raise ConfigurationInvalid("A referenced profile has an invalid JSON schema.")
                profiles[key] = profile
                bytes_by_key[key] = data
    except ConfigurationInvalid:
        raise
    except (OSError, ValueError, RecursionError):
        raise ConfigurationInvalid("An approved profile is missing, unreadable or malformed.") from None

    for material_id, material in catalogue.materials.items():
        if len(set(material.qualities)) != len(material.qualities) or not set(material.qualities) <= catalogue.qualities.keys():
            raise ConfigurationInvalid("Material quality references must be unique and exist in the catalogue.")
        profile = profiles[f"filaments/{material.filament_profile}"]
        if profile.get("type") != "filament" or profile.get("filament_type") != [material_id]:
            raise ConfigurationInvalid("A filament profile does not match its material.")
    for quality in catalogue.qualities.values():
        profile = profiles[f"processes/{quality.process_profile}"]
        if profile.get("type") != "process" or not number_matches(profile.get("layer_height"), quality.layer_height_mm):
            raise ConfigurationInvalid("A process profile does not match its quality layer height.")
    for machine in catalogue.machines.values():
        if (machine.quoting_enabled or machine.profile_ready) and not machine.machine_profile:
            raise ConfigurationInvalid("A quoting or profile-ready machine needs an approved printer profile.")
        if machine.quoting_enabled and not machine.profile_ready:
            raise ConfigurationInvalid("An enabled machine needs verified profile readiness.")
        if machine.machine_profile:
            validate_printer(machine, profiles, catalogue)

    hashes = {key: digest(data) for key, data in bytes_by_key.items()}
    if expected is not None and hashes != expected:
        raise ConfigurationInvalid("Approved profile contents differ from the recorded fingerprints.")
    return hashes, bytes_by_key


def number_matches(value, expected):
    try:
        return math.isclose(float(value), expected, rel_tol=0, abs_tol=1e-8)
    except (TypeError, ValueError, OverflowError):
        return False


def validate_printer(machine, profiles, catalogue):
    profile = profiles[f"printers/{machine.machine_profile}"]
    volume = machine.build_volume_mm
    try:
        nozzle, = profile["nozzle_diameter"]
        area = [(float(x), float(y)) for x, y in (corner.split("x") for corner in profile["printable_area"])]
        xs, ys = zip(*area)
        safe_area = (len(set(area)) >= 3 and all(math.isfinite(value) for value in (*xs, *ys))
                     and volume.x <= max(xs) - min(xs) and volume.y <= max(ys) - min(ys))
        height = float(profile["printable_height"])
        if (profile.get("type") != "machine" or not number_matches(nozzle, machine.nozzle_diameter_mm)
                or not math.isfinite(height) or volume.z > height or not safe_area):
            raise ValueError
        printer = profile["inherits"]
        if not isinstance(printer, str) or not printer:
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ConfigurationInvalid("A printer profile does not support its machine dimensions or nozzle.") from None

    if machine.profile_ready:
        for material in catalogue.materials.values():
            choices = [profiles[f"filaments/{material.filament_profile}"]]
            choices += [profiles[f"processes/{catalogue.qualities[key].process_profile}"] for key in material.qualities]
            for choice in choices:
                compatible = choice.get("compatible_printers")
                if not isinstance(compatible, list) or printer not in compatible:
                    raise ConfigurationInvalid("A ready machine is incompatible with a selectable material or quality.")
