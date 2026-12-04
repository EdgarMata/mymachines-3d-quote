"""Allowlisted standalone OrcaSlicer CLI presets for the pinned engine."""

from functools import lru_cache
import json
import math
from pathlib import Path
import re

from app.services.configuration_models import (
    ConfigurationInvalid, MATERIAL_KEY_PATTERN, MAX_PROFILE_BYTES, PROFILE_NAME_PATTERN, strict_json,
)
from app.services.estimate_inputs import digest

CATEGORIES = {"printers": "machine", "filaments": "filament", "processes": "process"}
ENGINE_ROOT = Path("/opt/orca")
ENGINE_VERSION = "2.4.2"
POLICY_VERSION = 1
PRUSA_PRESET = "Prusa MK3S 0.4 nozzle"
DEPENDENCIES = {
    "Prusa/machine/Prusa MK3S 0.4 nozzle.json": (
        "fdm_machine_common", "d2215fda90050c27bf39cc3e3edb2da2c7b42c65be57cabbbd31980c4a2313c8"),
    "Prusa/machine/fdm_machine_common.json": (
        None, "425414a679781f78a9d0f861b167cb136e4e5a2d1b6bc214b38ae1b9e0e1b86b"),
}
KNOWN_OUTPUT_NAME = "{input_filename_base}_{layer_height}mm_{filament_type[initial_tool]}_{printer_model}_{print_time}.gcode"
# This compatibility list comes from the approved CLI presets and the pinned
# PrintConfig definitions. Unknown settings are rejected, including commands.
FIELDS = {
    "printers": frozenset("""
        adaptive_bed_mesh_margin auxiliary_fan bbl_use_printhost bed_custom_model bed_custom_texture
        bed_exclude_area bed_mesh_max bed_mesh_min bed_mesh_probe_distance before_layer_change_gcode
        best_object_pos change_extrusion_role_gcode change_filament_gcode cooling_tube_length
        cooling_tube_retraction default_bed_type default_filament_profile default_print_profile
        deretraction_speed disable_m73 emit_machine_limits_to_gcode enable_filament_ramming
        enable_long_retraction_when_cut extra_loading_move extruder_clearance_height_to_lid
        extruder_clearance_height_to_rod extruder_clearance_radius extruder_colour extruder_offset
        fan_kickstart fan_speedup_overhangs fan_speedup_time from gcode_flavor head_wrap_detect_zone
        high_current_on_filament_swap host_type inherits is_custom_defined layer_change_gcode
        long_retractions_when_cut machine_end_gcode machine_load_filament_time machine_max_acceleration_e
        machine_max_acceleration_extruding machine_max_acceleration_retracting machine_max_acceleration_travel
        machine_max_acceleration_x machine_max_acceleration_y machine_max_acceleration_z machine_max_jerk_e
        machine_max_jerk_x machine_max_jerk_y machine_max_jerk_z machine_max_junction_deviation
        machine_max_speed_e machine_max_speed_x machine_max_speed_y machine_max_speed_z
        machine_min_extruding_rate machine_min_travel_rate machine_pause_gcode machine_start_gcode
        machine_tool_change_time machine_unload_filament_time manual_filament_change max_layer_height
        max_resonance_avoidance_speed min_layer_height min_resonance_avoidance_speed name nozzle_diameter
        nozzle_height nozzle_hrc nozzle_type nozzle_volume parking_pos_retraction pellet_modded_printer
        preferred_orientation printable_area printable_height printer_model printer_notes printer_settings_id
        printer_structure printer_technology printer_variant printhost_authorization_type
        printhost_ssl_ignore_revoke printing_by_object_gcode purge_in_prime_tower resonance_avoidance
        retract_before_wipe retract_length_toolchange retract_lift_above retract_lift_below
        retract_lift_enforce retract_restart_extra retract_restart_extra_toolchange
        retract_when_changing_layer retraction_distances_when_cut retraction_length retraction_minimum_travel
        retraction_speed scan_first_layer silent_mode single_extruder_multi_material support_air_filtration
        support_chamber_temp_control support_multi_bed_types template_custom_gcode thumbnails
        thumbnails_format time_cost time_lapse_gcode travel_slope type upward_compatible_machine
        use_firmware_retraction use_relative_e_distances version wipe wipe_distance z_hop z_hop_types z_offset
    """.split()),
    "filaments": frozenset("""
        additional_cooling_fan_speed bed_type close_fan_the_first_x_layers compatible_printers cool_plate_temp
        cool_plate_temp_initial_layer eng_plate_temp eng_plate_temp_initial_layer fan_cooling_layer_time
        fan_max_speed fan_min_speed filament_cost filament_density filament_deretraction_speed
        filament_diameter filament_end_gcode filament_flow_ratio filament_id filament_max_volumetric_speed
        filament_minimal_purge_on_wipe_tower filament_retract_before_wipe filament_retract_restart_extra
        filament_retract_when_changing_layer filament_retraction_length filament_retraction_minimum_travel
        filament_retraction_speed filament_settings_id filament_soluble filament_start_gcode filament_type
        filament_vendor filament_wipe filament_wipe_distance filament_z_hop from full_fan_speed_layer
        hot_plate_temp hot_plate_temp_initial_layer idle_temperature instantiation name nozzle_temperature
        nozzle_temperature_initial_layer nozzle_temperature_range_high nozzle_temperature_range_low
        overhang_fan_speed overhang_fan_threshold reduce_fan_stop_start_freq setting_id
        slow_down_for_layer_cooling slow_down_layer_time slow_down_min_speed temperature_vitrification type
    """.split()),
    "processes": frozenset("""
        adaptive_layer_height bottom_shell_layers bottom_shell_thickness bottom_surface_pattern bridge_flow
        bridge_no_support bridge_speed brim_object_gap brim_width compatible_printers
        compatible_printers_condition default_acceleration detect_overhang_wall detect_thin_wall draft_shield
        elefant_foot_compensation enable_arc_fitting enable_prime_tower enable_support filename_format from
        gap_infill_speed infill_combination infill_direction infill_wall_overlap initial_layer_acceleration
        initial_layer_infill_speed initial_layer_line_width initial_layer_print_height initial_layer_speed
        inner_wall_acceleration inner_wall_line_width inner_wall_speed instantiation interface_shells
        internal_solid_infill_line_width internal_solid_infill_speed ironing_flow ironing_spacing
        ironing_speed ironing_type layer_height line_width max_travel_detour_distance min_skirt_length
        minimum_sparse_infill_area name outer_wall_acceleration outer_wall_line_width outer_wall_speed
        overhang_1_4_speed overhang_2_4_speed overhang_3_4_speed overhang_4_4_speed prime_tower_width
        print_sequence print_settings_id raft_layers reduce_crossing_wall reduce_infill_retraction resolution
        seam_position setting_id skirt_distance skirt_height skirt_loops slowdown_for_curled_perimeters
        sparse_infill_density sparse_infill_line_width sparse_infill_pattern sparse_infill_speed spiral_mode
        standby_temperature_delta support_base_pattern support_base_pattern_spacing support_bottom_z_distance
        support_filament support_interface_bottom_layers support_interface_filament
        support_interface_loop_pattern support_interface_spacing support_interface_speed
        support_interface_top_layers support_line_width support_object_xy_distance support_on_build_plate_only
        support_speed support_threshold_angle support_top_z_distance support_type top_shell_layers
        top_shell_thickness top_surface_acceleration top_surface_line_width top_surface_pattern
        top_surface_speed travel_acceleration travel_speed tree_support_branch_angle tree_support_wall_count
        tree_support_with_infill type wall_infill_order wall_loops wipe_tower_no_sparse_layers
        xy_contour_compensation xy_hole_compensation
    """.split()),
}

# Reviewed printer instructions from the existing presets. These are output
# templates, never host post-processing settings. New plain commands below
# cannot include macros or comments that could manufacture statistics.
REVIEWED_GCODE = {
    "1d0d9ee9b0472146304d52a4cd0c6b47de49c9fe0e3d676ad93863ae1ad7dc0a",
    "43d19328811a140971bf03a59a148d489512adc9ded9a6008563f9e35aaf2933",
    "6959ea732c861892a0c288b31d82a58866b6daeb6c9c300a9ec60b0ccf05e27f",
    "6b86b273ff34fce19d6b804eff5a3f5747ada4eaa22f1d49c01e52ddb7875b4b",
    "77ff59a74058d02f887ca8176a75544a0b9345da5b754a0b7221d325fb039eaf",
    "9e362cff6fff53e63cf693ab5b9627da37a3d014487b15ff6b533e0224fb7745",
    "9f63c260886fcb089315aafd801b4b5b741e834247ec313875329ed8c5c59a37",
    "a1f764497ae09451f1d210ee30a36aca25fe99aa765e77e888c42b5e4b77002b",
    "ff43beac5acd4d872ded9a29509405af1dffe42773a5c2b616a74b9f67676207",
}

REVIEWED_PRINTER_NOTES = "1182ec3b565090d65265f3209970ec073cb72dcffc0dbeb54ba336444f17f407"

SAFE_VALUE = re.compile(r"[A-Za-z0-9_ +.,%@()#\-]*")
SAFE_COMMAND = re.compile(r"[GMT][0-9]{1,6}(?:[ \t]+[A-Z][-+]?\d+(?:\.\d+)?)*")
SAFE_NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?%?")

# CLI settings retain their text or flat-array representation. Numeric
# tokens are checked before the native engine can interpret them.
ARRAY_FIELDS = frozenset("""
    additional_cooling_fan_speed bed_exclude_area bed_type close_fan_the_first_x_layers compatible_printers
    cool_plate_temp cool_plate_temp_initial_layer default_filament_profile deretraction_speed eng_plate_temp
    eng_plate_temp_initial_layer extruder_colour extruder_offset fan_cooling_layer_time fan_max_speed
    fan_min_speed filament_cost filament_density filament_deretraction_speed filament_diameter
    filament_end_gcode filament_flow_ratio filament_max_volumetric_speed filament_minimal_purge_on_wipe_tower
    filament_retract_before_wipe filament_retract_restart_extra filament_retract_when_changing_layer
    filament_retraction_length filament_retraction_minimum_travel filament_retraction_speed
    filament_settings_id filament_soluble filament_start_gcode filament_type filament_vendor filament_wipe
    filament_wipe_distance filament_z_hop full_fan_speed_layer head_wrap_detect_zone hot_plate_temp
    hot_plate_temp_initial_layer long_retractions_when_cut machine_max_acceleration_e
    machine_max_acceleration_extruding machine_max_acceleration_retracting machine_max_acceleration_travel
    machine_max_acceleration_x machine_max_acceleration_y machine_max_acceleration_z machine_max_jerk_e
    machine_max_jerk_x machine_max_jerk_y machine_max_jerk_z machine_max_junction_deviation
    machine_max_speed_e machine_max_speed_x machine_max_speed_y machine_max_speed_z machine_min_extruding_rate
    machine_min_travel_rate max_layer_height min_layer_height nozzle_diameter nozzle_temperature
    nozzle_temperature_initial_layer nozzle_temperature_range_high nozzle_temperature_range_low
    overhang_fan_speed overhang_fan_threshold printable_area reduce_fan_stop_start_freq retract_before_wipe
    retract_length_toolchange retract_lift_above retract_lift_below retract_lift_enforce retract_restart_extra
    retract_restart_extra_toolchange retract_when_changing_layer retraction_distances_when_cut
    retraction_length retraction_minimum_travel retraction_speed slow_down_for_layer_cooling
    slow_down_layer_time slow_down_min_speed temperature_vitrification travel_slope upward_compatible_machine
    wipe wipe_distance z_hop z_hop_types
""".split())
NUMERIC_FIELDS = frozenset("""
    adaptive_bed_mesh_margin adaptive_layer_height additional_cooling_fan_speed auxiliary_fan
    bbl_use_printhost bottom_shell_layers bottom_shell_thickness bridge_flow bridge_no_support bridge_speed
    brim_object_gap brim_width close_fan_the_first_x_layers cool_plate_temp cool_plate_temp_initial_layer
    cooling_tube_length cooling_tube_retraction default_acceleration deretraction_speed detect_overhang_wall
    detect_thin_wall disable_m73 elefant_foot_compensation emit_machine_limits_to_gcode enable_arc_fitting
    enable_filament_ramming enable_long_retraction_when_cut enable_prime_tower enable_support eng_plate_temp
    eng_plate_temp_initial_layer extra_loading_move extruder_clearance_height_to_lid
    extruder_clearance_height_to_rod extruder_clearance_radius fan_cooling_layer_time fan_kickstart
    fan_max_speed fan_min_speed fan_speedup_overhangs fan_speedup_time filament_cost filament_density
    filament_deretraction_speed filament_diameter filament_flow_ratio filament_max_volumetric_speed
    filament_minimal_purge_on_wipe_tower filament_retract_before_wipe filament_retract_restart_extra
    filament_retract_when_changing_layer filament_retraction_length filament_retraction_minimum_travel
    filament_retraction_speed filament_soluble filament_wipe filament_wipe_distance filament_z_hop
    full_fan_speed_layer gap_infill_speed high_current_on_filament_swap hot_plate_temp
    hot_plate_temp_initial_layer idle_temperature infill_combination infill_direction infill_wall_overlap
    initial_layer_acceleration initial_layer_infill_speed initial_layer_line_width initial_layer_print_height
    initial_layer_speed inner_wall_acceleration inner_wall_line_width inner_wall_speed interface_shells
    internal_solid_infill_line_width internal_solid_infill_speed ironing_flow ironing_spacing ironing_speed
    is_custom_defined layer_height line_width long_retractions_when_cut machine_load_filament_time
    machine_max_acceleration_e machine_max_acceleration_extruding machine_max_acceleration_retracting
    machine_max_acceleration_travel machine_max_acceleration_x machine_max_acceleration_y
    machine_max_acceleration_z machine_max_jerk_e machine_max_jerk_x machine_max_jerk_y machine_max_jerk_z
    machine_max_junction_deviation machine_max_speed_e machine_max_speed_x machine_max_speed_y
    machine_max_speed_z machine_min_extruding_rate machine_min_travel_rate machine_tool_change_time
    machine_unload_filament_time manual_filament_change max_layer_height max_resonance_avoidance_speed
    max_travel_detour_distance min_layer_height min_resonance_avoidance_speed min_skirt_length
    minimum_sparse_infill_area nozzle_diameter nozzle_height nozzle_hrc nozzle_temperature
    nozzle_temperature_initial_layer nozzle_temperature_range_high nozzle_temperature_range_low nozzle_volume
    outer_wall_acceleration outer_wall_line_width outer_wall_speed overhang_1_4_speed overhang_2_4_speed
    overhang_3_4_speed overhang_4_4_speed overhang_fan_speed overhang_fan_threshold parking_pos_retraction
    pellet_modded_printer preferred_orientation prime_tower_width printable_height printer_variant
    printhost_ssl_ignore_revoke purge_in_prime_tower raft_layers reduce_crossing_wall
    reduce_fan_stop_start_freq reduce_infill_retraction resolution resonance_avoidance retract_before_wipe
    retract_length_toolchange retract_lift_above retract_lift_below retract_restart_extra
    retract_restart_extra_toolchange retract_when_changing_layer retraction_distances_when_cut
    retraction_length retraction_minimum_travel retraction_speed scan_first_layer silent_mode
    single_extruder_multi_material skirt_distance skirt_height skirt_loops slow_down_for_layer_cooling
    slow_down_layer_time slow_down_min_speed slowdown_for_curled_perimeters sparse_infill_density
    sparse_infill_line_width sparse_infill_speed spiral_mode standby_temperature_delta support_air_filtration
    support_base_pattern_spacing support_bottom_z_distance support_chamber_temp_control support_filament
    support_interface_bottom_layers support_interface_filament support_interface_loop_pattern
    support_interface_spacing support_interface_speed support_interface_top_layers support_line_width
    support_multi_bed_types support_object_xy_distance support_on_build_plate_only support_speed
    support_threshold_angle support_top_z_distance temperature_vitrification time_cost top_shell_layers
    top_shell_thickness top_surface_acceleration top_surface_line_width top_surface_speed travel_acceleration
    travel_slope travel_speed tree_support_branch_angle tree_support_wall_count tree_support_with_infill
    use_firmware_retraction use_relative_e_distances wall_loops wipe wipe_distance wipe_tower_no_sparse_layers
    xy_contour_compensation xy_hole_compensation z_hop z_offset
""".split())
NULLABLE_NUMERIC_FIELDS = frozenset("""
    filament_deretraction_speed filament_retract_before_wipe filament_retract_restart_extra
    filament_retract_when_changing_layer filament_retraction_length filament_retraction_minimum_travel
    filament_retraction_speed filament_wipe filament_wipe_distance filament_z_hop
""".split())

INERT_FIELDS = {
    "bed_custom_model": "",
    "bed_custom_texture": "",
    "bbl_use_printhost": "0",
    "host_type": "prusalink",
    "printhost_authorization_type": "key",
    "printhost_ssl_ignore_revoke": "0",
    "compatible_printers_condition": "",
}


@lru_cache(maxsize=1)
def pinned_engine():
    """Fingerprint the bundled system presets used by the supported printer family."""
    try:
        build = strict_json((ENGINE_ROOT / "quote-build.json").read_bytes())
        if build.get("version") != ENGINE_VERSION or build.get("architecture") not in {"amd64", "arm64"}:
            raise ValueError
        dependencies = {}
        for path, (parent, fingerprint) in DEPENDENCIES.items():
            raw = (ENGINE_ROOT / "resources/profiles" / path).read_bytes()
            if digest(raw) != fingerprint:
                raise ValueError
            info = strict_json(raw)
            if info.get("inherits") != parent or info.get("name") != Path(path).stem or info.get("type") != "machine":
                raise ValueError
            dependencies[info["name"]] = fingerprint
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise ConfigurationInvalid("The pinned OrcaSlicer build or its approved dependencies are unavailable.") from exc
    return {"name": "OrcaSlicer", **build, "dependencies": dependencies, "policy": POLICY_VERSION}


def _validate_gcode(value):
    if not value or digest(value.encode()) in REVIEWED_GCODE:
        return
    if len(value) > 4096 or not all(SAFE_COMMAND.fullmatch(line.strip()) for line in value.splitlines() if line.strip()):
        raise ConfigurationInvalid("The profile contains an unsupported G-code template.")


def _validate_field(key, value):
    if (key in ARRAY_FIELDS) != isinstance(value, list):
        raise ConfigurationInvalid("A profile field has the wrong scalar or array format.")
    values = value if isinstance(value, list) else [value]
    if len(values) > 32 or any(not isinstance(item, str) or len(item) > 4096
                               or any(0xD800 <= ord(char) <= 0xDFFF for char in item) for item in values):
        raise ConfigurationInvalid("Profile fields must be short text values or flat text arrays.")
    for item in values:
        if key in NUMERIC_FIELDS and not SAFE_NUMBER.fullmatch(item) and not (
                key in NULLABLE_NUMERIC_FIELDS and item == "nil"):
            raise ConfigurationInvalid("A numeric profile setting has an invalid value.")
        if key in INERT_FIELDS:
            if value != INERT_FIELDS[key]:
                raise ConfigurationInvalid("External profile resources and printer host settings are unsupported.")
        elif key.endswith("_gcode"):
            _validate_gcode(item)
        elif key == "filename_format":
            if value != KNOWN_OUTPUT_NAME:
                raise ConfigurationInvalid("Custom output filename expressions are unsupported.")
        elif key == "printer_notes":
            if digest(item.encode()) != REVIEWED_PRINTER_NOTES and (not SAFE_VALUE.fullmatch(item) or len(item) > 1024):
                raise ConfigurationInvalid("Printer notes exceed supported limits.")
        elif key in {"thumbnails", "wall_infill_order"}:
            if not (re.fullmatch(r"[0-9]{1,3}x[0-9]{1,3}/PNG", item) if key == "thumbnails"
                    else item in {"inner wall/outer wall/infill", "outer wall/inner wall/infill"}):
                raise ConfigurationInvalid("The profile uses an unsupported format setting.")
        elif not SAFE_VALUE.fullmatch(item) or item.lower() in {"nan", "inf", "infinity", "-inf", "+inf"}:
            raise ConfigurationInvalid("Profile settings contain unsupported values.")
        elif SAFE_NUMBER.fullmatch(item):
            number = float(item.rstrip("%"))
            if not math.isfinite(number) or abs(number) > 1_000_000:
                raise ConfigurationInvalid("A profile number exceeds supported limits.")


def _number(value, low, high):
    try:
        return math.isfinite(float(value)) and low <= float(value) <= high
    except (TypeError, ValueError, OverflowError):
        return False


def _one(value, low, high):
    return isinstance(value, list) and len(value) == 1 and _number(value[0], low, high)


def _printer(data):
    area = data.get("printable_area")
    if (data.get("printer_technology") != "FFF" or data.get("inherits") != PRUSA_PRESET
            or data.get("from") not in {"User", "user"} or not _one(data.get("nozzle_diameter"), 0.4, 0.4)
            or not _number(data.get("printable_height"), 1, 1500)
            or not isinstance(area, list) or not 3 <= len(area) <= 16):
        raise ConfigurationInvalid("Use a complete single-nozzle FFF printer preset based on the approved Prusa family.")
    try:
        points = [tuple(point.split("x")) for point in area]
        if len(set(points)) < 3 or any(len(point) != 2 or not all(_number(v, -1500, 1500) for v in point) for point in points):
            raise ValueError
        for axis in (0, 1):
            values = [float(point[axis]) for point in points]
            if not 1 <= max(values) - min(values) <= 1500:
                raise ValueError
    except ValueError:
        raise ConfigurationInvalid("The printer has an invalid printable area.") from None
    return {"nozzle_mm": float(data["nozzle_diameter"][0]), "height_mm": float(data["printable_height"]),
            "printable_area": area, "inherits": PRUSA_PRESET}


def inspect_profile(category, filename, raw):
    if category not in CATEGORIES or not isinstance(filename, str) or not re.fullmatch(PROFILE_NAME_PATTERN, filename):
        raise ConfigurationInvalid("Select a safe JSON filename and supported profile category.")
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= MAX_PROFILE_BYTES:
        raise ConfigurationInvalid("Profile JSON must be no larger than 256 KiB.")
    try:
        data = strict_json(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ConfigurationInvalid("Profile JSON must be valid UTF-8 with unique keys and finite numbers.") from None
    if not isinstance(data, dict) or set(data) - FIELDS[category] or any(value is None for value in data.values()):
        raise ConfigurationInvalid("The profile contains settings outside the supported allowlist.")
    if (data.get("type") != CATEGORIES[category] or not isinstance(data.get("name"), str)
            or not 1 <= len(data["name"]) <= 100 or not data["name"].strip()):
        raise ConfigurationInvalid("A complete preset of the selected category is required.")
    for key, value in data.items():
        _validate_field(key, value)
    # Notes are serialized into the engine settings. Keep multiline data out
    # of imported presets except for the exact reviewed note from legacy files.
    notes = data.get("printer_notes", "")
    if not isinstance(notes, str) or ("\n" in notes and digest(notes.encode()) != REVIEWED_PRINTER_NOTES):
        raise ConfigurationInvalid("Multiline printer notes are unsupported.")
    if category == "printers":
        metadata = _printer(data)
    else:
        printers = data.get("compatible_printers")
        if (data.get("inherits") not in (None, "") or data.get("from") != "system"
                or not isinstance(printers, list) or PRUSA_PRESET not in printers):
            raise ConfigurationInvalid("Use a standalone system-style preset compatible with the approved Prusa family.")
        metadata = {"compatible_printers": printers}
        if category == "filaments":
            types = data.get("filament_type")
            if (not isinstance(types, list) or len(types) != 1 or not re.fullmatch(MATERIAL_KEY_PATTERN, types[0])
                    or not _one(data.get("filament_diameter"), 1, 4) or not _one(data.get("filament_density"), 0.1, 10)):
                raise ConfigurationInvalid("Provide one material type, filament diameter and density.")
            metadata.update(material_id=types[0], diameter_mm=float(data["filament_diameter"][0]),
                            density=float(data["filament_density"][0]))
        else:
            if not _number(data.get("layer_height"), 0.05, 2):
                raise ConfigurationInvalid("Provide a supported process layer height.")
            metadata["layer_height_mm"] = float(data["layer_height"])
    return {"filename": filename, "category": category, "name": data["name"], "sha256": digest(raw),
            "size": len(raw), "metadata": metadata, "verification": "structural"}
