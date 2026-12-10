"""Local R-only / X-inspect / B-carry overlay; does not change personal config.cfg."""
from pathlib import Path
import os
import re
import tempfile
import vpk

VPK_IDS = ("3566800973", "3731722570")
KEY_MARK = b"// COOP_LOCAL_KEYBINDS_V1"
INSPECT_FIELDS = {b"BindKeyboard": b"1", b"BindButton": b"0", b"ButtonMode": b"0", b"MultiClick": b"1"}


def sub_exact(pattern, repl, data):
    result, count = re.subn(pattern, repl, data)
    if count != 1:
        raise ValueError(f"Expected one keybind overlay target for {pattern!r}, got {count}")
    return result


def settings_bytes(data):
    # Preserve custom weapon animations and all unrelated settings byte-for-byte.
    for key, value in INSPECT_FIELDS.items():
        data = sub_exact(rb"(?m)^([ \t]*" + key + rb"[ \t]*=[ \t]*)[^\r\n/]*?(?=[ \t]*(?://|\r?$))",
                         lambda m: m[1] + value, data)
    return data


def cfg_bytes(data):
    data = sub_exact(rb'(?im)^([ \t]*)(?:unbind[ \t]+"b"|bind[ \t]+"b"[ \t]+"\+walk")(?=[ \t]*\r?$)',
                     rb'\1bind "b" "+walk"', data)
    data = sub_exact(rb'(?im)^([ \t]*)bind[ \t]+"x"[ \t]+"(?:\+walk|scripted_user_func iw_key_pressed,1)"(?=[ \t]*\r?$)',
                     rb'\1bind "x" "scripted_user_func iw_key_pressed,1"', data)
    if len(re.findall(rb'(?im)^bind[ \t]+"r"[ \t]+"\+reload"[ \t]*\r?$', data)) != 1:
        raise ValueError("Unexpected R binding in the pack preset")
    # Only the old carry description mentions (X); leave even the encoding and EOLs intact.
    return data.replace(b"+walk(X", b"+walk(B")


def inspect_script(data):
    if KEY_MARK in data:
        return data
    start = data.index(b"\t\tif (ButtonMode <= 0 || ButtonMode > 3 || BindButton <= 0)")
    stop = data.index(b"\tfunction GetMeleeItemNameFromModel(", start)
    eol = b"\r\n" if b"\r\n" in data else b"\n"
    data = data[:start] + eol.join([b"\t\t" + KEY_MARK + b": no gameplay button-mask fallback.",
                                  b"\t\treturn false;", b"\t}", b"", b""]) + data[stop:]
    # Both the in-memory and newly generated settings omit the gameplay mask.
    for key, value, legacy in ((b"BindKeyboard", b"1", b"0"), (b"BindButton", b"0", b"8192"),
                               (b"ButtonMode", b"0", b"1"), (b"MultiClick", b"1", b"2")):
        data = sub_exact(rb"(?m)^(\t" + key + rb" = )" + legacy + rb"(?=[ \t]*[^\r\n]*\r?$)",
                         lambda m: m[1] + value, data)
        data = sub_exact(rb'("\\t' + key + rb' = )[^"\r\n]+(?="[,])', lambda m: m[1] + value, data)
    # An older disk setting may be present on an update, or reloaded with !iw.
    # Always enable the explicit command, never an auto-bind or the old R mask.
    needle = b"\t\t\t\t\tAutoexecKeyboardBinding();"
    data = sub_exact(re.escape(needle), eol.join([
        b"\t\t\t\t\tBindKeyboard = 1;",
        b"\t\t\t\t\tBindButton = 0;",
        b"\t\t\t\t\tButtonMode = 0;",
        needle]), data)
    return data


def inspect_dispatch(data):
    if KEY_MARK in data:
        return data
    # Prefer the pack's VSLib; retain the stock standalone command dispatcher if absent.
    return sub_exact(rb'(?s)// Only a standalone, explicitly configured keyboard alias needs the legacy dispatcher\..*?if \(!keyboardAlias \|\| "VSLib" in getroottable\(\)\) return;',
                     KEY_MARK + b': use the standalone dispatcher only without VSLib.\n'
                     b'if ("VSLib" in getroottable()) return;', data)


def carry_script(data):
    if b"grab_button = 262144" in data and b'_ParseNumber(val, 8192).tointeger()' not in data:
        return data
    for source in (b"grab_button = 8192", b'out.grab_button = _ParseNumber(val, 8192)'):
        count = data.count(source)
        if count != (3 if source.startswith(b"grab_button") else 1):
            raise ValueError(f"Unexpected carry defaults: {source!r}, count {count}")
        data = data.replace(source, source.replace(b"8192", b"262144"))
    return data


def build(game, out, overlay):
    for ident, entries in zip(VPK_IDS, (
        {"inspect_weapon.nut": inspect_script, "director_base_addon.nut": inspect_dispatch},
        {"carryincapconfig.nut": carry_script},
    )):
        name = f"local_{ident}.vpk"
        base = game / "addons" / name
        archive = vpk.open(str(base), path_enc="latin1")
        changed = {}
        for script, transform in entries.items():
            key = "scripts/vscripts/" + script
            value = archive[key].read()
            updated = transform(value)
            if value != updated:
                changed[key] = updated
        overlay(base, out / name, changed)


def updated_texts(game):
    keys = game / "cfg/coop_friend_keys.cfg"
    text_updates = {keys: cfg_bytes(keys.read_bytes())}
    settings = game / "ems/lxc/inspect_weapon/settings.txt"
    if settings.is_file():
        text_updates[settings] = settings_bytes(settings.read_bytes())
    return text_updates


def deploy_texts(text_updates):
    for path, content in text_updates.items():
        if path.read_bytes() == content:
            continue
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            pending = Path(tmp.name)
        try:
            pending.write_bytes(content)
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)
