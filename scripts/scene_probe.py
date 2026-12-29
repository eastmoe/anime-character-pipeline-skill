"""Inspect evaluated mesh slots and top-level material wiring without saving a blend."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import TypeAlias

import bpy

Json: TypeAlias = str | int | float | bool | None | list["Json"] | dict[str, "Json"]
Record: TypeAlias = dict[str, Json]


def surface_candidates(tree: bpy.types.ShaderNodeTree, engine: str) -> set[str]:
    """Keep upstream candidates, including all inputs of opaque group instances."""
    output: bpy.types.Node | None = tree.get_output_node(engine)
    if output is None:
        return set()
    seen: set[str] = set()
    stack: list[bpy.types.Node] = [output]
    while stack:
        node: bpy.types.Node = stack.pop()
        if node.name in seen:
            continue
        seen.add(node.name)
        for socket in node.inputs:
            if node == output and socket.identifier != "Surface":
                continue
            stack.extend(link.from_node for link in socket.links if link.is_valid and not link.is_muted)
    return seen


def source(socket: bpy.types.NodeSocket) -> Json:
    links: list[Json] = [
        [link.from_node.name, link.from_socket.identifier]
        for link in socket.links if link.is_valid and not link.is_muted
    ]
    if links:
        return links
    if socket.type in {"VALUE", "INT", "BOOLEAN"}:
        return socket.default_value
    if socket.type in {"RGBA", "VECTOR"}:
        return list(socket.default_value)
    return None


def details(node: bpy.types.Node) -> Record:
    if node.type == "TEX_IMAGE":
        image: bpy.types.Image | None = node.image
        return {
            "image": image.name_full if image else None,
            "packed_files": len(image.packed_files) if image else 0,
            "space": image.colorspace_settings.name if image else None,
            "alpha": image.alpha_mode if image else None,
            "extension": node.extension,
            "projection": node.projection,
            "vector_linked": node.inputs["Vector"].is_linked,
        }
    if node.type == "GROUP":
        return {"group": node.node_tree.name_full if node.node_tree else None}
    if node.type == "ATTRIBUTE":
        return {"attribute": node.attribute_name, "domain_source": node.attribute_type}
    if node.type == "VALUE":
        return {"value": node.outputs[0].default_value}
    if node.type in {"UVMAP", "NORMAL_MAP"}:
        return {"uv_map": node.uv_map}
    if node.type == "TEX_COORD":
        return {"object": node.object.name_full if node.object else None}
    if node.type == "MAPPING":
        return {"vector_type": node.vector_type}
    if node.type in {"MATH", "VECTOR_MATH"}:
        return {"operation": node.operation}
    return {}


def wiring(material: bpy.types.Material) -> Record:
    tree: bpy.types.ShaderNodeTree | None = material.node_tree
    if tree is None:
        return {"use_nodes": False}
    active: dict[str, set[str]] = {
        engine: surface_candidates(tree, engine) for engine in ("EEVEE", "CYCLES")
    }
    nodes: Record = {
        node.name: {
            "type": node.type, "label": node.label, "muted": node.mute,
            "surface_candidates": [engine for engine, names in active.items() if node.name in names],
            "inputs": {
                socket.identifier: source(socket) for socket in node.inputs
                if socket.is_linked or (socket.enabled and node.type in {"BSDF_PRINCIPLED", "GROUP", "MAP_RANGE", "MAPPING", "MATH", "VECTOR_MATH"})
            },
            **details(node),
        }
        for node in tree.nodes if node.type != "FRAME"
    }
    drivers: list[Json] = [
        {"path": curve.data_path, "expression": curve.driver.expression, "muted": curve.mute}
        for curve in tree.animation_data.drivers
    ] if tree.animation_data else []
    return {"use_nodes": True, "nodes": nodes, "drivers": drivers}


def water_range(attr: bpy.types.Attribute) -> Record:
    if attr.data_type != "FLOAT" or not len(attr.data):
        raise ValueError(f"Expected nonempty float attribute {attr.name}, got {attr.data_type}/{len(attr.data)}")
    values: list[float] = [item.value for item in attr.data]
    return {"domain": attr.domain, "min": min(values), "max": max(values)}


def mesh_record(obj: bpy.types.Object) -> Record:
    mesh: bpy.types.Mesh = obj.data
    faces: Counter[int] = Counter(face.material_index for face in mesh.polygons)
    triangles: Counter[int] = Counter(tri.material_index for tri in mesh.loop_triangles)
    names: list[str | None] = [slot.material.name_full if slot.material else None for slot in obj.material_slots]
    slots: list[Json] = [
        {"slot": i, "material": names[i] if i < len(names) else None,
         "faces": faces[i], "triangles": triangles[i]}
        for i in sorted(set(range(len(names))) | set(faces))
    ]
    return {
        "slots": slots, "hide_render": obj.hide_render,
        "uv": [{"name": layer.name, "active_render": layer.active_render} for layer in mesh.uv_layers],
        "custom_normals": mesh.has_custom_normals,
        "water": {
            attr.name: water_range(attr) for attr in mesh.attributes
            if attr.name in {"endfield_water_depth", "endfield_water_depth_measured"}
        },
    }


def inspect(names: list[str]) -> Record:
    layer: bpy.types.ViewLayer = bpy.context.view_layer
    graph: bpy.types.Depsgraph = bpy.context.evaluated_depsgraph_get()
    if names == ["--all-meshes"]:
        objects: list[bpy.types.Object] = [obj for obj in layer.objects if obj.type == "MESH"]
    else:
        objects = [layer.objects[name] for name in names]
    if not objects or len(set(objects)) != len(objects) or any(obj.type != "MESH" for obj in objects):
        raise ValueError(f"Expected distinct mesh objects in view layer {layer.name!r}, got {names!r}")
    evaluated: list[bpy.types.Object] = [obj.evaluated_get(graph) for obj in objects]
    materials: dict[str, bpy.types.Material] = {
        slot.material.name_full: slot.material for obj in evaluated
        for slot in obj.material_slots if slot.material
    }
    return {
        "blend": Path(bpy.data.filepath).name, "version": bpy.app.version_string,
        "view_layer": layer.name, "depsgraph": graph.mode, "frame": bpy.context.scene.frame_current,
        "scope": "Top-level Surface candidates only. Groups opaque. No instances, overrides or pixel test.",
        "objects": {obj.name_full: mesh_record(obj) for obj in evaluated},
        "materials": {name: wiring(material) for name, material in materials.items()},
    }


def main(args: list[str]) -> None:
    if not bpy.app.background or not bpy.data.filepath or len(args) < 2:
        raise ValueError("Run Blender in background on a saved blend with -- report.json MeshName [MeshName ...] or -- report.json --all-meshes")
    path: Path = Path(args[0]).resolve()
    if path.suffix.lower() != ".json" or not path.parent.is_dir() or path.exists():
        raise ValueError(f"Expected a new JSON file in an existing directory, got {path}")
    payload: str = json.dumps(inspect(args[1:]), ensure_ascii=False, indent=2, allow_nan=False)
    with path.open("x", encoding="utf-8") as output:
        output.write(payload + "\n")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
