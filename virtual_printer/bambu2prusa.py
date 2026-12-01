"""Turn Bambu Studio's own H2D profiles (machine + process + filament) into a PrusaSlicer config.

Bambu Studio is a fork of PrusaSlicer, so the slicing core is the same family; this maps the
Bambu setting names onto their PrusaSlicer equivalents so the slice matches the H2D as closely
as we can get without the Bambu binary itself.
"""
from bbl_profiles import resolve

DEFAULT_MACHINE = "Bambu Lab H2D 0.4 nozzle"
DEFAULT_PROCESS = "0.20mm Standard @BBL H2D"
DEFAULT_FILAMENT = "Bambu PLA Silk @BBL H2D"


def first(v):
    if isinstance(v, list):
        return v[0]
    return v


def pct(v):
    v = str(first(v))
    return v if v.endswith("%") else v


def build(machine=DEFAULT_MACHINE, process=DEFAULT_PROCESS, filament=DEFAULT_FILAMENT,
          supports=None, overrides=None):
    m = resolve("machine", machine)
    p = resolve("process", process)
    f = resolve("filament", filament)
    nz = float(first(m["nozzle_diameter"]))
    area = m["printable_area"]
    xs = [float(a.split("x")[0]) for a in area]
    ys = [float(a.split("x")[1]) for a in area]
    support_on = int(first(p.get("enable_support", 0))) if supports is None else int(bool(supports))
    wg = first(p.get("wall_generator", "classic"))
    cfg = {
        # machine
        "bed_shape": ",".join(area),
        "max_print_height": first(m["printable_height"]),
        "nozzle_diameter": nz,
        "gcode_flavor": "marlin2",
        "use_relative_e_distances": 1,
        "retract_length": first(m.get("retraction_length", 0.8)),
        "retract_speed": first(m.get("retraction_speed", 30)),
        "machine_max_acceleration_x": first(m.get("machine_max_acceleration_x", 20000)),
        "machine_max_acceleration_y": first(m.get("machine_max_acceleration_y", 20000)),
        "machine_max_feedrate_x": first(m.get("machine_max_speed_x", 1000)),
        "machine_max_feedrate_y": first(m.get("machine_max_speed_y", 1000)),
        "start_gcode": "", "end_gcode": "", "layer_gcode": "G92 E0",
        # filament
        "filament_diameter": first(f.get("filament_diameter", 1.75)),
        "filament_density": first(f.get("filament_density", 1.24)),
        "filament_cost": first(f.get("filament_cost", 0)),
        "temperature": first(f.get("nozzle_temperature", 220)),
        "first_layer_temperature": first(f.get("nozzle_temperature_initial_layer", 220)),
        "bed_temperature": first(f.get("hot_plate_temp", 55)),
        "first_layer_bed_temperature": first(f.get("hot_plate_temp_initial_layer", f.get("hot_plate_temp", 55))),
        "extrusion_multiplier": first(f.get("filament_flow_ratio", 1.0)),
        "max_volumetric_speed": first(f.get("filament_max_volumetric_speed", 12)),
        # process
        "layer_height": first(p["layer_height"]),
        "first_layer_height": first(p["initial_layer_print_height"]),
        "perimeters": first(p["wall_loops"]),
        "top_solid_layers": first(p["top_shell_layers"]),
        "bottom_solid_layers": first(p["bottom_shell_layers"]),
        "top_solid_min_thickness": first(p.get("top_shell_thickness", 0)),
        "bottom_solid_min_thickness": first(p.get("bottom_shell_thickness", 0)),
        "fill_density": pct(p["sparse_infill_density"]),
        "fill_pattern": {"grid": "grid", "gyroid": "gyroid", "cubic": "cubic", "crosshatch": "grid",
                         "zig-zag": "rectilinear", "line": "line", "honeycomb": "honeycomb",
                         "adaptivecubic": "adaptivecubic", "lightning": "lightning",
                         "triangles": "triangles"}.get(first(p["sparse_infill_pattern"]), "grid"),
        "top_fill_pattern": "monotonic" if "monotonic" in str(first(p.get("top_surface_pattern", ""))) else "rectilinear",
        "bottom_fill_pattern": "monotonic",
        "perimeter_generator": "arachne" if wg == "arachne" else "classic",
        "thin_walls": int(first(p.get("detect_thin_wall", 0))),
        "extrusion_width": first(p["line_width"]),
        "external_perimeter_extrusion_width": first(p["outer_wall_line_width"]),
        "perimeter_extrusion_width": first(p["inner_wall_line_width"]),
        "infill_extrusion_width": first(p["sparse_infill_line_width"]),
        "solid_infill_extrusion_width": first(p.get("internal_solid_infill_line_width", p["line_width"])),
        "top_infill_extrusion_width": first(p["top_surface_line_width"]),
        "first_layer_extrusion_width": first(p["initial_layer_line_width"]),
        "infill_overlap": pct(p.get("infill_wall_overlap", "15%")),
        "bridge_flow_ratio": first(p.get("bridge_flow", 1)),
        "elefant_foot_compensation": first(p.get("elefant_foot_compensation", 0)),
        "xy_size_compensation": first(p.get("xy_contour_compensation", 0)),
        "seam_position": "aligned",
        "external_perimeter_speed": first(p["outer_wall_speed"]),
        "perimeter_speed": first(p["inner_wall_speed"]),
        "infill_speed": first(p["sparse_infill_speed"]),
        "solid_infill_speed": first(p.get("internal_solid_infill_speed", 250)),
        "top_solid_infill_speed": first(p.get("top_surface_speed", 200)),
        "bridge_speed": first(p.get("bridge_speed", 50)),
        "gap_fill_speed": first(p.get("gap_infill_speed", 250)),
        "first_layer_speed": first(p.get("initial_layer_speed", 50)),
        "travel_speed": first(p.get("travel_speed", 500)),
        "default_acceleration": first(p.get("default_acceleration", 8000)),
        "perimeter_acceleration": first(p.get("outer_wall_acceleration", 5000)),
        # supports (Bambu default is tree(auto) when turned on)
        "support_material": support_on,
        "support_material_auto": 1,
        "support_material_style": "organic" if "tree" in str(first(p.get("support_type", ""))) else "grid",
        "support_material_threshold": first(p.get("support_threshold_angle", 30)),
        "support_material_buildplate_only": int(first(p.get("support_on_build_plate_only", 0))),
        "support_material_contact_distance": first(p.get("support_top_z_distance", 0.2)),
        "support_material_xy_spacing": first(p.get("support_object_xy_distance", 0.35)),
        # keep the plate clean for analysis
        "skirts": 0, "brim_width": 0, "complete_objects": 0, "gcode_comments": 0,
        "gcode_label_objects": "disabled",
    }
    if overrides:
        cfg.update(overrides)
    return cfg, {"machine": machine, "process": process, "filament": filament}


def write_ini(cfg, path):
    with open(path, "w") as fh:
        for k, v in cfg.items():
            fh.write(f"{k} = {v}\n")
