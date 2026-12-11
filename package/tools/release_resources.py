"""Apply only this release's small overlays to the pinned GitHub foundation."""
import re
import struct
import zlib
import shutil
import b4b_resource
import keybind_local
import native_resource
import vpk

def vpk_overlay(source,target,changes):
    """Write a deterministic VPK1; preserve extensionless Valve members too."""
    if not changes:
        shutil.copyfile(source,target)
        return
    archive=vpk.open(str(source),path_enc="latin1")
    tree={}
    for key in (set(archive)|changes.keys())-{name for name,value in changes.items() if value is None}:
        folder,_,leaf=key.rpartition("/")
        stem,sep,ext=leaf.rpartition(".")
        if not sep:
            stem,ext=leaf," "
        if not stem or not ext or any(c in key for c in ("\\\\",":",chr(0))) or any(p in (".","..","") for p in key.split("/")):
            raise ValueError("Invalid Workshop VPK path.")
        items=tree.setdefault(ext,{}).setdefault(folder or " ",{})
        if stem in items:
            raise ValueError("Duplicate Workshop VPK path.")
        items[stem]=key
    toc=bytearray()
    contents=[]
    offset=0
    def name(value):
        return value.encode("latin1")+bytes(1)
    for ext,folders in sorted(tree.items()):
        toc.extend(name(ext))
        for folder,items in sorted(folders.items()):
            toc.extend(name(folder))
            for stem,key in sorted(items.items()):
                toc.extend(name(stem))
                body=changes[key] if key in changes else archive[key].read()
                toc.extend(struct.pack("<IHHIIH",zlib.crc32(body),0,0x7fff,offset,len(body),0xffff))
                contents.append(body)
                offset+=len(body)
            toc.append(0)
        toc.append(0)
    toc.append(0)
    with target.open("wb") as out:
        out.write(struct.pack("<III",0x55aa1234,1,len(toc)));out.write(toc)
        for body in contents:out.write(body)


def one(data, pattern, repl):
    data, count = re.subn(pattern, repl, data, count=1)
    if count != 1:
        raise ValueError("Baseline resource does not match: " + repr(pattern))
    return data


def retime_saw_viewmodel(stock):
    """Retiming only the stock draw and idle-to-running transition clips."""
    mdl = bytearray(stock)
    count, table = struct.unpack_from("<II", mdl, 180)
    if mdl[:8] != b"IDST\x31\x00\x00\x00" or count != 28 or table + count * 100 > len(mdl):
        raise ValueError("Unexpected stock chainsaw Studio model")
    speeds = {b"@deploy": (66, 0.28), b"@idle2rev": (12, 0.12), b"a_idle2rev": (12, 0.12)}
    for i in range(count):
        at = table + 100 * i
        offset, fps, _flags, frames = struct.unpack_from("<ifii", mdl, at + 4)
        start = at + offset
        if start < 0 or start >= len(mdl):
            raise ValueError("Invalid stock chainsaw animation name")
        name = bytes(mdl[start:mdl.index(0, start)])
        if name not in speeds:
            continue
        expected, duration = speeds.pop(name)
        if frames != expected or fps != 30.0:
            raise ValueError("Unexpected animation frame count: " + repr(name))
        struct.pack_into("<f", mdl, at + 8, (frames - 1) / duration)
    if speeds:
        raise ValueError("A stock chainsaw animation is missing")
    return bytes(mdl)
KEY_MODS = dict(zip(keybind_local.VPK_IDS, (
    {"inspect_weapon.nut": keybind_local.inspect_script, "director_base_addon.nut": keybind_local.inspect_dispatch},
    {"carryincapconfig.nut": keybind_local.carry_script},
)))


def menu_info(data,title):
    from deploy_addons import read_menu_title
    value=title.replace(chr(92),"/").replace('"',"'").encode("utf8")
    author=re.search(rb'(?im)^[ \t]*"?addonauthor"?[ \t]+"([^"\r\n]+)"',data)
    credit=b''
    if author:
        text=author[1].decode("utf8",errors="ignore").replace(chr(92),"/").replace('"',"'")
        credit=b'\n\t"addonauthor" "'+text.encode("utf8")+b'"'
    if data:
        changed,count=re.subn(rb'(?im)(\b"?addontitle"?\s+")[^"]*(")',lambda m:m[1]+value+m[2],data,count=1)
        if count:
            try:
                if read_menu_title(changed)==title:
                    return changed
            except (ValueError,UnicodeError):
                pass
    return (b'"AddonInfo"\n{\n\t"addontitle" "'+value+b'"'+credit+
            b'\n\t"addondescription" "Previous GitHub release foundation with local pack overlay."\n}\n')


PATCH_IDS = frozenset(("2314785668", "2848399287", "3229160997", "3480207636",
                       "3548015440", "3566800973", "3712601191", "3731722570", "3828748697", "3842345920", "3845148587"))


def gameplay(ident, source, target, game):
    """Overlay only an allowlisted, verified previous release output."""
    if ident not in PATCH_IDS:
        raise ValueError("Unknown release overlay: " + ident)
    archive = vpk.open(str(source), path_enc="latin1")
    changes = {}
    official = native_resource.GameResources(game) if ident in ("2848399287", "3229160997") else None
    if ident == "2848399287":
        key = "scripts/weapon_chainsaw.txt"
        saw = one(official.read(key), rb'("DeployDuration"\s*")0\.5"', rb'\g<1>0.1"')
        changes[key] = one(saw, rb'("clip_size"\s*")30"', rb'\g<1>250"')
        model = "models/weapons/melee/v_chainsaw.mdl"
        changes[model] = retime_saw_viewmodel(official.read(model))
        key = "scripts/weapon_grenade_launcher.txt"
        # Use the retail launcher reload, ammo type, HUD class and animation values.
        # Only the magazine capacity differs; the SourceMod pile hook owns refill.
        changes[key] = one(official.read(key), rb'("clip_size"\s*")1"', rb'\g<1>4"')
    elif ident == "3480207636":
        key = "scripts/vscripts/director_base_addon.nut"
        changes[key] = one(archive[key].read(),
            rb'(?ms)^[ \t]*if\(playerweapon\.GetClassname\(\) == "weapon_grenade_launcher"\)\s*\{\s*playerweapon\.GiveDefaultAmmo\(\)\s*player\.GiveAmmo\(30\);\s*\}[ \t]*\r?\n', b'')
    elif ident == "3229160997":
        changes = b4b_resource.multi_resources(archive, official)
    elif ident == "2314785668":
        changes = b4b_resource.multi_stock_vote(archive)
    elif ident == "3548015440":
        key="scripts/vscripts/director_base_addon.nut"
        changes[key]=one(archive[key].read(),rb'(Convars\.SetValue\("z_common_limit", )100(\);)',rb'\g<1>120\2')
        key="addoninfo.txt"
        menu=menu_info(archive[key].read(),"普感上限 120")
        text="普通感染者默认同屏上限 120。战役或事件独立的 Director 选项优先；不改特感或尸潮刷新。"
        changes[key]=one(menu,rb'(?im)(\b"?addondescription"?\s+")[^"]*(")',
                         lambda m:m[1]+text.encode("utf8")+m[2])
    elif ident == "3712601191":
        import mantle_local
        key = mantle_local.SOURCE
        changes[key] = mantle_local.mantle_script(archive[key].read())
        key = "addoninfo.txt"
        changes[key] = one(archive[key].read(), rb'(?im)(^\s*AddonDescription\s+")(")', lambda m:
                           m[1] + "地面 W 加空格保持原版判定，空中面对合适障碍再按空格可攀爬；自动第三人称在攀爬结束时恢复。".encode("utf-8") + m[2])
    elif ident == "3828748697":
        from hashlib import sha256
        import sentry_patch
        if sha256(source.read_bytes()).hexdigest() != sentry_patch.BASE_VPK_SHA256:
            raise ValueError("Unexpected sealed Engineer Sentry base")
        key = sentry_patch.MEMBER
        changes[key] = sentry_patch.patch_engineer_sentry(archive[key].read())
        key = "addoninfo.txt"
        changes[key] = one(archive[key].read(), rb' Deployable Sentry Guns from Team Fortress 2\.',
                           "全队同时可部署普通炮台、迷你炮台各一座。对准自己的炮台长按交互键 2 秒回收。".encode("utf-8"))
    elif ident == "3845148587":
        # Leave genuine GL magazine ammo and native reload alone. Exclude it
        # from each stock fake-clip / empty-weapon tracking entry point only.
        key = "scripts/vscripts/manualgunswitch.nut"
        src = archive[key].read()
        anchor = b'!NetProps.HasProp(aw, "m_upgradeBitVec")'
        if src.count(anchor) != 5:
            raise ValueError("Unexpected Manual Gun Switch launcher overlap")
        changes[key] = src.replace(anchor, b'aw.GetClassname() == "weapon_grenade_launcher" || ' + anchor)
    elif ident == "3842345920":
        # Keep the individual Frenzy and rifle statistics; remove only the
        # separate script that turns a held trigger into repeated shots.
        key = "scripts/vscripts/director_base_addon.nut"
        changes[key] = one(archive[key].read(), rb'(?m)^IncludeScript\("coop_military",getroottable\(\)\);[ \t]*(?:\r?\n|$)', b'')
        changes["scripts/vscripts/coop_military.nut"] = None
        key = "addoninfo.txt"
        changes[key] = one(archive[key].read(), "长按左键可连续射击。".encode("utf8"),
                           "左键遵循原版开火规则。".encode("utf8"))
    elif ident in KEY_MODS:
        for name, transform in KEY_MODS[ident].items():
            key = "scripts/vscripts/" + name
            changes[key] = transform(archive[key].read())
    vpk_overlay(source, target, changes)
