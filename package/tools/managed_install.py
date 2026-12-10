"""Install one verified profile without resetting the player's game or Steam account."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import re
import stat
import tempfile
import uuid

import deploy_addons as deploy
import transaction as tx
from steam_paths import remove_file

MISC = {"addonlist.txt", "cfg/autoexec.cfg", "cfg/config.cfg"}
TEXT_CONFIG = {".cfg", ".txt", ".tbl", ".ini", ".json", ".vdf", ".kv", ".rc"}
PENDING = "managed-pending.json"
ID = re.compile(r"[1-9][0-9]{0,19}")
HASH = re.compile(r"[a-f0-9]{64}")
WIN_RESERVED = re.compile(r"(?i)(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)")


@dataclass(frozen=True)
class Edit:
    name: str
    before: str | None
    after: str | None


def _rel(name):
    parts = name.split("/")
    if (not parts or any(not x or x in (".", "..") or x.endswith((" ", "."))
                         or WIN_RESERVED.match(x) or any(ord(ch) < 32 or ch in '\\:<>|?*"' for ch in x)
                         for x in parts)
            or (name != "addonlist.txt" and (parts[0] not in ("addons", "cfg", "ems") or len(parts) < 2))):
        raise ValueError("Invalid managed path: " + name)
    return name


def _stat(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Symbolic links and directory junctions are not allowed: " + str(path))
    return info


def _root(path, required=True):
    absolute = Path(os.path.abspath(path))
    for part in reversed((absolute, *absolute.parents)):
        info = _stat(part)
        if info is not None and not stat.S_ISDIR(info.st_mode):
            raise ValueError("Expected a directory: " + str(part))
    if required and _stat(absolute) is None:
        raise FileNotFoundError(str(absolute))
    return absolute


def _path(root, name):
    current = root
    parts = _rel(name).split("/")
    for i, item in enumerate(parts):
        current /= item
        info = _stat(current)
        if info is not None and not (stat.S_ISREG(info.st_mode) if i == len(parts) - 1 else stat.S_ISDIR(info.st_mode)):
            raise ValueError("Unexpected path type: " + str(current))
    return current


def _sha(root, name):
    path = _path(root, name)
    return tx.sha(path) if path.is_file() else None


def _bytes(root, name):
    path = _path(root, name)
    return path.read_bytes() if path.is_file() else None


def _walk(stage):
    result = {}
    def visit(base):
        for path in base.iterdir():
            info = _stat(path)
            if stat.S_ISDIR(info.st_mode):
                visit(path)
            elif stat.S_ISREG(info.st_mode):
                relative = path.relative_to(stage).as_posix()
                if relative.casefold() == "gameinfo.txt":
                    continue
                name = _rel(relative.casefold())
                if name in result:
                    raise ValueError("Multiple staged files share a Windows path: " + name)
                result[name] = path
            else:
                raise ValueError("Unexpected file type in verified profile: " + str(path))
    visit(stage)
    if "addonlist.txt" not in result:
        raise ValueError("Verified stage has no addonlist.txt.")
    return result


def _prior(records):
    out = {}
    for name, checksums in records.items():
        # Accept either a normal stage path or the older Files.scan path.
        name = _rel(name.casefold().removeprefix("game/left4dead2/"))
        if isinstance(checksums, str) or any(not HASH.fullmatch(h) for h in checksums):
            raise ValueError("Invalid previous release digest for " + name)
        out.setdefault(name, set()).update(checksums)
    return out


def _merge_list(original, defaults, profile_items, priority, retire, warn):
    if original is None or original == defaults:
        return defaults
    original_rows = deploy.read_entries(original)
    normalized = []
    for item in profile_items:
        if item["storage"] != "localized" or not ID.fullmatch(item["id"]):
            raise ValueError("Invalid localized Workshop item.")
        if item.get("format") == "subscription_only_zip":
            continue
        local, workshop = deploy.item_keys(item)
        prior = original_rows.get(local, ())
        if len(prior) > 1:
            warn("Duplicate pack add-on rows were consolidated: " + local.decode("ascii"))
        # Keep an existing user switch (also if an old malformed list repeated it).
        normalized.append(dict(item, default_enabled=prior[-1] if prior else item["default_enabled"]))
        if 1 in original_rows.get(workshop, ()):
            warn("An enabled Steam Workshop copy was left untouched: " + workshop.decode("ascii"))
    lines = original.splitlines(keepends=True)
    owned = {deploy.installed_key(item) for item in normalized}
    managed = owned | retire
    end = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == b"}"), None)
    if end is None or not any(line.strip() == b"{" for line in lines[:end]):
        raise ValueError("Cannot merge malformed addonlist.txt; no game files changed.")
    keep, at = [], None
    for index, line in enumerate(lines):
        match = deploy.ROW.fullmatch(line.strip())
        if match and deploy.entry_key(match[1]) in managed:
            if at is None:
                at = len(keep)
            continue
        if index == end and at is None:
            at = len(keep)
        keep.append(line)
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    rows = [b'\t"' + deploy.installed_key(item) + b'"\t\t"' + str(int(item["default_enabled"])).encode("ascii") + b'"' + newline
            for item in normalized]
    merged = b"".join(keep[:at] + rows + keep[at:])
    # Never reposition an unrelated entry.
    return deploy.enforce_load_order(merged, [pair for pair in priority if set(pair) <= owned], repair=True)


def _shared(name):
    if name in ("cfg/server.cfg", "cfg/listenserver.cfg"):
        return True
    if name.startswith("addons/"):
        return name.startswith(("addons/sourcemod/configs/", "addons/sourcemod/data/"))
    return name.startswith(("cfg/", "ems/")) and Path(name).suffix in TEXT_CONFIG


def _write(game, edit, source):
    target = _path(game, edit.name)
    def guard():
        if _sha(game, edit.name) != edit.before:
            raise RuntimeError("A game file changed during installation: " + edit.name)
    guard()
    if source is None:
        remove_file(target)
    else:
        if tx.sha(source) != edit.after:
            raise IOError("Prepared file changed: " + edit.name)
        tx.copy(source, target, guard)
    if _sha(game, edit.name) != edit.after:
        raise IOError("Installed file did not verify: " + edit.name)


def _rollback(game, backup, edits):
    problems = []
    for edit in reversed(edits):
        try:
            actual = _sha(game, edit.name)
            if actual == edit.before:
                continue
            if actual != edit.after:
                raise RuntimeError("File was independently changed.")
            source = _path(backup, edit.name) if edit.before else None
            _write(game, Edit(edit.name, edit.after, edit.before), source)
        except (OSError, ValueError, RuntimeError) as exc:
            problems.append(f"{edit.name}: {exc}")
    if problems:
        raise RuntimeError("Could not safely restore some files, backup retained: " + "; ".join(problems))


def _recover(game, state_dir):
    pending = state_dir / PENDING
    meta = _stat(pending)
    if meta is None:
        return
    if not stat.S_ISREG(meta.st_mode):
        raise ValueError("Invalid managed-install journal.")
    plan = json.loads(pending.read_text("utf-8"))
    if plan["game"] != os.path.normcase(str(game)) or not re.fullmatch(r"managed-[a-f0-9]{32}", plan["backup"]):
        raise ValueError("A pending managed install is not associated with this exact game path.")
    edits = []
    for row in plan["edits"]:
        edit = Edit(**row)
        _rel(edit.name)
        if edit.name == "cfg/config.cfg" or edit.name.startswith("addons/workshop/"):
            raise ValueError("The journal includes a protected personal path.")
        if any(x is not None and not HASH.fullmatch(x) for x in (edit.before, edit.after)):
            raise ValueError("A pending install contains an invalid digest.")
        edits.append(edit)
    _rollback(game, _root(state_dir / plan["backup"]), edits)
    remove_file(pending)


def install(game: Path, stage: Path, prior_records: dict[str, set[str]], profile_items: list[dict],
            priority: list[tuple[bytes, bytes]], retired_ids: set[str], state_dir: Path, confirmed: bool,
            runtime_gamedata: frozenset[str] = frozenset()):
    """Apply a verified stage. The caller owns Steam, idle checks and an exclusive lock."""
    game, stage, state_dir = _root(game), _root(stage), _root(state_dir, False)
    if (game.is_relative_to(stage) or stage.is_relative_to(game)
            or game.is_relative_to(state_dir) or state_dir.is_relative_to(game)
            or state_dir.is_relative_to(stage)):
        raise ValueError("The game, verified stage and backup must have independent locations.")
    if _stat(state_dir) is not None:
        _recover(game, state_dir)
    old = _prior(prior_records)
    staged = _walk(stage)
    for wid in retired_ids:
        if not ID.fullmatch(wid):
            raise ValueError("Invalid retired Workshop ID.")
    wanted = [item for item in profile_items if item.get("format") != "subscription_only_zip"]
    ids = set()
    for item in wanted:
        ident = item["id"]
        if item["storage"] != "localized" or not ID.fullmatch(ident) or ident in ids:
            raise ValueError("Invalid or duplicate localized Workshop ID.")
        ids.add(ident)
        vp = staged.get(f"addons/local_{ident}.vpk")
        if vp is None or tx.sha(vp) != item["installed_sha256"]:
            raise ValueError("Missing or invalid signed staged Workshop item " + ident)
    warnings = []
    def warn(message):
        warnings.append(message)
        print("安装提示：" + message, flush=True)
    changed, sources = {}, {}
    retired_rows = set()
    with tempfile.TemporaryDirectory(prefix="l4d2-managed-stage-") as tmp:
        work = Path(tmp)
        def digest_data(name, data):
            target = _path(work, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return target
        def schedule(name, before, source):
            after = tx.sha(source) if source is not None else None
            if after != before:
                changed[name] = Edit(name, before, after)
                sources[name] = source

        for name in sorted(set(old) - set(staged)):
            if name in MISC or name.startswith("addons/workshop/"):
                continue
            current = _sha(game, name)
            if current is not None and current in old[name]:
                schedule(name, current, None)
            elif current is not None:
                warn("Preserved a modified obsolete file: " + name)
            if (match := re.fullmatch(r"addons/(local_[0-9]+\.vpk)", name)) and (current is None or name in changed):
                retired_rows.add(match[1].encode("ascii"))
        for wid in retired_ids - ids:
            obsolete = f"addons/local_{wid}.vpk"
            if _sha(game, obsolete) is None or obsolete in changed:
                retired_rows.add(f"local_{wid}.vpk".encode("ascii"))
            elif obsolete not in old:
                warn("Preserved an unrecognized file at an obsolete add-on path: " + obsolete)
        runtime_preserved = 0
        for name, source in staged.items():
            if name in MISC or name.startswith("addons/workshop/"):
                continue
            current, expected = _sha(game, name), tx.sha(source)
            if current == expected:
                continue
            if current is not None and current not in old.get(name, ()):
                # SourceMod itself rewrites its own shipped gamedata on startup.
                # Only allow its exact authenticated member list when the staged
                # distribution bytes match a known previous release.
                if name in runtime_gamedata and expected in old.get(name, ()):
                    runtime_preserved += 1
                    continue
                if _shared(name):
                    warn("Preserved a customized config instead of replacing it: " + name)
                    continue
                raise ValueError("Unrecognized contents at a managed file path; no game files changed: " + name)
            schedule(name, current, source)
        if runtime_preserved:
            warn(f"Preserved {runtime_preserved} existing SourceMod runtime gamedata files; the framework version is unchanged.")

        addon = "addonlist.txt"
        original_addons = _bytes(game, addon)
        before_addons = hashlib.sha256(original_addons).hexdigest() if original_addons is not None else None
        schedule(addon, before_addons,
                 digest_data(addon, _merge_list(original_addons, staged[addon].read_bytes(),
                                               wanted, priority, retired_rows, warn)))
        startup = "cfg/autoexec.cfg"
        if startup in staged:
            original = _bytes(game, startup)
            source = digest_data(startup, original or b"")
            # Same pure merge behavior that the clean-stage builder uses; apply it to scratch only.
            deploy.sync_startup(work, "cfg/l4d2_workshop_visuals.cfg" in staged, False)
            before_startup = hashlib.sha256(original).hexdigest() if original is not None else None
            schedule(startup, before_startup, source)

        if not changed:
            print("安装：整合包管理文件已是所选版本，个人内容未更改。", flush=True)
            return {"changed": 0, "warnings": warnings, "backup": None}
        tx.ask(f"仅更新整合包管理文件（{len(changed)} 项），保留个人模组与 Steam 云。输入 RESET 继续：",
               "RESET", confirmed)
        state_dir.mkdir(parents=True, exist_ok=True)
        _root(state_dir)
        backup = state_dir / ("managed-" + uuid.uuid4().hex)
        backup.mkdir()
        edits = list(changed.values())
        for edit in edits:
            if _sha(game, edit.name) != edit.before:
                raise RuntimeError("A game file changed before its backup: " + edit.name)
            if edit.before is not None:
                dst = _path(backup, edit.name)
                tx.copy(_path(game, edit.name), dst)
                if tx.sha(dst) != edit.before:
                    raise IOError("Game backup checksum mismatch: " + edit.name)
        plan = {"game": os.path.normcase(str(game)), "backup": backup.name,
                "edits": [vars(edit) for edit in edits]}
        tx.save(backup / "manifest.json", plan)
        pending = state_dir / PENDING
        tx.save(pending, plan)
        attempted = []
        try:
            for edit in edits:
                attempted.append(edit)
                _write(game, edit, sources[edit.name])
            for edit in edits:
                if _sha(game, edit.name) != edit.after:
                    raise IOError("A game file changed during final verification: " + edit.name)
        except BaseException:
            _rollback(game, backup, attempted)
            remove_file(pending)
            raise
        remove_file(pending)
        print(f"安装：核对通过，已更新 {len(edits)} 项整合包管理文件。更新前备份：{backup}", flush=True)
        return {"changed": len(edits), "warnings": warnings, "backup": backup}

