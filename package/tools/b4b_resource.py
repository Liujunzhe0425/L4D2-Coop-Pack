"""Rebuild the local B4B HUD from the pinned author's VPK and the player's retail resources."""
import json
from pathlib import Path
import re
import struct

from native_resource import ACTORS, ITEMS, CARD, INCAP, VOTE, control, cropped_icon, fields
from skill_notice import skill_notice_controls

READOUT = "materials/vgui/hud/b4b_local_readouts/"
B4B_MARKER = "CoopB4BStyle"
ANIMATED_MATERIALS = ("materials/vgui/active.vmt", "materials/vgui/hud/scalablepanel_bgblack_outlinegrey.vmt")
OVERRIDES = {INCAP, "scripts/hudlayout.res", "resource/ui/hud/itempickup.res",
             "resource/ui/hud/localplayerpanel_incap.res", *ANIMATED_MATERIALS}


class WorkshopResources:
    def __init__(self, source):
        self.source = source

    def read(self, name):
        with self.source[name] as member:
            return member.read()


def slide_charge_controls(pickup):
    at = pickup.rfind(b"}")
    if at < 0:
        raise ValueError("B4B speed readout has no resource root")
    charge_controls = []
    for i, x in enumerate((72, 63, 54)):
        for field, dx, y, size, color in (
            ("Outer", 0, 129, 7, "190 205 220 225"),
            ("Inner", -1, 130, 5, "55 165 255 255"),
        ):
            name = f"CoopSlide{field}{i}"
            layer = 17045 if field == "Outer" else 17047
            charge_controls.append(f'"{name}" {{ "ControlName" "Panel" "fieldName" "{name}" '
                                   f'"xpos" "r{x + dx}" "ypos" "{y}" "wide" "{size}" "tall" "{size}" '
                                   f'"visible" "0" "enabled" "0" "zpos" "{layer}" '
                                   f'"bgcolor_override" "{color}" "paintbackground" "1" }}\n')
        name = f"CoopSlideHollow{i}"
        charge_controls.append(f'"{name}" {{ "ControlName" "Panel" "fieldName" "{name}" '
                               f'"xpos" "r{x - 1}" "ypos" "130" "wide" "5" "tall" "5" '
                               f'"visible" "0" "enabled" "0" "zpos" "17046" '
                               f'"bgcolor_override" "22 31 43 235" "paintbackground" "1" }}\n')
    return pickup[:at] + ("\n" + "".join(charge_controls)).encode("ascii") + pickup[at:]

def compatibility(source):
    patches = json.loads(Path(__file__).with_name("b4b_compat.json").read_text("utf8"))
    result = {}
    for name, hunks in patches.items():
        lines = source.read(name).splitlines(keepends=True)
        for start, end, insert in reversed(hunks):
            lines[start:end] = [line.encode("ascii") + b"\r\n" for line in insert]
        result[name] = b"".join(lines)

    result["resource/ui/hud/itempickup.res"] = slide_charge_controls(result["resource/ui/hud/itempickup.res"])

    for name in ("digits_1", "time_colon", "time_number"):
        result[READOUT + name + ".vtf"] = source.read("materials/vgui/" + name + ".vtf")
    materials = ("digits_5", "digits_6", "digits_7", "time_colon", "time_hour1", "time_hour2",
                 "time_min1", "time_min2", "time_sec1", "time_sec2")
    for name in materials:
        data = source.read("materials/vgui/" + name + ".vmt")
        result[READOUT + name + ".vmt"], count = re.subn(
            rb'("\$baseTexture"\s+"vgui)[/\\]', rb'\g<1>/hud/b4b_local_readouts/', data, flags=re.I)
        if count != 1:
            raise ValueError(f"Unexpected HUD readout material: {name}")
    # The upstream 1020-wide BC1 readout fails to render in some clients.
    # Add exactly one transparent 4px block to each row, preserving every source block.
    arc = source.read("materials/vgui/arcgpt.vtf")
    if len(arc) != 64 + 2040 * 256 or struct.unpack_from("<HH", arc, 16) != (1020, 1024):
        raise ValueError("Unexpected B4B readout atlas dimensions")
    header = bytearray(arc[:64])
    struct.pack_into("<H", header, 16, 1024)
    result[READOUT + "arcgpt.vtf"] = bytes(header) + b"".join(
        arc[i:i + 2040] + bytes.fromhex("00000000ffffffff") for i in range(64, len(arc), 2040))
    result[READOUT + "arcgpt.vmt"] = (
        'UnlitGeneric\n{\n    "$basetexture" "vgui/hud/b4b_local_readouts/arcgpt"\n'
        '    "$translucent" "1"\n    "$vertexcolor" "1"\n    "$vertexalpha" "1"\n'
        '    "$ignorez" "1"\n    "$nolod" "1"\n}\n').encode("ascii")
    return result


def clipped_background(source, name):
    # Native teammate panels clip a 251x108 backdrop to a 145-unit card. Keep
    # the original pixel scale and one row's artwork without drawing over its neighbours.
    cropped = cropped_icon(source, {"file": "vgui/hud/" + name, "x": 0, "y": 56, "width": 296, "height": 88})
    header = bytearray(cropped[:80])
    struct.pack_into("<HH", header, 16, 512, 128)
    stride = (296 // 4) * 16
    padded = bytearray(512 * 128)
    for row in range(88 // 4):
        padded[row * 2048:row * 2048 + stride] = cropped[80 + row * stride:80 + (row + 1) * stride]
    return bytes(header) + padded


def b4b_controls(source, multi=False):
    normal, incap = source.read(CARD), source.read(INCAP)
    def n(tag):
        return fields(normal, tag)
    def image(material):
        return {"ControlName": "ImagePanel", "image": material, "scaleImage": "1",
                "xpos": "0", "ypos": "0", "wide": "1", "tall": "1"}
    def bg(name):
        return image("coop_eight/b4b/" + name)
    parts = [bg("healthbar_bg_1")] + [image("s_panel_" + actor) for actor in ACTORS]
    parts += [n("Name"), n("HealthBG")]
    bar = "hud/avhud2/avhud2_health_"
    parts += [image(bar + color + suffix) for suffix in ("", "_temp") for color in ("green", "yellow", "red")]
    parts += [n("Dead"), bg("healthbar_incap_bg"), fields(incap, "DownSign"),
              {**n("HealthNumber"), "labelText": ""}, n("HTNbg"), n("HealthBorder"), fields(incap, "HealthBorder"),
              fields(incap, "IncapLabel"), fields(incap, "HealthBG")]
    parts += [image("coop_eight/items/" + item) for item in (MULTI_ITEMS if multi else ITEMS)]
    parts += [image("hud/avhud2/avhud2_incap")]
    assert len(parts) == 36
    blocks = [control(B4B_MARKER, {"ControlName": "Panel", "wide": "0", "tall": "0"}, 0)]
    for card in range(7):
        blocks += [control(f"CoopB4BCard{card}Part{i}", part, 21000 + 42 * card + i) for i, part in enumerate(parts)]
    blocks += [control(f"CoopOwnFace{i}", image("s_panel_" + actor), 20500 + i) for i, actor in enumerate(ACTORS)]
    local_incap = source.read("resource/ui/hud/localplayerpanel_incap.res")
    blocks.append(control("CoopOwnDownSign", fields(local_incap, "DownSign"), 20501))
    return ("\n" + "\n".join(blocks) + "\n").encode("ascii")


def resources_for(archive, official):
    source = WorkshopResources(archive)
    result = compatibility(source)
    # Fix the pinned author's mismatched KeyValues braces before Source parses
    # these assets. Preserve all image, proxy, timing and panel definitions.
    incap = source.read(INCAP).rstrip()
    if not incap.endswith(b"}") or incap.count(b"}") != incap.count(b"{") + 1:
        raise ValueError("Unexpected B4B incapacitated card structure")
    result[INCAP] = incap[:-1].rstrip() + b"\r\n"
    for material in ANIMATED_MATERIALS:
        data = source.read(material).rstrip()
        if data.count(b"{") != data.count(b"}") + 2:
            raise ValueError("Unexpected animated B4B material: " + material)
        result[material] = data + b"\r\n}\r\n}\r\n"
    vote = official.read(VOTE)
    at = vote.index(b"{") + 1
    result[VOTE] = vote[:at] + b4b_controls(source) + skill_notice_controls(control) + vote[at:]
    for name in ("healthbar_bg_1", "healthbar_incap_bg"):
        material = "vgui/coop_eight/b4b/" + name
        original = source.read("materials/vgui/hud/" + name + ".vmt")
        result["materials/" + material + ".vmt"], count = re.subn(
            rb'("?\$basetexture"?\s+")[^"]+', lambda match: match[1] + material.encode("ascii"), original, flags=re.I)
        if count != 1:
            raise ValueError("Unexpected B4B card material: " + name)
        result["materials/" + material + ".vtf"] = clipped_background(source, name)
    return result



# The stock three-slot message uses its original numeric IDs. Only nine-bit
# rosters use this order, both for the right grid and for compact item rows.
MULTI_ITEMS = (*ITEMS[:5], ITEMS[6], ITEMS[5], ITEMS[8], ITEMS[7])


def multi_controls():
    panel = {"ControlName": "Panel", "paintbackground": "1", "wide": "1", "tall": "1"}
    icon = {"ControlName": "ImagePanel", "scaleImage": "1", "wide": "1", "tall": "1"}
    blocks = []
    for i, item in enumerate(MULTI_ITEMS):
        for prefix, color in (("Bg", "10 10 10 115"), ("SelBg", "18 95 175 85")):
            blocks.append(control(f"CoopMultiRight{prefix}{i}", {**panel, "bgcolor_override": color}, 24000))
        for prefix, color in (("Grey", "95 95 95 184"), ("White", "255 255 255 255"), ("Blue", "26 152 255 255")):
            blocks.append(control(f"CoopMultiRight{prefix}{i}", {**icon, "image": "coop_eight/right_items/" + item, "drawColor": color}, 24001))
        blocks.append(control(f"CoopOwnItem{i}", {**icon, "image": "coop_eight/items/" + item}, 24001))
    blocks.append(control("CoopOwnItemBg", {**panel, "bgcolor_override": "14 14 14 125"}, 24000))
    for i in range(7):
        blocks.append(control(f"CoopB4BItemBg{i}", {**panel, "bgcolor_override": "14 14 14 130"}, 22040))
    return ("\n" + "\n".join(blocks) + "\n").encode("ascii")


def multi_resources(archive, official):
    """Overlay the locally installed compatibility pack, preserving its other resources."""
    source = WorkshopResources(archive)
    result = {}
    vote = official.read(VOTE)
    at = vote.index(b"{") + 1
    result[VOTE] = vote[:at] + b4b_controls(source, multi=True) + multi_controls() + skill_notice_controls(control) + vote[at:]
    for key in (CARD, "resource/ui/hud/localplayerpanel.res"):
        data = source.read(key)
        for tag in (b"IconForSlot_Grenade", b"IconForSlot_First_Aid", b"IconForSlot_Pills"):
            pattern = rb'(?im)(^[ \t]*"?' + tag + rb'"?\s*\{[^{}]*?"visible"\s*")[01](")'
            data, changed = re.subn(pattern, rb'\g<1>0\2', data, count=1)
            if changed != 1:
                raise ValueError(f"Missing {tag!r} in {key}")
        result[key] = data
    key = "scripts/hudlayout.res"
    data, count = re.subn(rb'(?im)(^[ \t]*CHudLocalPlayerDisplay\s*\{[^{}]*?"ypos"\s*")r90(")', rb'\g<1>r103\2', source.read(key), count=1)
    if count != 1:
        raise ValueError("Missing B4B local player anchor")
    result[key] = data
    for item in MULTI_ITEMS:
        tex = "vgui/coop_eight/right_items/" + item
        result["materials/" + tex + ".vtf"] = cropped_icon(official, fields(official.read(f"scripts/weapon_{item}.txt"), "weapon"))
        result["materials/" + tex + ".vmt"] = (f'"UnlitGeneric" {{ "$basetexture" "{tex}" "$translucent" "1" '
                                               '"$vertexcolor" "1" "$vertexalpha" "1" "$ignorez" "1" }\n').encode("ascii")
    return result


def multi_stock_vote(archive):
    # Keep native_resource.py's published defaults intact. Adapt only the local
    # nine-bit build's original native fallback controls, for all seven cards.
    vote = WorkshopResources(archive).read(VOTE)
    for card in range(7):
        for i, item in enumerate(MULTI_ITEMS):
            tag = f'CoopNative{card}Part{26+i}'.encode()
            pattern = rb'("' + tag + rb'" \{[^{}]*?"image" "coop_eight/items/)[^"]+'
            vote, count = re.subn(pattern, lambda m: m[1] + item.encode(), vote, count=1)
            if count != 1:
                raise ValueError("Missing native item " + tag.decode())
    return {VOTE: vote}
