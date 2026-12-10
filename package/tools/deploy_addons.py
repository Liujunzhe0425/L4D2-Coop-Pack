"""Prepare or verify the selected L4D2 add-ons, configs, and host components."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import uuid
import zipfile
import zlib

import vpk
from steam_paths import remove_file, replace_ready


PACK = Path(__file__).resolve().parents[1]
ROW = re.compile(rb'^\s*"([^"]+)"\s*"([01])"\s*(?://[^\r\n]*)?$')
LEGACY_FREEAIM_VDF = b'"Plugin"\n{\n\t"file"\t"addons/freeaim"\n}\n'
MENU_TOKEN = re.compile(r'\s+|//[^\r\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+', re.DOTALL)


def digest(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _create_temp(parent, prefix=".coop-tmp-", suffix=""):
    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0)
    for _ in range(16):
        candidate = parent / f"{prefix}{uuid.uuid4().hex}{suffix}"
        try:
            fd = os.open(candidate, flags, 0o600)
            os.close(fd)
            return candidate
        except FileExistsError:
            continue
    raise FileExistsError("无法在该目录创建临时文件：" + str(parent))


def replace_file(target, source=None, data=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _create_temp(target.parent)
    try:
        if source is None:
            tmp_path.write_bytes(data)
        else:
            shutil.copyfile(source, tmp_path)
        replace_ready(tmp_path, target)
    finally:
        remove_file(tmp_path, missing_ok=True)


def entry_key(key):
    return key.lower().replace(b"/", b"\\")


def item_keys(item):
    ident = item["id"].encode("ascii")
    return b"local_" + ident + b".vpk", b"workshop\\" + ident + b".vpk"


def installed_key(item):
    local, workshop = item_keys(item)
    return workshop if item["storage"] == "workshop" else local


def read_entries(data):
    entries = {}
    for line in data.splitlines():
        match = ROW.fullmatch(line.strip())
        if match:
            entries.setdefault(entry_key(match[1]), []).append(int(match[2]))
    return entries


def enforce_load_order(data, rules, *, repair):
    lines = data.splitlines(keepends=True)
    for first, second in rules:
        positions = {}
        for index, line in enumerate(lines):
            match = ROW.fullmatch(line.strip())
            if match:
                key = entry_key(match[1])
                if key not in (first, second):
                    continue
                if key in positions:
                    raise ValueError(f"addonlist.txt 中存在重复的排序条目：{key.decode()}")
                positions[key] = index
        if first not in positions or second not in positions or positions[first] < positions[second]:
            continue
        if not repair:
            raise ValueError(f"addonlist.txt 加载顺序不正确：{first.decode()} 必须位于 {second.decode()} 之前。")
        lower_priority_row = lines.pop(positions[second])
        lines.insert(positions[first], lower_priority_row)
    return b"".join(lines)


def enable_items(game, items, priority, retired_keys=()):
    path = game / "addonlist.txt"
    original = path.read_bytes() if path.exists() else None
    data = original if original is not None else b'"AddonList"\r\n{\r\n}\r\n'
    lines = data.splitlines(keepends=True)
    if not any(line.strip() == b"{" for line in lines) or not any(line.strip() == b"}" for line in lines):
        raise ValueError("无法解析游戏的 addonlist.txt 文件：" + str(path))
    endings = b"\r\n" if b"\r\n" in data else b"\n"
    owned = {key for item in items for key in item_keys(item)}
    owned.update(retired_keys)
    rows = []
    for item in items:
        if item.get("format") == "subscription_only_zip":
            continue
        key = installed_key(item)
        enabled = int(item["default_enabled"])
        rows.append(b'\t"' + key + b'"\t\t"' + str(enabled).encode() + b'"' + endings)
    kept = []
    insert = None
    for line in lines:
        match = ROW.fullmatch(line.strip())
        if match and entry_key(match[1]) in owned:
            if insert is None:
                insert = len(kept)
        else:
            kept.append(line)
    if insert is None:
        insert = max(i for i, line in enumerate(kept) if line.strip() == b"}")
    result = b"".join(kept[:insert] + rows + kept[insert:])
    result = enforce_load_order(result, priority, repair=True)
    if result != original:
        if (path.read_bytes() if path.exists() else None) != original:
            raise ValueError("游戏正在修改 addonlist.txt，请先完全退出《求生之路 2》后再重试。")
        replace_file(path, data=result)


def read_menu_title(data):
    text = data.decode("utf-8-sig")
    tokens = MENU_TOKEN.findall(text)
    if "".join(tokens) != text:
        raise ValueError("addoninfo.txt 存在未闭合的字符串")
    tokens = [token for token in tokens if not token.isspace() and not token.startswith("//")]
    if len(tokens) < 5 or tokens[0].strip('"').lower() != "addoninfo" or tokens[1] != "{" or tokens[-1] != "}":
        raise ValueError("addoninfo.txt 结构无效")
    fields = tokens[2:-1]
    if len(fields) % 2 or any(token in ("{", "}") for token in fields):
        raise ValueError("addoninfo.txt 字段格式异常")
    titles = [value.strip('"') for key, value in zip(fields[::2], fields[1::2])
              if key.strip('"').lower() == "addontitle"]
    if len(titles) != 1 or not titles[0].strip():
        raise ValueError("addoninfo.txt 缺少有效标题")
    return titles[0]


def crc_check(path, expected_menu=None):
    archive = vpk.open(str(path), read_header_only=False, path_enc="latin1")
    if not len(archive):
        raise ValueError(f"VPK 模组为空：{path.name}")
    if expected_menu is not None:
        if "addoninfo.txt" not in archive:
            raise ValueError(f"模组缺少 addoninfo.txt：{path.name}")
        with archive["addoninfo.txt"] as member:
            try:
                title = read_menu_title(member.read())
            except ValueError as error:
                raise ValueError(f"模组菜单信息异常（{path.name}）：{error}") from error
        if title != expected_menu:
            raise ValueError(f"模组菜单标题不匹配（{path.name}）：{title!r}")
    for name in archive:
        checksum = 0
        size = 0
        with archive[name] as member:
            for block in iter(lambda: member.read(1024 * 1024), b""):
                checksum = zlib.crc32(block, checksum)
                size += len(block)
            if checksum & 0xffffffff != member.crc32 or size != member.length:
                raise ValueError(f"模组文件已损坏（{path.name} 中的 {name}）")


def sync_bytes(destination, data, check):
    if destination.is_file() and destination.read_bytes() == data:
        return
    if check:
        raise ValueError(f"配置文件缺失或已被改动：{destination}")
    replace_file(destination, data=data)


def sync_startup(game, immersion, check):
    path = game / "cfg/autoexec.cfg"
    data = path.read_bytes() if path.exists() else b""
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    lines = data[len(bom):].splitlines(keepends=True)
    managed = [b"coop_friend_keys", b"coop_unrecord_preset", b"l4d2_workshop_visuals", b"coop_user_keys"]
    required = managed if immersion else [managed[0], managed[-1]]
    commands = []
    kept = []
    for line in lines:
        body = line.rstrip(b"\r\n")
        fragments = []
        comment = b""
        start = 0
        for token in re.finditer(rb'"(?:\\.|[^"\\])*"|//.*|;', body):
            if token[0].startswith(b'"'):
                continue
            fragments.append(body[start:token.start()])
            start = token.end()
            if token[0].startswith(b"//"):
                comment = token[0]
                break
        fragments.append(body[start:])
        remaining = []
        changed = False
        for fragment in fragments:
            statement = fragment.strip()
            if not statement:
                continue
            match = re.fullmatch(rb'exec\s+"?(?:cfg[/\\])?([a-z0-9_]+)(?:\.cfg)?"?', statement, re.I)
            if match and match[1].lower() in managed:
                commands.append(match[1].lower())
                changed = True
            else:
                remaining.append(fragment)
                commands.append(None)
        if not changed:
            kept.append(line)
        elif remaining or comment:
            kept.append(b";".join(remaining) + (b" " if remaining and comment else b"")
                        + comment + line[len(body):])
    if check:
        if [cmd for cmd in commands if cmd is not None] != required or commands[-len(required):] != required:
            raise ValueError(f"启动配置文件 autoexec.cfg 中的载入项或顺序不正确：{path}")
        return
    newline = b"\r\n" if b"\r\n" in data or not data else b"\n"
    if kept and not kept[-1].endswith((b"\n", b"\r")):
        kept[-1] += newline
    block = b"".join(b"exec " + name + b".cfg" + newline for name in required)
    sync_bytes(path, bom + b"".join(kept) + block, False)


def retire_freeaim_loader(game, check):
    loader = game / "addons/freeaim.vdf"
    if not loader.exists() and not loader.is_symlink():
        return
    if check:
        raise ValueError(f"检测到旧版机瞄加载文件 {loader}，请重新运行安装器自动清理。")
    if loader.is_symlink() or not loader.is_file():
        raise ValueError(f"请先手动移除异常的旧版加载文件后再重试：{loader}")
    backup = _create_temp(game.parent, prefix="freeaim-before-menu-", suffix=".vdf.bak")
    try:
        replace_ready(loader, backup)
    except OSError:
        remove_file(backup, missing_ok=True)
        raise
    if backup.read_bytes() == LEGACY_FREEAIM_VDF:
        remove_file(backup)
    else:
        print(f"安装：已另存您原有的自定义 freeaim.vdf 至：{backup}")


def seed_unrecord_calibration(game, check):
    saved = game / "cfg/coop_unrecord_saved.cfg"
    if saved.is_file():
        return
    if check:
        raise ValueError(f"缺少机瞄校准文件：{saved}")
    template = PACK / "defaults" / saved.name
    staged = _create_temp(saved.parent)
    try:
        shutil.copyfile(template, staged)
        try:
            staged.rename(saved)
        except FileExistsError:
            if not saved.is_file():
                raise
    finally:
        remove_file(staged, missing_ok=True)


def migrate_mp5_default(game, check):
    previous = re.compile(
        rb'(?im)^([ \t]*wabi_offset_smg_mp51[ \t]+")3(?:\.0+)?'
        rb'([ \t]+-3\.4070*[ \t]+2\.14150*[ \t]+0(?:\.0+)?")'
    )
    for filename in ("config.cfg", "coop_unrecord_saved.cfg"):
        path = game / "cfg" / filename
        if not path.is_file():
            continue
        data = path.read_bytes()
        updated = previous.sub(rb"\g<1>0.0000\g<2>", data)
        if data != updated:
            if check:
                raise ValueError(f"检测到旧版 MP5 校准参数未迁移：{path}")
            replace_file(path, data=updated)


def sync_settings(game, groups, check):
    for group in groups:
        for source in (PACK / group).rglob("*"):
            if not source.is_file():
                continue
            rel = source.relative_to(PACK / group)
            if source.suffix.lower() != ".vpk" or rel.as_posix() == "addons/coop_eight/arms_fallback.vpk":
                sync_bytes(game / rel, source.read_bytes(), check)
    if check and "plugin" in groups:
        arms_vpk = game / "addons/coop_eight/arms_fallback.vpk"
        if not arms_vpk.is_file():
            raise ValueError(f"缺少八人房低优先级袖口回退包：{arms_vpk}")
        crc_check(arms_vpk, None)
    listen = game / "cfg/listenserver.cfg"
    if not listen.is_file():
        if check:
            raise ValueError(f"缺少本地房配置文件：{listen}")
        replace_file(listen, data=b"// PC listenserver cfg file - intentionally blank\r\n")
    if "immersion" in groups:
        archive = vpk.open(str(game / "addons/local_3809533666.vpk"), path_enc="latin1")
        with archive["freeaim.dll"] as member:
            sync_bytes(game / "addons/freeaim.dll", member.read(), check)
        seed_unrecord_calibration(game, check)
        migrate_mp5_default(game, check)
        retire_freeaim_loader(game, check)
    sync_startup(game, "immersion" in groups, check)


def verify_host(game, immersion):
    for folder in ["host/addons", "host/cfg"] + (["host-with-immersion/addons"] if immersion else []):
        source = PACK / folder
        for expected in source.rglob("*"):
            if expected.is_file():
                target = game / source.name / expected.relative_to(source)
                sync_bytes(target, expected.read_bytes(), True)
    required = {"addons/metamod.vdf", "addons/metamod/bin/server.dll", "addons/metamod/bin/metamod.2.l4d2.dll",
                "addons/metamod/sourcemod.vdf", "addons/sourcemod/bin/sourcemod_mm.dll",
                "addons/sourcemod/bin/sourcemod.2.l4d2.dll", "addons/sourcemod/extensions/sdktools.ext.2.l4d2.dll"}
    for release in json.loads((PACK / "host/frameworks.json").read_text("utf-8")):
        with zipfile.ZipFile(PACK / release["file"]) as framework:
            for name in required.intersection(framework.namelist()):
                sync_bytes(game / name, framework.read(name), True)
                required.remove(name)
    if required:
        raise ValueError("八人房主框架文件不完整，请重新运行安装器修复。")
    plugins = game / "addons/sourcemod/plugins"
    if any((plugins / name).exists() for name in ("nextmap.smx", "l4d_unreservelobby.smx")):
        raise ValueError("存在冲突的 SourceMod 插件未禁用，请重新运行安装器修复。")
    for name in ("server.cfg", "listenserver.cfg"):
        cfg = (game / "cfg" / name).read_bytes()
        for expected in (PACK / "host/server-values.cfg").read_bytes().splitlines():
            key, value = expected.split()
            matches = re.findall(rb'(?im)^[ \t]*' + key + rb'[ \t]+"?([0-9]+)"?[ \t]*(?://[^\r\n]*)?\r?$', cfg)
            if not matches or matches[-1] != value:
                raise ValueError(f"房主配置 {name} 中的 {key.decode()} 参数不匹配。")
    admin = (game / "ems/admin system/settings.txt").read_bytes().rstrip(b"\0")
    fields = {b"AdminsOnly": b"true", b"DisplayMsgs": b"true", b"RetainCvars": b"false",
              b"EnableIdleKick": b"false", b"IdleKickTime": b"60"}
    for key, value in fields.items():
        matches = re.findall(rb'(?im)^[ \t]*' + key + rb'[ \t]*=[ \t]*([a-z0-9]+)', admin)
        if not matches or matches[-1].lower() != value:
            raise ValueError(f"房主管理员配置缺少或更改了 {key.decode()}。")


def paths(game, item):
    folder = game / "addons"
    ident = item["id"]
    return folder / f"local_{ident}.vpk", folder / "workshop" / f"{ident}.vpk"


def retired_load_keys(game, items):
    keys = set()
    for item in items:
        for ident in item.get("replaces", []):
            obsolete = {"id": ident}
            local, workshop = paths(game, obsolete)
            if local.exists() or workshop.exists():
                raise ValueError(f"检测到已废弃的旧模组文件 {local.name}，请重新运行安装器清理。")
            keys.update(item_keys(obsolete))
    return keys


def preflight(game, items, check):
    for item in items:
        local, workshop = paths(game, item)
        bundled = PACK / item["group"] / "addons" / local.name
        if item["storage"] == "workshop":
            if local.exists():
                raise ValueError(f"工坊留订皮肤 {item['id']} 不应存在本地副本：{local.name}")
            if not workshop.is_file():
                raise ValueError(f"缺少工坊留订皮肤文件：{workshop}")
        elif check:
            if workshop.exists():
                raise ValueError(f"本地化模组 {item['id']} 仍残留工坊副本，请重试。")
            if not local.is_file() or digest(local) != item["installed_sha256"]:
                raise ValueError(f"本地模组缺失或校验不符：{local.name}")
        else:
            if not bundled.is_file() or digest(bundled) != item["installed_sha256"]:
                raise ValueError(f"缺少已校验的封存模组文件：{local.name}")


def prepare_local(item, local, current):
    source = PACK / item["group"] / "addons" / local.name
    if not source.is_file() or digest(source) != item["installed_sha256"]:
        raise ValueError("缺少已校验的本地封存模组：" + local.name)
    if (digest(local) if local.is_file() else None) != current:
        raise ValueError("准备期间模组文件发生意外变动：" + local.name)
    replace_file(local, source=source)


def sync_vpks(game, items, check):
    menu_titles = set()
    for item in items:
        local, workshop = paths(game, item)
        target = workshop if item["storage"] == "workshop" else local
        current = digest(target) if target.is_file() else None
        if item["storage"] == "localized":
            if current != item["installed_sha256"]:
                if check:
                    raise ValueError(f"本地模组校验不符：{target.name}")
                prepare_local(item, local, current)
            title = item["menu_title"]
            crc_check(target, title)
            if title.casefold() in menu_titles:
                raise ValueError(f"存在重复的本地模组菜单名：{title!r}")
            menu_titles.add(title.casefold())
        else:
            if not target.is_file():
                raise ValueError(f"缺少工坊留订皮肤文件：{target.name}")
            crc_check(target, None)
    print(f"安装：已校验 {len(menu_titles)} 个本地模组菜单与完整性。", flush=True)


def verify_list(game, items, clean, priority, retired_keys=()):
    data = (game / "addonlist.txt").read_bytes()
    enforce_load_order(data, priority, repair=False)
    entries = read_entries(data)
    if set(retired_keys).intersection(entries):
        raise ValueError("addonlist.txt 中仍残留已废弃的旧模组条目。")
    for item in items:
        key = installed_key(item)
        values = entries.get(key, [])
        for other in set(item_keys(item)) - {key}:
            if other in entries:
                raise ValueError(f"addonlist.txt 残留重复加载项：{other.decode()}")
        if len(values) != 1:
            raise ValueError(f"addonlist.txt 缺少或重复加载项：{key.decode()}")
        if values[0] != int(item["default_enabled"]):
            raise ValueError(f"addonlist.txt 默认启用状态不符：{key.decode()}")
    if clean:
        expected = {installed_key(item) for item in items}
        extra = {key for key in entries if key.endswith(b".vpk")} - expected
        addons = game / "addons"
        for path in list(addons.glob("*.vpk")) + list((addons / "workshop").glob("*.vpk")):
            relative = entry_key(os.fsencode(str(path.relative_to(addons))))
            if relative not in expected:
                extra.add(relative)
        if extra:
            raise ValueError("游戏目录仍残留清单外模组：" + ", ".join(os.fsdecode(k) for k in sorted(extra)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "verify"])
    p.add_argument("game", type=Path)
    p.add_argument("--plugins-only", action="store_true")
    p.add_argument("--initial", action="store_true")
    p.add_argument("--host", action="store_true")
    args = p.parse_args()
    game = args.game.resolve()
    if not (game / "gameinfo.txt").is_file() or not (game / "addons").is_dir():
        p.error("所选目录不是有效的《求生之路 2》left4dead2 目录。")
    manifest = json.loads((PACK / "workshop.json").read_text("utf-8"))
    groups = ["plugin"] if args.plugins_only else list(manifest["collections"])
    items = []
    selected_by_id = {}
    for group in groups:
        collection = manifest["collections"][group]
        for item in collection["items"]:
            if item["id"] in selected_by_id:
                previous, storage = selected_by_id[item["id"]]
                if previous != item or storage != collection["storage"]:
                    raise ValueError(f"清单中共享模组定义不一致：{item['id']}")
                continue
            selected_by_id[item["id"]] = (item, collection["storage"])
            items.append(dict(item, storage=collection["storage"], group=group))
    items.sort(key=lambda item: item["addonlist_order"] or sys.maxsize)
    selected = {installed_key(item) for item in items}
    rules = manifest["required_load_order"]
    if rules and isinstance(rules[0], str):
        rules = [rules]
    pairs = [tuple(entry_key(name.encode("ascii")) for name in rule) for rule in rules]
    priority = [pair for pair in pairs if selected.intersection(pair)]
    retired_keys = retired_load_keys(game, items)
    check = args.action == "verify"
    if args.host and not check:
        p.error("内部参数错误。")
    preflight(game, items, check)
    sync_vpks(game, items, check)
    if not check:
        enable_items(game, items, priority, retired_keys)
    verify_list(game, items, clean=check and args.initial, priority=priority, retired_keys=retired_keys)
    sync_settings(game, groups, check)
    if args.host:
        verify_host(game, "immersion" in groups)
    localized = sum(item["storage"] == "localized" for item in items)
    enabled = sum(bool(item["default_enabled"]) for item in items)
    print(f"安装：校验通过（启用 {enabled} 项，关闭 {len(items) - enabled} 项；本地模组 {localized} 个，工坊留订 {len(items) - localized} 个）。", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile) as err:
        sys.exit(str(err))
