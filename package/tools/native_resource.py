"""Build extra teammate HUD controls and paired first-person arms from the player's own App 550 resources."""
from pathlib import Path
import re
import struct
import tempfile
import zlib

VOTE = "resource/ui/hud/votehud.res"
ITEMPICKUP = "resource/ui/hud/itempickup.res"
CARD = "resource/ui/hud/teammatepanel.res"
INCAP = "resource/ui/hud/teammatepanel_incap.res"
HITMARKER_MARKERS = (
    ("hit", 17041),
    ("hit_head", 17042),
    ("kill", 17043),
    ("headshot", 17044),
)
ACTORS = ("gambler", "producer", "coach", "mechanic", "namvet", "teenangst", "biker", "manager")
ITEMS = ("pipe_bomb", "molotov", "vomitjar", "first_aid_kit", "defibrillator",
         "upgradepack_incendiary", "upgradepack_explosive", "pain_pills", "adrenaline")

# Each L4D1 arm model is paired with its corresponding L4D2 character (strict skeleton subset -> superset primary).
ARM_PAIRS = (
    ("bill", "gambler_new", "bill"),
    ("producer_new", "zoey", "zoey"),
    ("francis", "coach_new", "francis"),
    ("louis", "mechanic_new", "louis"),
)
ARM_VMTS = (
    ("bill", "models/survivors/namvet/bill_color", False),
    ("zoey", "models/survivors/teenangst/zoey_color", False),
    ("francis", "models/survivors/biker/francis_color", False),
    ("louis", "models/survivors/manager/louis_color", False),
    ("gambler_new", "models/survivors/gambler/gambler_body", True),
    ("producer_new", "models/survivors/producer/producer_body", True),
    ("coach_new", "models/survivors/coach/coach_body", True),
    ("mechanic_new", "models/survivors/mechanic/mechanic_body_color", True),
)


class GameResources:
    def __init__(self, game):
        import vpk
        self.archives = []
        for mount in ("update", "left4dead2_dlc3", "left4dead2_dlc2", "left4dead2_dlc1", "left4dead2"):
            path = game.parent / mount / "pak01_dir.vpk"
            if path.is_file():
                self.archives.append(vpk.open(str(path), path_enc="latin1"))
        if not self.archives:
            raise FileNotFoundError("未在游戏目录中找到官方 pak01_dir.vpk 资源包，请先在 Steam 验证《求生之路 2》游戏文件完整性。")

    def read(self, name):
        for archive in self.archives:
            if name in archive:
                with archive[name] as member:
                    return member.read()
        raise FileNotFoundError(name)


def fields(data, name):
    # These resource blocks contain flat, quoted KeyValues pairs.
    text = re.sub(r"//[^\r\n]*", "", data.decode("latin1"))
    block = re.search(r'"' + re.escape(name) + r'"\s*\{([^{}]*)\}', text, re.I)
    if not block:
        raise ValueError(f"Missing game resource block: {name}")
    return dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', block[1]))


def cropped_icon(game, spec):
    """Copy aligned BC3 blocks out of the game's small HUD icon atlas; keep its alpha."""
    material = spec["file"].lower().replace("\\", "/")
    vmt = game.read("materials/" + material + ".vmt")
    base = re.search(rb'"?\$basetexture"?\s+"([^"]+)"', vmt, re.I)
    if not base:
        raise ValueError("Missing HUD texture: " + material)
    name = base[1].decode("ascii").lower().replace("\\", "/")
    data = game.read("materials/" + name + ".vtf")
    major, minor, header_size, width, height, flags, frames = struct.unpack_from("<IIIHHIH", data, 4)
    fmt = struct.unpack_from("<I", data, 52)[0]
    if data[:4] != b"VTF\0" or major != 7 or frames != 1 or fmt != 15:
        raise ValueError("Unsupported HUD image: " + name)
    x, y = int(spec.get("x", 0)), int(spec.get("y", 0))
    w, h = int(spec["width"]), int(spec["height"])
    if min(x, y) < 0 or min(w, h) <= 0 or x + w > width or y + h > height or any(v % 4 for v in (x, y, w, h)):
        raise ValueError("Unexpected HUD icon bounds: " + name)
    top = len(data) - ((width + 3) // 4) * ((height + 3) // 4) * 16
    if minor >= 3:
        count = struct.unpack_from("<I", data, 68)[0]
        entry = next((80 + 8 * i for i in range(count) if data[80 + 8 * i:83 + 8 * i] == b"\x30\0\0"), None)
        if entry is None:
            raise ValueError("Missing VTF image data: " + name)
        top = struct.unpack_from("<I", data, entry + 4)[0]
        for mip in range(1, data[56]):
            top += ((max(1, width >> mip) + 3) // 4) * ((max(1, height >> mip) + 3) // 4) * 16
    row_stride = ((width + 3) // 4) * 16
    start = top + (y // 4) * row_stride + (x // 4) * 16
    rows = [data[start + i * row_stride:start + i * row_stride + (w // 4) * 16] for i in range(h // 4)]
    if top < header_size or any(len(row) != w // 4 * 16 for row in rows):
        raise ValueError("Truncated HUD texture: " + name)
    header = bytearray(80)
    header[:4] = b"VTF\0"
    struct.pack_into("<IIIHHIH", header, 4, 7, 2, 80, w, h, flags | 0x100 | 0x200, 1)
    header[32:52] = data[32:52]
    struct.pack_into("<IBI", header, 52, fmt, 1, 0xffffffff)
    struct.pack_into("<H", header, 63, 1)
    return bytes(header) + b"".join(rows)


def control(tag, values, z):
    attrs = {**values, "fieldName": tag, "zpos": str(z), "visible": "0", "enabled": "1",
             "mouseinputenabled": "0", "keyboardinputenabled": "0"}
    def quote(s):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f'{quote(tag)} {{ ' + " ".join(quote(k) + " " + quote(v) for k, v in attrs.items()) + " }"


def native_controls(resources):
    normal, incap = resources.read(CARD), resources.read(INCAP)
    health = fields(normal, "Health")
    head = fields(normal, "Head")
    def image(src, material):
        return {**src, "ControlName": "ImagePanel", "image": material.removeprefix("vgui/"), "scaleImage": "1"}
    bar = {key: health[key] for key in ("xpos", "ypos", "wide", "tall")}
    parts = [fields(normal, "BackgroundImage")]
    parts += [image(head, "s_panel_" + actor) for actor in ACTORS]
    parts += [fields(normal, "Name"), image(bar, "hud/s_healthbar_outline")]
    parts += [image(bar, health["healthbar_image_" + color]) for color in ("high", "medium", "low")]
    parts += [image(bar, health["healthbar_image_" + color + "_ticks"]) for color in ("high", "medium", "low")]
    parts += [fields(normal, "Dead")]
    parts += [image(fields(incap, "BackgroundImage"), "s_panel_" + actor + "_incap") for actor in ACTORS]
    for index, item in enumerate(ITEMS):
        slot = "Grenade" if index < 3 else "First_Aid" if index < 7 else "Pills"
        parts.append(image(fields(normal, "IconForSlot_" + slot), "coop_eight/items/" + item))
    parts.append(image(fields(incap, "Health"), health["healthbar_image_grey"]))
    assert len(parts) == 36
    blocks = [control(f"CoopNative{card}Part{n}", spec, 21000 + 42 * card + n)
              for card in range(7) for n, spec in enumerate(parts)]
    blocks += [control(f"CoopOwnFace{i}", image(head, "s_panel_" + actor), 20500 + i) for i, actor in enumerate(ACTORS)]
    return ("\n" + "\n".join(blocks) + "\n").encode("ascii")


def _i32(data, off):
    return struct.unpack_from("<i", data, off)[0]


def _u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def _put_i32(data, off, value):
    struct.pack_into("<i", data, off, value)


def _put_u32(data, off, value):
    struct.pack_into("<I", data, off, value)


def _child(data, offset, field):
    return offset + _i32(data, offset + field)


def _zstr(data, offset):
    return data[offset:data.index(0, offset)].decode("ascii")


def _bone_table(mdl):
    result = {}
    numbones, boneidx = _i32(mdl, 156), _i32(mdl, 160)
    for k in range(numbones):
        bo = boneidx + 216 * k
        name = _zstr(mdl, _child(mdl, bo, 0))
        parent = _i32(mdl, bo + 4)
        flags = _u32(mdl, bo + 160)
        result[name] = (k, parent, flags)
    return result


def _model_and_mesh(mdl):
    body = _i32(mdl, 236)
    model = _child(mdl, body, 12)
    if not (_i32(mdl, 232) == _i32(mdl, body + 4) == _i32(mdl, model + 72) == 1):
        raise ValueError("Unexpected arm MDL layout")
    return model, _child(mdl, model, 76)


def _lod_and_mesh(vtx):
    b = _i32(vtx, 32)
    model = _child(vtx, b, 4)
    lod = _child(vtx, model, 4)
    mesh = _child(vtx, lod, 4)
    if not (_i32(vtx, 28) == _i32(vtx, b) == _i32(vtx, model) == _i32(vtx, lod) == _i32(vtx, mesh) == 1):
        raise ValueError("Unexpected arm VTX layout")
    return lod, mesh


def paired_arm_files(resources, primary, other, target_name):
    """Combine two official first-person arm meshes into one two-material model with unioned bone flags."""
    def load(short):
        return tuple(bytearray(resources.read(f"models/weapons/arms/v_arms_{short}{ext}"))
                     for ext in (".mdl", ".vvd", ".dx90.vtx"))

    m, v, x = load(primary)
    m2, v2, x2 = load(other)
    n1, n2 = _i32(v, 16), _i32(v2, 16)
    if not (_i32(v, 12) == _i32(v2, 12) == 1 and _i32(v, 48) == _i32(v2, 48) == 0):
        raise ValueError(f"Unexpected arm VVD header: {primary}/{other}")

    b1 = _bone_table(m)
    b2 = _bone_table(m2)
    mapped = {}
    merged_flags = {k: fl for (_, (k, _, fl)) in b1.items()}
    parent_by_idx = {k: par for (_, (k, par, _)) in b1.items()}
    for name, (k2, _, f2) in b2.items():
        if name not in b1:
            raise ValueError(f"Unmapped arm bone {name} ({other} -> {primary})")
        k1, _, f1 = b1[name]
        mapped[k2] = k1
        combined = f1 | f2
        merged_flags[k1] = combined
        # Ensure vertex-used flags (BONE_USED_BY_VERTEX_LOD0..7 = 0xFF000? LOD0=0x400) propagate up parent chain.
        used_bits = combined & 0x0003FC00
        cur = parent_by_idx[k1]
        while cur >= 0 and used_bits:
            merged_flags[cur] |= used_bits
            cur = parent_by_idx[cur]

    # Write merged bone flags back to both mstudiobone_t.flags (offset 160) and mstudiolinearbone_t.flags.
    boneidx = _i32(m, 160)
    hdr2 = _i32(m, 400)
    lb_rel = _i32(m, hdr2 + 16) if hdr2 else 0
    lb_flags_abs = (hdr2 + lb_rel + _i32(m, hdr2 + lb_rel + 4)) if (hdr2 and lb_rel) else 0
    for k, fl in merged_flags.items():
        _put_u32(m, boneidx + 216 * k + 160, fl)
        if lb_flags_abs:
            _put_u32(m, lb_flags_abs + 4 * k, fl)

    mdl, mesh = _model_and_mesh(m)
    mdl2, mesh2 = _model_and_mesh(m2)
    if _i32(m, mesh + 8) != n1 or _i32(m2, mesh2 + 8) != n2 or _i32(m, mesh + 16) or _i32(m2, mesh2 + 16):
        raise ValueError(f"Unexpected arm mesh vertex counts: {primary}/{other}")

    newmesh = len(m)
    m.extend(m[mesh:mesh + 116])
    m.extend(m2[mesh2:mesh2 + 116])
    _put_i32(m, mdl + 72, 2)
    _put_i32(m, mdl + 76, newmesh - mdl)
    _put_i32(m, mdl + 80, n1 + n2)
    for idx in range(2):
        cur = newmesh + 116 * idx
        _put_i32(m, cur, idx)
        _put_i32(m, cur + 4, mdl - cur)
        _put_i32(m, cur + 12, n1 * idx)
        _put_i32(m, cur + 32, idx)

    textures = len(m)
    m.extend(bytes(128))
    for idx, actor in enumerate((primary, other)):
        cur = textures + 64 * idx
        _put_i32(m, cur, len(m) - cur)
        m.extend(actor.encode("ascii") + b"\0")
    while len(m) % 4:
        m.append(0)
    _put_i32(m, 204, 2)
    _put_i32(m, 208, textures)
    _put_i32(m, 212, 1)
    _put_i32(m, 216, len(m))
    m.extend(struct.pack("<i", len(m) + 4))
    m.extend(b"models/coop_eight/arms/\0")
    while len(m) % 4:
        m.append(0)
    _put_i32(m, 220, 2)
    _put_i32(m, 224, 1)
    _put_i32(m, 228, len(m))
    m.extend(struct.pack("<hh", 0, 1))
    right = f"weapons/arms/v_arms_{target_name}.mdl".encode("ascii")
    m[12:76] = right.ljust(64, b"\0")
    _put_i32(m, 76, len(m))

    nv = bytearray(v[:64])
    for i in range(8):
        _put_i32(nv, 16 + 4 * i, n1 + n2)
    _put_i32(nv, 56, 64)
    _put_i32(nv, 60, 64 + 48 * (n1 + n2))
    nv.extend(v[_i32(v, 56):_i32(v, 60)])
    donated = bytearray(v2[_i32(v2, 56):_i32(v2, 60)])
    for i in range(n2):
        base = i * 48
        for j in range(donated[base + 15]):
            donated[base + 12 + j] = mapped[donated[base + 12 + j]]
    nv.extend(donated)
    nv.extend(v[_i32(v, 60):])
    nv.extend(v2[_i32(v2, 60):])
    if len(nv) != 64 + 64 * (n1 + n2):
        raise ValueError(f"Unexpected paired VVD size: {target_name}")

    lod, ma = _lod_and_mesh(x)
    _, mb = _lod_and_mesh(x2)
    gb = _child(x2, mb, 4)
    if _i32(x2, gb + 16) != 1 or x2[gb + 24] != 2:
        raise ValueError(f"Unexpected arm strip group: {other}")
    strip = _child(x2, gb, 20)
    changes = _child(x2, strip, 23)
    for i in range(_i32(x2, strip + 19)):
        f = changes + i * 8 + 4
        _put_i32(x2, f, mapped[_i32(x2, f)])
    ga = _child(x, ma, 4)
    start = len(x)
    x.extend(x2)
    meshes = len(x)
    x.extend(bytes(18))
    _put_i32(x, lod, 2)
    _put_i32(x, lod + 4, meshes - lod)
    for j, group in enumerate((ga, start + gb)):
        cur = meshes + 9 * j
        _put_i32(x, cur, 1)
        _put_i32(x, cur + 4, group - cur)

    checksum = zlib.crc32(m) & 0x7fffffff
    for data, field in ((m, 8), (nv, 8), (x, 16)):
        _put_i32(data, field, checksum)
    return {
        f"models/weapons/arms/v_arms_{target_name}.mdl": bytes(m),
        f"models/weapons/arms/v_arms_{target_name}.vvd": bytes(nv),
        f"models/weapons/arms/v_arms_{target_name}.dx90.vtx": bytes(x),
    }


def arm_fallback_resources_for(game):
    res = GameResources(Path(game))
    result = {}
    for primary, other, target_name in ARM_PAIRS:
        result.update(paired_arm_files(res, primary, other, target_name))
    for mat_name, orig, hidden in ARM_VMTS:
        if hidden:
            vmt = f'"Patch"\n{{\n\t"include" "materials/{orig}.vmt"\n\t"insert"\n\t{{\n\t\t"$no_draw" "1"\n\t}}\n}}\n'
        else:
            vmt = f'"Patch"\n{{\n\t"include" "materials/{orig}.vmt"\n}}\n'
        result[f"materials/models/coop_eight/arms/{mat_name}.vmt"] = vmt.encode("ascii")
    return result


def resources_for(game):
    res = GameResources(Path(game))
    original = res.read(VOTE)
    at = original.index(b"{") + 1
    from skill_notice import skill_notice_controls
    result = {VOTE: original[:at] + native_controls(res) + skill_notice_controls(control) + original[at:]}
    for item in ITEMS:
        spec = fields(res.read("scripts/weapon_" + item + ".txt"), "weapon_small")
        tex = "vgui/coop_eight/items/" + item
        base = "materials/" + tex
        result[base + ".vtf"] = cropped_icon(res, spec)
        result[base + ".vmt"] = (f'"UnlitGeneric" {{ "$basetexture" "{tex}" "$translucent" "1" '
                                 '"$vertexalpha" "1" "$vertexcolor" "1" "$ignorez" "1" }\n').encode("ascii")
    return result


def hitmarker_resources_for(game):
    res = GameResources(Path(game))
    original = res.read(ITEMPICKUP)
    at = original.index(b"{") + 1
    lines = [
        f'"CoopMarker{name}" {{ "ControlName" "ImagePanel" "fieldName" "CoopMarker{name}" '
        f'"xpos" "c-20" "ypos" "c-20" "wide" "40" "tall" "40" "zpos" "{zpos}" "visible" "0" '
        f'"enabled" "1" "scaleImage" "1" "image" "coop_marker/{name}" "drawcolor" "255 255 255 255" }}'
        for name, zpos in HITMARKER_MARKERS
    ]
    injected = ("\n" + "\n".join(lines) + "\n").encode("ascii")
    return {ITEMPICKUP: original[:at] + injected + original[at:]}


def build_arm_fallback(destination, game):
    import vpk
    generated = arm_fallback_resources_for(game)
    dest_path = Path(destination)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest_path.parent) as tmp:
        root = Path(tmp).resolve() / "files"
        for name in sorted(generated):
            path = root / name
            if not path.resolve().is_relative_to(root):
                raise ValueError("Unexpected generated VPK member path")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(generated[name])
        pack = vpk.new(str(root), path_enc="latin1")
        pack.tree = {
            ext: {rel: sorted(files) for rel, files in sorted(rels.items())}
            for ext, rels in sorted(pack.tree.items())
        }
        pack.tree_length = pack.calculate_tree_length()
        pack.version = 1
        out = Path(tmp) / "arms_fallback.vpk"
        pack.save(str(out))
        from steam_paths import replace_ready
        replace_ready(out, dest_path)


def build(source, destination, game, *, b4b=False, hitmarker=False, frenzy=False):
    import vpk
    archive = vpk.open(str(source), path_enc="latin1")
    overrides = set()
    if b4b:
        import b4b_resource
        generated = b4b_resource.resources_for(archive, GameResources(Path(game)))
        overrides = b4b_resource.OVERRIDES
    elif hitmarker:
        generated = hitmarker_resources_for(game)
    elif frenzy:
        with archive["addoninfo.txt"] as member:
            info = member.read()
        old_cd = "独立冷却 45 秒".encode("utf-8")
        new_cd = "独立冷却 30 秒".encode("utf-8")
        if old_cd not in info:
            raise ValueError("Unexpected frenzy addoninfo.txt content")
        generated = {"addoninfo.txt": info.replace(old_cd, new_cd)}
        overrides = {"addoninfo.txt"}
    else:
        generated = resources_for(game)
    dest_path = Path(destination)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest_path.parent) as tmp:
        root = Path(tmp).resolve() / "files"
        for name in sorted(archive):
            if name in overrides:
                continue
            if name in generated:
                raise ValueError("Unexpected collision with base add-on: " + name)
            path = root / name
            if not path.resolve().is_relative_to(root):
                raise ValueError("Unexpected VPK member path")
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive[name] as member:
                path.write_bytes(member.read())
        for name in sorted(generated):
            path = root / name
            if not path.resolve().is_relative_to(root):
                raise ValueError("Unexpected generated VPK member path")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(generated[name])
        pack = vpk.new(str(root), path_enc="latin1")
        pack.tree = {
            ext: {rel: sorted(files) for rel, files in sorted(rels.items())}
            for ext, rels in sorted(pack.tree.items())
        }
        pack.tree_length = pack.calculate_tree_length()
        pack.version = 1
        out = Path(tmp) / "result.vpk"
        pack.save(str(out))
        from steam_paths import replace_ready
        replace_ready(out, dest_path)
