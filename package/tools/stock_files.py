"""Read the installed App 550 depot inventories written by Steam (ContentManifest protobuf)."""
from pathlib import Path, PureWindowsPath
import hashlib
import os
import re
import stat
import struct
import time

from steam_paths import at, read_vdf, remove_dir


class Stock(dict):
    def __init__(self):
        super().__init__()
        self.directories = set()



def varint(data, pos):
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(data):
            break
        byte = data[pos]
        pos += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, pos
    raise ValueError("Steam depot 清单含不完整的整数。")


def fields(data):
    pos = 0
    while pos < len(data):
        tag, pos = varint(data, pos)
        field, kind = divmod(tag, 8)
        if not field:
            raise ValueError("Steam depot 清单字段无效。")
        if kind == 0:
            value, pos = varint(data, pos)
        elif kind in (1, 2, 5):
            if kind == 2:
                size, pos = varint(data, pos)
            else:
                size = 8 if kind == 1 else 4
            if pos + size > len(data):
                raise ValueError("Steam depot 清单的数据长度无效。")
            value = data[pos:pos + size]
            pos += size
        else:
            raise ValueError("Steam depot 清单格式暂不受支持。")
        yield field, value


def relative(name):
    path = PureWindowsPath(name)
    if (not path.parts or path.anchor or path.drive or '..' in path.parts or
            any(':' in part or part.endswith((' ', '.')) or part in ('.', '..')
                for part in path.parts)):
        raise ValueError("游戏清单含不安全的相对路径。")
    return path.as_posix()


def read_manifest(path, depot_id, manifest_id):
    raw = memoryview(path.read_bytes())
    pos = 0
    sections = {}
    while pos + 4 <= len(raw):
        magic = struct.unpack_from('<I', raw, pos)[0]
        pos += 4
        if magic == 0x32C415AB:
            break
        if pos + 4 > len(raw):
            raise ValueError("Steam depot 清单不完整。")
        length = struct.unpack_from('<I', raw, pos)[0]
        pos += 4
        if pos + length > len(raw) or magic in sections:
            raise ValueError("Steam depot 清单分段无效。")
        sections[magic] = raw[pos:pos + length]
        pos += length
    if pos != len(raw) or 0x71F617D0 not in sections or 0x1F4812BE not in sections:
        raise ValueError("Steam depot 清单不完整。")
    meta = dict(fields(sections[0x1F4812BE]))
    if meta.get(1) != int(depot_id) or meta.get(2) != int(manifest_id) or meta.get(4, 0):
        raise ValueError("Steam depot 清单与当前安装不匹配或尚未解密。")
    result = Stock()
    for number, record in fields(sections[0x71F617D0]):
        if number != 1:
            continue
        row = {k: v for k, v in fields(record) if k in (1, 2, 3, 5)}
        name = relative(bytes(row[1]).decode('utf-8')).casefold()
        if row.get(3, 0) & 64:
            result.directories.add(name)
            continue
        digest = bytes(row[5])
        if len(digest) != 20:
            raise ValueError("Steam depot 文件校验值无效。")
        size = int(row.get(2, 0))
        # Steam uses a zero digest rather than SHA1("") for zero-length placeholders.
        if size == 0 and digest == bytes(20):
            digest = hashlib.sha1(b"").digest()
        result[name] = (size, digest.hex())
    if not result:
        raise ValueError("Steam depot 清单为空。")
    return result


def installed(root, game):
    apps = game.parent.parent.parent
    state = at(read_vdf(apps / "appmanifest_550.acf"), "AppState").value
    if at(state, "appid").value != "550" or at(state, "installdir").value.casefold() != game.parent.name.casefold():
        raise ValueError("游戏目录与 Steam App 550 的安装记录不一致。")
    depots = at(state, "InstalledDepots").value
    files = Stock()
    for record in depots:
        depot_id = record.key
        manifest_id = at(record.value, "manifest").value
        if not depot_id.isdecimal() or not manifest_id.isdecimal():
            raise ValueError("Steam depot 编号无效。")
        name = f"{depot_id}_{manifest_id}.manifest"
        for folder in (root / "depotcache", apps.parent / "depotcache", apps / "depotcache"):
            src = folder / name
            if src.is_file():
                depot = read_manifest(src, depot_id, manifest_id)
                files.update(depot)
                files.directories.update(depot.directories)
                break
        else:
            raise FileNotFoundError("缺少 Steam 当前安装版本的 depot 清单：" + name)
    if not {"left4dead2.exe", "bin/steam_api.dll", "left4dead2/gameinfo.txt"}.issubset(files):
        raise ValueError("App 550 的原版索引缺少关键文件。")
    return files


def steam_validate():
    # ShellExecute the steam:// protocol via the user's installed Steam client.
    import subprocess
    command = ("$d=(New-Object -ComObject Shell.Application).Windows().Item([uint32]8).Document.Application; "
               "$d.ShellExecute('steam://validate/550','','','open',1)")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                   check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def catalog(root, game):
    try:
        return installed(root, game)
    except (FileNotFoundError, ValueError) as exc:
        # A naked Steam validation can overwrite modified official files before a backup exists.
        # Refuse to infer an original-file allowlist from an untrusted installation.
        raise RuntimeError(f"无法读取 Steam App 550 的完整官方清单（{exc}）。请先完成 Steam 下载或取回相应的 depot 清单再试。") from exc


def regular_files(folder, directory=None):
    """Reject junctions before traversal. Never descend to a linked directory."""
    if not os.path.lexists(folder):
        return
    if folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("请先移走目录联接或符号链接：" + str(folder))
    empty = True
    for item in folder.iterdir():
        empty = False
        meta = item.lstat()
        if meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("请先移走目录联接或符号链接：" + str(item))
        if stat.S_ISDIR(meta.st_mode):
            yield from regular_files(item, directory)
        elif stat.S_ISREG(meta.st_mode):
            yield item
        else:
            raise ValueError("游戏目录内含特殊文件：" + str(item))
    if directory is not None:
        directory(folder, empty)


def valid(file, spec):
    if not file.is_file() or file.stat().st_size != spec[0]:
        return False
    if file.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("请先移走原版文件位置的文件系统链接：" + str(file))
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, "sha1").hexdigest() == spec[1]


def mismatches(folder, stock, skip=()):
    skip = set(skip)
    return {name for name, spec in stock.items() if name not in skip and not valid(folder / name, spec)}


def repair(folder, stock, bad):
    if not bad:
        return
    print(f"Steam 正在修复 {len(bad)} 个缺失或内容异常的官方文件，请留意 Steam 下载页。", flush=True)
    steam_validate()
    deadline = time.monotonic() + 1800
    remaining = set(bad)
    settled = 0
    manifest = folder.parent.parent / "appmanifest_550.acf"
    while settled < 2 and time.monotonic() < deadline:
        time.sleep(5)
        remaining = {name for name in remaining if not valid(folder / name, stock[name])}
        try:
            state = at(read_vdf(manifest), "AppState").value
            idle = at(state, "StateFlags").value == "4"
        except (OSError, ValueError):
            idle = False
        settled = settled + 1 if not remaining and idle else 0
    if remaining:
        raise RuntimeError("Steam 尚未修复全部官方文件，请完成 App 550 校验后重试：" + sorted(remaining)[0])
    if settled < 2:
        raise RuntimeError("Steam 仍在后台校验 App 550，请等待下载页处理完成后重试。")


# Locations in a Source game which load loose resources, extensions and mods.
CONTENT_FOLDERS = set("addons bin cfg custom download downloads downloadlists ems expressions maps materials media models particles resource scenes scripts shaders sound subresource vgui".split())
ENGINE_FOLDERS = set("left4dead2 left4dead2_dlc1 left4dead2_dlc2 left4dead2_dlc3 update hl2 platform".split())
LOADER_EXTENSIONS = {".asi", ".dll", ".vdf", ".vpk", ".cfg", ".nut", ".fx", ".fxh"}
GENERATED_SETTINGS = {"cfg/video.txt", "cfg/video.bak", "cfg/videodefaults.txt"}


def mod_location(path):
    parts = PureWindowsPath(path).parts
    if len(parts) == 1:
        return (path == "steam_appid.txt" or PureWindowsPath(path).suffix in LOADER_EXTENSIONS
                or parts[0].startswith(("reshade", "dxvk", "enb")))
    if parts[0] in {"8人联机自动化脚本", "ak_skin_audio"}:
        return True
    if parts[0] in ENGINE_FOLDERS:
        relative_path = '/'.join(parts[1:])
        if relative_path in GENERATED_SETTINGS:
            return False
        return (parts[1] in CONTENT_FOLDERS or any(part in CONTENT_FOLDERS for part in parts[2:-1]) or PureWindowsPath(path).suffix in LOADER_EXTENSIONS
                or parts[1] in ("gameinfo.txt", "addonlist.txt"))
    return (parts[0] in CONTENT_FOLDERS or parts[0].startswith(("reshade", "enb", "dxvk"))
            or (len(parts) > 2 and parts[1] in CONTENT_FOLDERS))


def extras(folder, stock, *, factory, managed):
    result = {}
    for src in regular_files(folder):
        name = src.relative_to(folder).as_posix()
        key = name.casefold()
        if key in stock or managed(key):
            continue
        if factory or mod_location(key):
            with src.open('rb') as stream:
                result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def prune(folder, official_dirs):
    for root, _, _ in os.walk(folder, topdown=False):
        current = Path(root)
        if current == folder or current.relative_to(folder).as_posix().casefold() in official_dirs:
            continue
        if current.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("请先移走目录联接：" + str(current))
        if not any(current.iterdir()):
            remove_dir(current)

