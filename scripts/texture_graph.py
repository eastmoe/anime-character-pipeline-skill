"""Blender Surface traversal, preserving the socket and instance path of nested groups."""
from __future__ import annotations


def upstream(socket, parents):
    for link in socket.links:
        if not link.is_valid or link.is_muted:
            continue
        src = link.from_socket
        node = src.node
        if node.mute:
            # Muted nodes are not evidence. Follow only Blender's bypass.
            for bypass in node.internal_links:
                if bypass.to_socket == src:
                    yield from upstream(bypass.from_socket, parents)
        elif node.type == "GROUP" and node.node_tree:
            for output in node.node_tree.nodes:
                if output.type == "GROUP_OUTPUT" and output.is_active_output:
                    for port in output.inputs:
                        if port.identifier == src.identifier:
                            yield from upstream(port, parents + (node,))
        elif node.type == "GROUP_INPUT" and parents:
            for port in parents[-1].inputs:
                if port.identifier == src.identifier:
                    yield from upstream(port, parents[:-1])
        else:
            yield src, parents


def surface(tree, scene):
    engine = "CYCLES" if scene.render.engine == "CYCLES" else "EEVEE"
    output = tree.get_output_node(engine)
    if not output or output.mute:
        return
    stack = list(upstream(output.inputs["Surface"], ()))
    seen = set()
    while stack:
        src, parents = stack.pop()
        key = (src, parents)
        if key in seen:
            continue
        seen.add(key)
        yield src, parents
        node = src.node
        skip = set()
        if node.type in {"MIX_RGB", "MIX_SHADER", "MIX"}:
            factor = node.inputs[0]
            # Only prune a known fixed, unanimated factor. Linked stage controls stay live.
            if (not factor.is_linked and factor.enabled and not node.id_data.animation_data
                    and factor.default_value in (0, 1)):
                choices = [p for p in node.inputs[1:] if p.enabled and not p.is_unavailable]
                if len(choices) == 2 and (node.type == "MIX_SHADER" or
                                          getattr(node, "blend_type", "MIX") == "MIX"):
                    skip.add(choices[1 - int(factor.default_value)])
        for port in node.inputs:
            if port not in skip and port.enabled and not port.is_unavailable:
                stack.extend(upstream(port, parents))


def surface_digest(tree, scene):
    """Fingerprint active links, constants and ramp stops across nested instances."""
    import hashlib
    import json

    def value(socket):
        data = getattr(socket, "default_value", None)
        if data is None or isinstance(data, (float, int, str, bool)):
            return data
        return data.name if hasattr(data, "name") else list(data)

    nodes = {}
    for sock, parents in surface(tree, scene):
        for i, node in enumerate((*parents, sock.node)):
            path = tuple(group.name for group in parents[:i]) + (node.name,)
            if path in nodes:
                continue
            settings = {k: getattr(node, k) for k in ("operation", "blend_type", "interpolation",
                        "extension", "space", "uv_map", "mode") if hasattr(node, k)}
            if node.type == "VALTORGB":
                ramp = node.color_ramp
                settings["ramp"] = [ramp.interpolation, [(e.position, list(e.color)) for e in ramp.elements]]
            if node.type in ("VALUE", "RGB"):
                settings["value"] = value(node.outputs[0])
            inputs = [(s.identifier, [(l.from_node.name, l.from_socket.identifier) for l in s.links]
                       if s.is_linked else value(s)) for s in node.inputs if s.enabled]
            nodes[path] = (node.bl_idname, settings, inputs)
    serial = json.dumps(sorted(nodes.items()), ensure_ascii=False, sort_keys=True, allow_nan=False)
    return hashlib.sha256(serial.encode()).hexdigest()


def source(node, parents):
    """Return the actual image and raw component at an annotated data boundary."""
    port, = node.inputs

    def single(port, path):
        inputs = list(upstream(port, path))
        if len(inputs) != 1:
            raise ValueError(f"{node.label}: missing or muted image link")
        return inputs[0]

    sock, path = single(port, parents)
    component = None
    if sock.node.type in {"SEPARATE_COLOR", "SEPRGB", "SEPXYZ"}:
        split = sock.node
        if getattr(split, "mode", "RGB") != "RGB":
            raise ValueError("Expected RGB separation")
        component = "RGB"[list(split.outputs).index(sock)]
        sock, path = single(split.inputs[0], path)
    if sock.node.type != "TEX_IMAGE" or not sock.node.image:
        raise ValueError("Expected image, Alpha or Separate Color")
    if sock.name == "Alpha":
        if component:
            raise ValueError("Cannot split Alpha as RGB")
        component = "A"
    return sock.node, component or "RGB"


def data_image(node):
    return (node.type == "TEX_IMAGE" and node.image is not None
            and node.image.colorspace_settings.is_data)


def render_meshes(scene):
    """Include viewport-hidden objects. A collection can occur in several render paths."""
    visible = set()

    def walk(layer):
        if layer.exclude or layer.collection.hide_render:
            return
        for obj in layer.collection.objects:
            if obj.type == "MESH" and not obj.hide_render:
                visible.add(obj)
        for child in layer.children:
            walk(child)

    for view in scene.view_layers:
        if view.use:
            walk(view.layer_collection)
    return sorted(visible, key=lambda obj: obj.name)


def used_materials(scene):
    found = {}
    for obj in render_meshes(scene):
        for index in {p.material_index for p in obj.data.polygons}:
            mat = obj.material_slots[index].material if index < len(obj.material_slots) else None
            if mat:
                found[mat.name] = mat
            else:
                found[f"<no material>/{obj.name}/{index}"] = None
    return found
