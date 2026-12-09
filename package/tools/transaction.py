"""Prepare a verified L4D2 modpack profile outside the game, then commit, update, or restore."""
import contextlib
import csv
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import winreg
import zipfile

from steam_paths import (
    atomic,
    create_temp,
    find_game,
    options,
    remove_dir,
    remove_file,
    remove_tree,
    replace_ready,
    scoped,
    steam_root,
)


TREES = ("addons", "ems", "cfg/sourcemod")
CFG = {"cfg/autoexec.cfg", "cfg/config.cfg", "cfg/listenserver.cfg", "cfg/server.cfg",
       "cfg/coop_friend_keys.cfg", "cfg/coop_unrecord_menu.cfg", "cfg/coop_unrecord_saved.cfg",
       "cfg/coop_unrecord_preset.cfg", "cfg/l4d2_workshop_visuals.cfg"}
ADMIN = {"AdminsOnly": "true", "DisplayMsgs": "true", "RetainCvars": "false",
         "EnableIdleKick": "false", "IdleKickTime": "60"}
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_file(path):
    return json.loads(path.read_text("utf-8"))


def save(path, data):
    atomic(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def child(root, rel):
    rel = Path(rel)
    if rel.is_absolute() or rel.drive or not rel.parts or any(
            p in (".", "..") or ":" in p or p.endswith((" ", ".")) for p in rel.parts):
        raise ValueError("发现无效的文件相对路径：" + str(rel))
    path = root / rel
    for component in (path, *path.parents):
        if component == root:
            break
        if os.path.lexists(component) and component.lstat().st_file_attributes & 0x400:
            raise ValueError("安装路径中存在符号链接或目录联接，请先处理后再试：" + str(component))
    return scoped(path, root)


def copy(src, dst, guard=None):
    dst.parent.mkdir(parents=True, exist_ok=True)
    name, fd = create_temp(dst.parent)
    os.close(fd)
    try:
        shutil.copyfile(src, name)
        replace_ready(name, dst, guard)
    finally:
        remove_file(name, missing_ok=True)


def inventory(root, cfg, *, backup=None):
    """Snapshot add-on trees and explicitly managed CFGs without traversing reparse points."""
    files = {}
    def visit(rel):
        path = child(root, rel)
        if path.is_dir():
            for entry in path.iterdir():
                visit(entry.relative_to(root).as_posix())
        elif path.is_file():
            digest = sha(path)
            if backup is not None:
                dst = child(backup, rel)
                if not dst.is_file() or sha(dst) != digest:
                    copy(path, dst)
                    if sha(dst) != digest:
                        raise IOError("备份期间文件被其他程序改动，请关闭游戏及杀毒拦截后重试：" + rel)
            files[rel] = digest
        elif path.exists():
            raise ValueError("无法备份特殊类型的文件：" + rel)
    for rel in [*TREES, "addonlist.txt", *sorted(cfg)]:
        visit(rel)
    return files


def allowed(rel, cfg):
    return rel in cfg or rel == "addonlist.txt" or any(rel.startswith(tree + "/") for tree in TREES)


def reconcile(game, old, new, source, cfg):
    actual = inventory(game, cfg)
    for rel in set(old) | set(new) | set(actual):
        if not allowed(rel, cfg) or actual.get(rel) not in (old.get(rel), new.get(rel)):
            raise RuntimeError("检测到安装过程中有外部程序改动了游戏文件（已停止改动以保护数据）：" + rel)
    for rel, digest in new.items():
        if actual.get(rel) != digest and sha(child(source, rel)) != digest:
            raise IOError("准备好的来源文件校验不通过：" + rel)
    for rel in sorted(set(old) - set(new), reverse=True):
        target = child(game, rel)
        if target.exists():
            if sha(target) != old[rel]:
                raise RuntimeError("文件在清理前被外部改动：" + rel)
            remove_file(target)
    for tree in TREES:
        folder = child(game, tree)
        if folder.is_dir():
            for current, _, _ in os.walk(folder, topdown=False):
                directory = child(game, Path(current).relative_to(game))
                if directory != folder and not any(directory.iterdir()):
                    remove_dir(directory)
    for rel, digest in new.items():
        if actual.get(rel) == digest:
            continue
        target = child(game, rel)
        def check_original():
            if (sha(target) if target.is_file() else None) != actual.get(rel):
                raise RuntimeError("文件在写入前被外部改动：" + rel)
        copy(child(source, rel), target, check_original)
    if inventory(game, cfg) != new:
        raise IOError("写入后的游戏目录与目标校验清单不一致，请重新运行安装器重试。")


def groups(pack, plugins_only):
    collections = json_file(pack / "workshop.json")["collections"]
    names = ["plugin"] if plugins_only else list(collections)
    items = {}
    for name in names:
        group = collections[name]
        for item in group["items"]:
            ident = item["id"]
            if not re.fullmatch(r"[1-9]\d{0,19}", ident):
                raise ValueError("配置清单中存在无效的工坊项目编号。")
            value = (group["storage"], item["workshop_sha1"], item["installed_sha256"])
            if ident in items and items[ident] != value:
                raise ValueError("配置清单中同一项目的校验信息不一致：" + ident)
            items[ident] = value
    return names, items


def launch_options(before, host):
    args = re.findall(r'(?:"(?:\\.|[^"\\])*"|[^\s"]+)+', before or "")
    kept = []
    i = 0
    while i < len(args):
        opt = args[i].strip('"').lower()
        if opt in ("+sv_setmax", "-maxplayers"):
            i += 1
            if i < len(args) and re.fullmatch(r'-?\d+', args[i].strip('"')):
                i += 1
            continue
        if opt not in ("-insecure", "-secure"):
            kept.append(args[i])
        i += 1
    return " ".join(kept + (["-insecure", "+sv_setmax", "31", "-maxplayers", "31"] if host else ["-insecure"]))


def settings(path, pairs, sep):
    data = path.read_bytes() if path.is_file() else b""
    nul = data[len(data.rstrip(b"\0")):]
    lines = data.rstrip(b"\0").splitlines()
    names = b"|".join(re.escape(key.encode()) for key in pairs)
    pattern = rb"^[ \t]*(?:" + names + rb")\b[ \t]*" + (b"=" if sep == " = " else rb"[ \t]")
    lines = [line for line in lines if not re.match(pattern, line, flags=re.I)]
    lines.extend((key + sep + value).encode() for key, value in pairs.items())
    atomic(path, b"\r\n".join(lines) + b"\r\n" + nul)


def install_host(pack, stage, immersion):
    for release in json_file(pack / "host/frameworks.json"):
        src = child(pack, release["file"])
        if sha(src) != release["sha256"]:
            raise ValueError("房主框架文件校验不通过：" + src.name)
        with zipfile.ZipFile(src) as z:
            for entry in z.infolist():
                rel = Path(entry.filename)
                if entry.is_dir() or rel.parts[0] not in ("addons", "cfg"):
                    continue
                if rel.parts[0] == "cfg" and (len(rel.parts) < 3 or rel.parts[1] != "sourcemod"):
                    raise ValueError("房主框架包含未列入范围的配置：" + entry.filename)
                atomic(child(stage, rel), z.read(entry))
    folders = ["host/addons", "host/cfg"]
    if immersion:
        folders.append("host-with-immersion/addons")
    for name in folders:
        root = pack / name
        for src in root.rglob("*"):
            if src.is_file():
                copy(src, child(stage, Path(root.name) / src.relative_to(root)))
    for name in ("nextmap.smx", "l4d_unreservelobby.smx"):
        src = stage / "addons/sourcemod/plugins" / name
        if src.is_file():
            dst = src.parent / "disabled" / name
            dst.parent.mkdir(exist_ok=True)
            replace_ready(src, dst)
    pairs = dict(line.split() for line in (pack / "host/server-values.cfg").read_text("utf-8-sig").splitlines() if line.strip())
    for name in ("server.cfg", "listenserver.cfg"):
        settings(stage / "cfg" / name, pairs, " ")
    settings(stage / "ems/admin system/settings.txt", ADMIN, " = ")


def deploy(pack, game, action, plugins_only, host):
    script = pack / "tools/deploy_addons.py"
    bootstrap = "import runpy,sys,pathlib; p=sys.argv.pop(1);sys.path.insert(0,str(pathlib.Path(p).parent));sys.argv[0]=p;runpy.run_path(p,run_name='__main__')"
    args = [sys.executable, "-B", "-X", "utf8", "-c", bootstrap, str(script), action, str(game)]
    if plugins_only:
        args.append("--plugins-only")
    if action == "verify":
        args.append("--initial")
        if host:
            args.append("--host")
    subprocess.run(args, check=True)


def build_stage(pack, case, plugins_only, host):
    stage = case / "stage"
    (stage / "addons/workshop").mkdir(parents=True)
    # deploy_addons checks this marker to distinguish a Source game directory.
    # It never enters the deployment manifest.
    (stage / "gameinfo.txt").write_text("", encoding="ascii")
    deploy(pack, stage, "prepare", plugins_only, host)
    if host:
        install_host(pack, stage, not plugins_only)
    deploy(pack, stage, "verify", plugins_only, host)
    return stage


def running(name):
    result = subprocess.run(["tasklist.exe", "/FI", "IMAGENAME eq " + name, "/FO", "CSV", "/NH"],
                            capture_output=True, check=True, creationflags=HIDDEN)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    for row in csv.reader(result.stdout.decode("mbcs", "replace").splitlines()):
        if len(row) < 2 or row[0].casefold() != name.casefold():
            continue
        handle = kernel.OpenProcess(0x100000, False, int(row[1]))
        if not handle:
            if ctypes.get_last_error() == 87:
                continue
            # Windows can retain protected, terminated game objects visible in tasklist.
            # Confirm no threads, handles or address space before ignoring access-denied PIDs.
            pid = int(row[1])
            probe = ("$ErrorActionPreference='Stop'; $p=Get-CimInstance Win32_Process -Filter "
                     f"'ProcessId={pid}'; "
                     "if(!$p -or ($p.ThreadCount -eq 0 -and $p.HandleCount -eq 0 -and "
                     "$p.VirtualSize -eq 0)){exit 0};exit 1")
            checked = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", probe],
                                     capture_output=True, creationflags=HIDDEN)
            if checked.returncode == 0:
                continue
            return True
        try:
            if kernel.WaitForSingleObject(handle, 0) != 0:
                return True
        finally:
            kernel.CloseHandle(handle)
    return False


def running_steam_apps():
    result = set()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\Apps") as apps:
        for i in range(winreg.QueryInfoKey(apps)[0]):
            ident = winreg.EnumKey(apps, i)
            try:
                with winreg.OpenKey(apps, ident) as app:
                    if winreg.QueryValueEx(app, "Running")[0]:
                        result.add(ident)
            except FileNotFoundError:
                pass
    return result


def require_idle(steam_shutdown=False):
    deadline = time.monotonic() + 20
    while True:
        if running("left4dead2.exe") or running("srcds.exe"):
            raise RuntimeError("请先正常退出《求生之路 2》和本机游戏服务器，再重新运行安装器。")
        if not steam_shutdown:
            return
        active = running_steam_apps()
        if not active:
            return
        other = active - {"550"}
        if other:
            raise RuntimeError("Steam 中仍有其他游戏正在运行（App ID " + "、".join(sorted(other)) + "）。请先退出后重试。")
        # Steam updates Running asynchronously after the last SDK worker has actually exited.
        # Keep the same protection if another App 550 client is active or if the game starts.
        if time.monotonic() >= deadline:
            raise RuntimeError("Steam 仍将 App 550 标记为运行中。请待游戏及云同步结束后重试。")
        time.sleep(0.5)


def start_steam(root):
    # A 32-bit embedded interpreter on 64-bit Windows must reach the native desktop shell.
    windows = Path(os.environ["SystemRoot"])
    relative = Path("WindowsPowerShell/v1.0/powershell.exe")
    powershell = windows / "Sysnative" / relative
    if not powershell.is_file():
        powershell = windows / "System32" / relative
    script = ("$ErrorActionPreference='Stop'; $d=(New-Object -ComObject Shell.Application).Windows()."
              "Item([uint32]8).Document.Application; $d.ShellExecute($env:COOP_STEAM_EXE,'-silent','', 'open',1)")
    subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script], check=True,
                   env={**os.environ, "COOP_STEAM_EXE": str(root / "steam.exe")}, creationflags=HIDDEN)


def write_launch(root, config, previous, wanted):
    now = options(config)
    if now == wanted:
        return
    if previous is not None and now != previous:
        raise RuntimeError("检测到 Steam 启动项在操作期间被手动改动，已保留当前值。请确认后重试。")
    require_idle(steam_shutdown=True)
    was_running = running("steam.exe")
    if was_running:
        print("安装：正在自动关闭 Steam 以写入游戏启动项，完成后会自动重新打开 Steam，请勿关闭窗口...", flush=True)
        subprocess.Popen([str(root / "steam.exe"), "-shutdown"], creationflags=HIDDEN)
        end = time.monotonic() + 90
        while running("steam.exe"):
            if time.monotonic() >= end:
                raise TimeoutError("Steam 未能在 90 秒内自动退出（可能停留在弹窗或云同步）。请手动完全退出 Steam 后，重新运行安装器。")
            time.sleep(0.5)
    try:
        disk = options(config)
        if disk != wanted:
            if previous is not None and disk != previous:
                raise RuntimeError("Steam 退出时保存了新的启动项，已保留这些改动。请重新运行安装器。")
            options(config, wanted, remove=wanted is None)
    finally:
        if was_running:
            start_steam(root)


def connect(game, dll=None):
    from steam_session import session
    return session(dll or game.parent / "bin/steam_api.dll")


@contextlib.contextmanager
def exclusive(base):
    with (base / "install.lock").open("a+b") as stream:
        stream.seek(0, 2)
        if not stream.tell():
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            raise RuntimeError("已有另一个整合包安装器窗口正在运行，请等待其结束后再试。") from e
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def check_pending_accounts(base, owner_pointer):
    for pointer in base.glob("latest-*.json"):
        if pointer == owner_pointer:
            continue
        ident = json_file(pointer)
        if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
            raise ValueError("发现损坏的备份索引文件：" + pointer.name)
        tx_path = child(base, ident + "/transaction.json")
        if tx_path.is_file():
            state = json_file(tx_path)
            if state["phase"] not in ("done", "restored", "superseded"):
                raise RuntimeError("该游戏目录中有另一个 Steam 账号的安装尚未完成，请先切回原账号完成或恢复。")


def ask(prompt_text, token, flag):
    if not flag and input(prompt_text).strip() != token:
        raise RuntimeError("您已取消本次操作，游戏目录与订阅未做任何修改。")


def stage_release(pack, case):
    out = case / "release"
    out.mkdir(exist_ok=True)
    manifest = pack / "SHA256SUMS.txt"
    for line in manifest.read_text("utf-8-sig").splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([a-fA-F0-9]{64})[ \t]+\*?(.+)", line)
        if not match:
            raise ValueError("配置包校验清单格式异常，请重新下载安装器。")
        digest, rel = match.groups()
        src, dst = child(pack, rel), child(out, rel)
        if not src.is_file() or sha(src) != digest.lower():
            raise ValueError("配置包内文件校验不通过：" + rel)
        if not dst.exists() or sha(dst) != digest.lower():
            copy(src, dst)
    copy(manifest, out / manifest.name)
    return out


def mark(case, state, phase):
    state["phase"] = phase
    save(case / "transaction.json", state)


def save_baseline(baseline_dir, baseline):
    save(baseline_dir / "baseline.json", baseline)


def account(api, uid_str):
    if str(api.user_id) != uid_str:
        raise RuntimeError("当前登录的 Steam 账号与备份记录不一致，请切回原 Steam 账号后重试。")


def load_or_migrate_baseline(base, uid, game, legacy_case, legacy_state):
    """Load the permanent pre-modpack baseline, migrating a legacy pre-baseline case if needed."""
    bdir = child(base, f"baseline-{uid}")
    bjson = bdir / "baseline.json"
    if bjson.is_file():
        data = json_file(bjson)
        if data["user_id"] != str(uid) or Path(data["game"]) != game:
            raise ValueError("初始备份对应的游戏目录或 Steam 账号不匹配。")
        return bdir, data

    # Seamlessly migrate an existing completed/interrupted legacy install so Option 3 still
    # restores the user's true pre-modpack initial state.
    if legacy_case is not None and legacy_state is not None and legacy_state["phase"] != "restored":
        before_file = legacy_case / "before.json"
        backup_dir = legacy_case / "backup"
        if before_file.is_file() and backup_dir.is_dir():
            bdir.mkdir(parents=True, exist_ok=True)
            files_dir = bdir / "files"
            if files_dir.exists():
                remove_tree(files_dir)
            shutil.copytree(backup_dir, files_dir, copy_function=shutil.copyfile)
            copy(before_file, bdir / "before.json")
            subs_file = legacy_case / "subscriptions-before.json"
            if subs_file.is_file():
                copy(subs_file, bdir / "subscriptions-before.json")
            last_manifest = json_file(legacy_case / "after.json") if (legacy_case / "after.json").is_file() else {}
            data = {
                "user_id": str(uid),
                "game": str(game),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "active": True,
                "ever_committed": bool(legacy_state.get("committing") or legacy_state["phase"] == "done"),
                "cfg": sorted(set(CFG) | set(legacy_state.get("cfg", []))),
                "original_subscriptions": list(legacy_state.get("original_subscriptions", [])),
                "touched": list(legacy_state.get("touched", [])),
                "launch_before": legacy_state.get("launch_before"),
                "launch_started": bool(legacy_state.get("launch_started") or legacy_state["phase"] == "done"),
                "last_installed_manifest": last_manifest,
            }
            save_baseline(bdir, data)
            return bdir, data
    return bdir, None


def restore_to_baseline(bdir, baseline, active_case, active_state, game, root, config, dll=None):
    original_subs = set(baseline["original_subscriptions"])
    if baseline.get("ever_committed"):
        require_idle()
        before = json_file(bdir / "before.json")
        known_installed = dict(baseline.get("last_installed_manifest") or {})
        if active_case is not None and (active_case / "after.json").is_file():
            known_installed.update(json_file(active_case / "after.json"))
        cfg = set(baseline["cfg"])
        rollback_path = bdir / "rollback-from.json"
        if not rollback_path.exists():
            current = inventory(game, cfg)
            saved = bdir / "changes-before-restore"
            for rel, value in current.items():
                if value not in (before.get(rel), known_installed.get(rel)):
                    saved.mkdir(exist_ok=True)
                    dest = child(saved, rel)
                    copy(child(game, rel), dest)
                    if sha(dest) != value:
                        raise IOError("恢复前另存您新增的文件时检测到外部改动：" + rel)
            save(rollback_path, current)
        print("恢复初始状态：正在清除整合包全部文件并还原原始模组与配置...", flush=True)
        reconcile(game, json_file(rollback_path), before, bdir / "files", cfg)
        remove_file(rollback_path, missing_ok=True)
        if (bdir / "changes-before-restore").exists():
            print("恢复初始状态：您在安装整合包后自行新增或改动的文件已另存至：" + str(bdir / "changes-before-restore"))

    if baseline.get("touched"):
        print("恢复初始状态：正在还原受影响的 Steam 工坊订阅...", flush=True)
        with connect(game, dll) as api:
            account(api, baseline["user_id"])
            for item in map(int, baseline["touched"]):
                api.set_subscribed(item, item in original_subs)
            now = api.subscribed()
            if any((int(item) in now) != (int(item) in original_subs) for item in baseline["touched"]):
                raise RuntimeError("部分 Steam 工坊订阅尚未恢复完成，请检查 Steam 网络后重新选择 3 重试。")

    if baseline.get("launch_started") or options(config) != baseline["launch_before"]:
        print("恢复初始状态：正在还原 Steam 启动项...", flush=True)
        write_launch(root, config, None, baseline["launch_before"])
        if options(config) != baseline["launch_before"]:
            raise RuntimeError("Steam 原始启动项尚未还原成功，请重新选择 3 重试。")

    baseline["active"] = False
    save_baseline(bdir, baseline)
    if active_case is not None and active_state is not None:
        mark(active_case, active_state, "restored")

    print("\n" + "=" * 60)
    print("恢复初始状态：已成功完成！")
    print("整合包全部文件已彻底清除，初次安装前的原有模组、配置、工坊订阅与启动项已全部还原。")
    print("=" * 60, flush=True)


def main():
    from clean_install import main as run
    return run()


if __name__ == "__main__":
    main()
