"""Deploy one exact release against the App 550 depot and account inventories."""
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import uuid
import time

import install_profiles
import stock_files as depot
import transaction as t
from steam_paths import atomic, find_game, options, remove_dir, remove_file, remove_tree, steam_root


def cloud_selected(name, factory):
    name = depot.relative(name).casefold()
    parts = name.split("/")
    # App 550 stores both binds and custom sprays in Steam Remote Storage. Accept
    # equivalent loose resource paths as well, including legacy left4dead2/ prefixes.
    return (factory or name.endswith((".cfg", ".rc", ".vdf", ".vpk", ".vmt", ".vtf", ".nut"))
            or parts[0] in depot.CONTENT_FOLDERS
            or (parts[0] in depot.ENGINE_FOLDERS and depot.mod_location(name)))


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Files:
    def __init__(self, root, game, uid, stock, objects):
        self.game = game
        self.stock = stock
        self.objects = objects
        apps = game.parent.parent.parent
        self.roots = {"game": game.parent,
                      "cloudcache": t.child(root, f"userdata/{uid & 0xffffffff}/550/remote")}
        for name in ("content", "downloads", "temp"):
            self.roots["workshop-" + name] = t.child(apps, f"workshop/{name}/550")
        self.guards = {name: (game.parent if name == "game" else root if name == "cloudcache" else apps)
                       for name in self.roots}
        self.cache = {}

    def path(self, key):
        scope, name = key.split("/", 1)
        anchor = self.roots[scope]
        # Recheck every component even when Steam removed the App 550 cache directory.
        base = self.guards[scope]
        return t.child(base, (anchor / name).relative_to(base))

    def hashes(self, path, algorithm):
        meta = path.stat()
        identity = (path, algorithm, meta.st_mtime_ns, meta.st_ctime_ns, meta.st_size, meta.st_ino)
        if identity not in self.cache:
            with path.open("rb") as stream:
                self.cache[identity] = hashlib.file_digest(stream, algorithm).hexdigest()
        return self.cache[identity]

    def scan(self, factory):
        files, seen = {}, set()
        seen_dirs, empty_dirs = set(), set()
        checked = 0
        next_status = time.monotonic() + 15
        for scope, folder in self.roots.items():
            if folder != self.guards[scope]:
                t.child(self.guards[scope], folder.relative_to(self.guards[scope]))
            def record_dir(path, empty):
                if path == folder:
                    return
                name = path.relative_to(folder).as_posix().casefold()
                if scope == "game" and name in self.stock.directories:
                    seen_dirs.add(name)
                elif empty:
                    included = (factory or (scope == "game" and depot.mod_location(name + "/placeholder"))
                                or (scope == "cloudcache" and cloud_selected(name + "/placeholder", False))
                                or scope.startswith("workshop-"))
                    if included:
                        empty_dirs.add(scope + "/" + name)

            for path in depot.regular_files(folder, record_dir):
                checked += 1
                if time.monotonic() >= next_status:
                    print(f"正在核对 {scope}：已检查 {checked:,} 个文件，其中已找到 {len(seen):,}/{len(self.stock):,} 项官方文件。", flush=True)
                    next_status = time.monotonic() + 15
                name = path.relative_to(folder).as_posix().casefold()
                if scope == "game":
                    if name in self.stock:
                        seen.add(name)
                        # L4D2 ships this model-sound cache and rewrites it during normal play.
                        # A factory reset restores its depot bytes; installs only require its presence.
                        if not factory and name == "left4dead2/modelsounds.cache":
                            continue
                        size, checksum = self.stock[name]
                        if path.stat().st_size == size and self.hashes(path, "sha1") == checksum:
                            continue
                    elif not (factory or depot.mod_location(name)):
                        continue
                elif scope == "cloudcache" and not cloud_selected(name, factory):
                    continue
                files[scope + "/" + name] = self.hashes(path, "sha256")
        return {"files": files, "missing": sorted(self.stock.keys() - seen), "empty_dirs": sorted(empty_dirs),
                "missing_dirs": sorted(self.stock.directories - seen_dirs) if factory else []}

    def blob(self, checksum):
        if not re.fullmatch("[a-f0-9]{64}", checksum):
            raise ValueError("备份摘要无效。")
        return self.objects / checksum

    def stash(self, source, checksum):
        blob = self.blob(checksum)
        if blob.is_file() and self.hashes(blob, "sha256") == checksum:
            return
        t.copy(source, blob)
        if self.hashes(blob, "sha256") != checksum:
            raise IOError("制作备份期间文件变化：" + str(source))

    def capture(self, api, current, factory, launch):
        out = dict(current)
        for key, checksum in current["files"].items():
            self.stash(self.path(key), checksum)
        cloud = {}
        for name in api.cloud_names():
            if cloud_selected(name, factory):
                data = api.cloud_read(name)
                checksum = digest(data)
                blob = self.blob(checksum)
                if not blob.exists() or self.hashes(blob, "sha256") != checksum:
                    atomic(blob, data)
                cloud[name] = checksum
        out.update(cloud=cloud, subscriptions=sorted(api.subscribed()), launch=launch, factory=factory)
        return out

    def clear(self, before, target):
        for key, old_hash in before["files"].items():
            path = self.path(key)
            if not path.exists():
                continue
            actual = self.hashes(path, "sha256")
            if actual != old_hash:
                # An interrupted Steam validation can already have restored this file.
                if key.startswith("game/") and key[5:] in self.stock and depot.valid(path, self.stock[key[5:]]):
                    continue
                raise RuntimeError("清理期间文件已被其他程序改动，请检查后重试：" + str(path))
            remove_file(path)
        # Restore any tampered official files unless the desired state overrides or omits them.
        damaged = set(before["missing"])
        damaged.update(key[5:] for key in before["files"] if key.startswith("game/") and key[5:] in self.stock)
        skip = set(target["missing"]) | {key[5:] for key in target["files"] if key.startswith("game/")}
        depot.repair(self.game.parent, self.stock, damaged - skip)
        for name in target["missing"]:
            if name not in self.stock:
                continue
            path = self.path("game/" + name)
            if path.exists():
                if not depot.valid(path, self.stock[name]):
                    raise RuntimeError("恢复时发现官方文件发生变化：" + name)
                remove_file(path)

    def write(self, target, sources):
        for key, checksum in target["files"].items():
            path = self.path(key)
            if path.is_file() and self.hashes(path, "sha256") == checksum:
                continue
            if path.exists() and not (key.startswith("game/") and key[5:] in self.stock and depot.valid(path, self.stock[key[5:]])):
                raise RuntimeError("目标文件在清空后被其他程序改写：" + key)
            source = sources[key] if sources is not None else self.blob(checksum)
            if self.hashes(source, "sha256") != checksum:
                raise IOError("目标文件来源校验失败：" + key)
            t.copy(source, path)

    def prune(self, factory, target):
        empty_dirs = set(target.get("empty_dirs", []))
        missing_dirs = set(target.get("missing_dirs", []))
        if factory:
            for name in self.stock.directories - missing_dirs:
                self.path("game/" + name).mkdir(parents=True, exist_ok=True)
        for key in empty_dirs:
            self.path(key).mkdir(parents=True, exist_ok=True)
        for scope, root in self.roots.items():
            if not root.exists():
                continue
            for parent, _, _ in os.walk(root, topdown=False):
                folder = Path(parent)
                if folder == root:
                    continue
                name = folder.relative_to(root).as_posix().casefold()
                if scope + "/" + name in empty_dirs:
                    continue
                if scope == "game":
                    if name in self.stock.directories and name not in missing_dirs:
                        continue
                    if not factory and not depot.mod_location(name + "/placeholder"):
                        continue
                elif scope == "cloudcache" and not cloud_selected(name + "/placeholder", factory):
                    continue
                path = self.path(scope + "/" + name)
                if not any(path.iterdir()):
                    remove_dir(path)


def snapshot_equal(actual, target):
    return (actual["files"] == target["files"]
            and all(actual.get(k, []) == target.get(k, []) for k in ("missing", "empty_dirs", "missing_dirs")))


def show_difference(actual, target, subscriptions, cloud, launch):
    changed = sorted(k for k in set(actual["files"]) | set(target["files"])
                     if actual["files"].get(k) != target["files"].get(k))
    missing = set(actual["missing"]) ^ set(target["missing"])
    directories = sum(len(set(actual.get(k, [])) ^ set(target.get(k, []))) for k in ("missing_dirs", "empty_dirs"))
    print(f"文件差异 {len(changed)} 项，目录差异 {directories} 项，官方文件缺失差异 {len(missing)} 项，"
          f"工坊订阅差异 {len(subscriptions ^ set(target['subscriptions']))} 项，"
          f"云配置差异 {len(cloud.keys() ^ target['cloud'].keys()) + sum(cloud[k] != target['cloud'][k] for k in cloud.keys() & target['cloud'].keys())} 项，"
          f"启动项{'相同' if launch == target['launch'] else '不同'}。", flush=True)
    for name in (changed + sorted(missing))[:8]:
        print("  " + name)


def cloud_state(api, factory):
    return {name: digest(api.cloud_read(name)) for name in api.cloud_names() if cloud_selected(name, factory)}


def exact(current, target, api, factory, launch):
    return (snapshot_equal(current, target) and api.subscribed() == set(target["subscriptions"])
            and cloud_state(api, factory) == target["cloud"] and launch == target["launch"])


def prepare(pack, work, shared, game, records, target, plugins, host):
    from public_prepare import materialize
    release = t.stage_release(pack, work)
    names, items = t.groups(release, plugins)
    if any(value[0] != "localized" for value in items.values()):
        raise ValueError("本版本仅支持正式封存的本地化模组，请重新取得最新版。")
    materialize(release, shared, plugins_only=plugins, host=host, game=game)
    stage = t.build_stage(release, work, plugins, host)
    install_profiles.verify_stage(stage, records)
    return {key: t.child(stage, key.removeprefix("game/left4dead2/")) for key in target["files"]}


def imported_baseline(fs, legacy_dir, legacy, immediate):
    original = dict(immediate)
    old = t.json_file(legacy_dir / "before.json")
    cfg = set(legacy["cfg"])
    files = dict(original["files"])
    prefix = "game/left4dead2/"
    for key in list(files):
        if key.startswith(prefix) and t.allowed(key[len(prefix):], cfg):
            del files[key]
    missing = set(original["missing"])
    for key in fs.stock:
        if key.startswith("left4dead2/") and t.allowed(key[len("left4dead2/"):], cfg):
            missing.add(key)
    for rel, checksum in old.items():
        path = t.child(legacy_dir / "files", rel)
        name = "left4dead2/" + rel.casefold()
        missing.discard(name)
        if name in fs.stock and depot.valid(path, fs.stock[name]):
            continue
        fs.stash(path, checksum)
        files["game/" + name] = checksum
    original.update(files=files, missing=sorted(missing), launch=legacy["launch_before"],
                    subscriptions=sorted(legacy["original_subscriptions"]))
    return original


def sync_account(api, target, fs, factory):
    subs = set(target["subscriptions"])
    current = api.subscribed()
    for item in sorted(current - subs):
        api.set_subscribed(item, False)
    for item in sorted(subs - current):
        api.set_subscribed(item, True)
    now = cloud_state(api, factory)
    for name in now.keys() - target["cloud"].keys():
        api.cloud_remove(name)
    for name, checksum in target["cloud"].items():
        if now.get(name) != checksum:
            data = fs.blob(checksum).read_bytes()
            if digest(data) != checksum:
                raise IOError("初始云备份校验失败：" + name)
            api.cloud_write(name, data)
    if api.subscribed() != subs or cloud_state(api, factory) != target["cloud"]:
        raise RuntimeError("Steam 订阅或云配置正在同步，请稍后重新运行同一选项。")


def safe_discard(path, parent):
    if path.exists():
        if path.parent.resolve() != parent.resolve() or not re.fullmatch(r"build-[0-9a-f]{32}", path.name):
            raise ValueError("临时构建目录超出范围。")
        # Reparse points can prevent cleanup but must never redirect removal.
        for _ in depot.regular_files(path):
            pass
        remove_tree(path)


def verified_steam_api(game, stock, base, args):
    """Obtain a depot-verified SDK stub, keeping Steam validation reversible even on first use."""
    official = t.child(game.parent, "bin/steam_api.dll")
    spec = stock["bin/steam_api.dll"]
    cached = t.child(base, f"api/{spec[1]}/steam_api.dll")
    pending_file = base / "steam-api-repair.json"
    if not pending_file.exists() and not depot.valid(cached, spec) and not depot.valid(official, spec):
        t.ask("官方 Steam 接口损坏或缺失。将备份并临时验证官方文件，取得可用接口后还原当前文件状态，再继续所选操作。输入 REPAIR 继续：",
              "REPAIR", args.confirm_reset or args.confirm_restore or args.confirm_vanilla)
        backup = t.child(base, "api-repair-" + uuid.uuid4().hex)
        backup.mkdir()
        seen, changed = set(), {}
        for path in depot.regular_files(game.parent):
            name = path.relative_to(game.parent).as_posix().casefold()
            if name in stock:
                seen.add(name)
                if not depot.valid(path, stock[name]):
                    checksum = t.sha(path)
                    saved = t.child(backup, name)
                    t.copy(path, saved)
                    if t.sha(saved) != checksum:
                        raise RuntimeError("Steam 接口修复准备期间有游戏文件变动：" + name)
                    changed[name] = checksum
        t.save(pending_file, {"backup": backup.name, "changed": changed,
                              "missing": sorted(stock.keys() - seen), "phase": "validate"})
    if pending_file.exists():
        record = t.json_file(pending_file)
        backup = t.child(base, record["backup"])
        if record["phase"] == "validate":
            if not depot.valid(official, spec):
                # A client may skip a modified user-configurable file unless it is absent.
                if official.is_file():
                    if t.sha(official) != record["changed"].get("bin/steam_api.dll"):
                        raise RuntimeError("备份完成后 Steam 接口被其他程序改动，请检查后重试。")
                    remove_file(official)
                depot.repair(game.parent, stock, {"bin/steam_api.dll"})
            t.copy(official, cached)
            if not depot.valid(cached, spec):
                raise RuntimeError("Steam 提供的接口仍与已安装 depot 不一致。")
            record["phase"] = "restore"
            t.save(pending_file, record)
        for name, checksum in record["changed"].items():
            path = t.child(game.parent, name)
            if path.is_file() and t.sha(path) == checksum:
                continue
            if path.exists() and not depot.valid(path, stock[name]):
                raise RuntimeError("Steam 验证期间检测到外部改动：" + name)
            saved = t.child(backup, name)
            if t.sha(saved) != checksum:
                raise IOError("Steam 接口修复前的备份损坏：" + name)
            t.copy(saved, path)
        for name in record["missing"]:
            path = t.child(game.parent, name)
            if path.exists():
                if not depot.valid(path, stock[name]):
                    raise RuntimeError("Steam 验证期间检测到额外写入：" + name)
                remove_file(path)
        remove_file(pending_file)
    if not depot.valid(cached, spec):
        if not depot.valid(official, spec):
            raise RuntimeError("无法取得与当前 Steam depot 匹配的官方接口。")
        t.copy(official, cached)
    if not depot.valid(cached, spec):
        raise RuntimeError("临时 Steam 接口签名不匹配。")
    return cached


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--pack", type=Path, required=False)
    cli.add_argument("--game", type=Path)
    cli.add_argument("--isolated-game", type=Path, help="Explicit marked test fixture outside Steam libraries")
    cli.add_argument("--snapshot", help="随 --restore 还原该账号的一次操作前快照")
    cli.add_argument("--plugins-only", action="store_true")
    cli.add_argument("--guest", action="store_true")
    group = cli.add_mutually_exclusive_group()
    for action in ("vanilla", "restore", "resume"):
        group.add_argument("--" + action, action="store_true")
    for flag in ("reset", "restore", "vanilla"):
        cli.add_argument("--confirm-" + flag, action="store_true")
    args = cli.parse_args()
    if args.snapshot and (not args.restore or not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}", args.snapshot)):
        cli.error("--snapshot 仅能与 --restore 配合，并须使用已保存的快照编号。")
    pack = (args.pack or Path(__file__).resolve().parent.parent).resolve(strict=True)
    if (pack / "tools/release-install.json").is_file() and not (args.restore or args.vanilla):
        from release_install import run
        run(pack,args)
        return
    if args.isolated_game:
        raise ValueError("Explicit isolated installation is unavailable with this configuration package.")
    root = steam_root()
    game = find_game(root, args.game)
    t.require_idle()
    if not t.running("steam.exe"):
        t.start_steam(root)
    stock = depot.catalog(root, game)
    key = hashlib.sha256(str(game).casefold().encode()).hexdigest()[:16]
    setup = t.child(Path(os.environ["LOCALAPPDATA"]).resolve(strict=True), "L4D2-Coop-Setup")
    setup.mkdir(exist_ok=True)
    base = t.child(setup, key)
    base.mkdir(exist_ok=True)
    shared = t.child(setup, "download-cache")
    with t.exclusive(base):
        dll = verified_steam_api(game, stock, base, args)
        def connect():
            return t.connect(game, dll)
        with connect() as api:
            uid = api.user_id
        config = t.child(root, f"userdata/{uid & 0xffffffff}/config/localconfig.vdf")
        if not config.is_file():
            raise RuntimeError("请先登录拥有该游戏的 Steam 账号。")
        legacy_pointer = base / f"latest-{uid}.json"
        t.check_pending_accounts(base, legacy_pointer)
        for p in base.glob("state-*.json"):
            if p.name != f"state-{uid}.json" and t.json_file(p)["phase"] != "done":
                raise RuntimeError("本游戏另一个 Steam 账号仍有未完成的清理，请切回该账号完成。")
        old_id = t.json_file(legacy_pointer) if legacy_pointer.exists() else None
        if old_id and not re.fullmatch("[0-9a-f]{32}", old_id):
            raise ValueError("旧安装记录索引无效。")
        old_case = t.child(base, old_id) if old_id else None
        old_state = t.json_file(old_case / "transaction.json") if old_case else None
        fs = Files(root, game, uid, stock, t.child(base, f"objects-{uid}"))
        baseline_path = base / f"initial-{uid}.json"
        journal = base / f"state-{uid}.json"
        history = base / f"history-{uid}"
        state = t.json_file(journal) if journal.exists() else None
        previous = state if state and state["phase"] != "done" else None
        mode = "restore" if args.restore else "vanilla" if args.vanilla else "install"
        release = t.sha(pack / "SHA256SUMS.txt")
        identity = [mode, args.plugins_only if mode == "install" else False,
                    not args.guest if mode == "install" else False, release if mode == "install" else ""]
        if args.snapshot:
            baseline_path = t.child(base, f"history-{uid}/{args.snapshot}.json")
            if not baseline_path.is_file():
                raise ValueError("当前账号没有指定的快照。")
            identity.append(args.snapshot)
        resume = previous and previous["identity"] == identity
        if mode == "restore" and not baseline_path.is_file():
            bdir, legacy = t.load_or_migrate_baseline(base, uid, game, old_case, old_state)
            if legacy and legacy.get("active"):
                t.ask("输入 RESTORE 恢复首次安装前的备份：", "RESTORE", args.confirm_restore)
                t.restore_to_baseline(bdir, legacy, old_case, old_state, game, root, config, dll)
            else:
                print("当前账号没有首次安装前的备份。")
            return
        build = t.child(base, "build-" + uuid.uuid4().hex)
        sources = None
        try:
            if mode == "install":
                records = install_profiles.load(pack, args.plugins_only, not args.guest)
                target = install_profiles.target(records, stock, not args.guest)
            elif mode == "vanilla":
                target = {"files": {}, "missing": [], "cloud": {}, "subscriptions": [], "launch": None}
            else:
                target = t.json_file(baseline_path)
            factory = mode == "vanilla" or (mode == "restore" and target.get("factory", False))
            print("正在核对游戏实际文件、已安装 depot、当前账号的配置与订阅。首次读取可能需要几分钟。", flush=True)
            current = fs.scan(factory)
            launch = options(config)
            with connect() as api:
                t.account(api, str(uid))
                if exact(current, target, api, factory, launch):
                    if previous:
                        previous["phase"] = "done"
                        t.save(journal, previous)
                    if mode == "install":
                        print("游戏已是最新版本。所选方案的本地文件、配置、订阅及启动项全部核对通过。")
                    else:
                        print("当前状态已与所选恢复目标一致。")
                    return
                show_difference(current, target, api.subscribed(), cloud_state(api, factory), launch)
                if not resume:
                    print(f"目标目录 {game.parent}\n备份目录 {history}", flush=True)
                    if mode == "vanilla":
                        t.ask("将备份并清空所有非原版文件（含存档、截图、个人配置）、App 550 云文件、订阅和启动项。输入 VANILLA 继续：",
                              "VANILLA", args.confirm_vanilla)
                    elif mode == "restore":
                        t.ask("将还原所选备份的文件、订阅、云配置及启动项。输入 RESTORE 继续：", "RESTORE", args.confirm_restore)
                    else:
                        t.ask("将备份并清空现有模组、相关配置与工坊订阅，再从零安装所选正式版。输入 RESET 继续：", "RESET", args.confirm_reset)
            if mode == "install":
                shared.mkdir(exist_ok=True)
                build.mkdir()
                sources = prepare(pack, build, shared, game, records, target, args.plugins_only, not args.guest)
                # The user may have changed files while we fetched or generated resources.
                # Re-read the inventory; unchanged files reuse this run's digest cache.
                t.require_idle()
                current = fs.scan(factory)
                launch = options(config)
            with connect() as api:
                t.account(api, str(uid))
                if mode == "install" and exact(current, target, api, factory, launch):
                    if previous:
                        previous["phase"] = "done"
                        t.save(journal, previous)
                    print("游戏已是最新版本。准备资源期间本机已与目标对齐。")
                    return
                if resume:
                    state = previous
                else:
                    t.require_idle()
                    before = fs.capture(api, current, factory, launch)
                    history.mkdir(exist_ok=True)
                    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
                    t.save(history / (stamp + ".json"), before)
                    if not baseline_path.exists():
                        bdir, legacy = t.load_or_migrate_baseline(base, uid, game, old_case, old_state)
                        original = imported_baseline(fs, bdir, legacy, before) if legacy and legacy.get("active") else before
                        t.save(baseline_path, original)
                    elif mode == "vanilla":
                        # Option 4 can touch more paths than installation. Preserve the additional
                        # originals so option 3 can also recover saves, screenshots and cloud files.
                        original = t.json_file(baseline_path)
                        if not original.get("factory"):
                            for key, value in before["files"].items():
                                scope, rel = key.split("/", 1)
                                if ((scope == "game" and (rel == "left4dead2/modelsounds.cache" or (rel not in stock and not depot.mod_location(rel))))
                                      or (scope == "cloudcache" and not cloud_selected(rel, False))):
                                    original["files"][key] = value
                            original["cloud"].update({k: v for k, v in before["cloud"].items() if not cloud_selected(k, False)})
                            extra_empty = {key for key in before["empty_dirs"]
                                           if key.startswith("game/") and not depot.mod_location(key[5:] + "/placeholder")}
                            original["empty_dirs"] = sorted(set(original.get("empty_dirs", [])) | extra_empty)
                            original["missing_dirs"] = before["missing_dirs"]
                            original["factory"] = True
                            t.save(baseline_path, original)
                    state = {"identity": identity, "snapshot": stamp, "phase": "account", "uid": uid}
                    t.save(journal, state)
                before = t.json_file(t.child(history, state["snapshot"] + ".json"))
                if state["phase"] == "account":
                    if mode != "restore":
                        sync_account(api, target, fs, factory)
                    state["phase"] = "clear"
                    t.save(journal, state)
            if state["phase"] == "clear":
                t.require_idle()
                fs.clear(before, target)
                state["phase"] = "deploy"
                t.save(journal, state)
            if state["phase"] == "deploy":
                t.require_idle()
                fs.write(target, sources)
                fs.prune(factory, target)
                state["phase"] = "launch"
                t.save(journal, state)
            t.write_launch(root, config, None, target["launch"])
            with connect() as api:
                t.account(api, str(uid))
                if mode == "restore":
                    sync_account(api, target, fs, factory)
                actual = fs.scan(factory)
                if not exact(actual, target, api, factory, options(config)):
                    show_difference(actual, target, api.subscribed(), cloud_state(api, factory), options(config))
                    # A concurrent change needs a fresh snapshot and confirmation on retry.
                    state["phase"] = "done"
                    t.save(journal, state)
                    raise RuntimeError("最终复核仍有差异，请关闭占用后重试。")
            if mode == "install":
                t.deploy(build / "release", game, "verify", args.plugins_only, not args.guest)
            state["phase"] = "done"
            t.save(journal, state)
            if old_case and old_state and old_state.get("phase") not in ("done", "restored", "superseded"):
                t.mark(old_case, old_state, "superseded")
            print(f"核对完成。{ {'install':'最新正式版安装成功','vanilla':'已恢复纯净原版','restore':'已恢复所选备份'}[mode]}。")
            print(f"本轮操作前的快照 {history / (state['snapshot'] + '.json')}")
        finally:
            safe_discard(build, base)
