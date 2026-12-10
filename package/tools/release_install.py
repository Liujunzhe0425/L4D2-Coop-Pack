"""Default installer path: verify an isolated profile, then update only managed files."""
import json
import os
from pathlib import Path
import stat
import tempfile
import hashlib
import zipfile

import deploy_addons
import install_profiles
import managed_install
import transaction as t
from public_prepare import materialize
from steam_paths import find_game, steam_root

CONFIG = "tools/release-install.json"


def _profile(pack, plugins, host):
    document = t.json_file(t.child(pack, CONFIG))
    if document.get("strategy") != "managed-github-foundation-v1":
        raise ValueError("缺少正式发行安装模式。")
    prior = t.json_file(t.child(pack,"tools/prior-managed.json"))
    if prior.get("version") != 1:
        raise ValueError("缺少历史版本的已管文件摘要。")
    manifest = t.json_file(t.child(pack,"workshop.json"))
    seen = {}
    groups = manifest["collections"]
    for name, group in groups.items():
        if plugins and name != "plugin":
            continue
        for item in group["items"]:
            seen.setdefault(item["id"],dict(item,storage=group["storage"],group=name))
    items=sorted(seen.values(),key=lambda item:item["addonlist_order"] or 10**6)
    rules=manifest["required_load_order"]
    if rules and isinstance(rules[0],str):
        rules=[rules]
    pairs=[tuple(deploy_addons.entry_key(value.encode("ascii")) for value in pair) for pair in rules]
    was={key:set(checks) for key,checks in prior["files"].items()}
    return items,pairs,set(document["retired"]),was


def _shipped_sourcemod_gamedata(release):
    """Only the authenticated stock game-data members, not shipped plugin gamedata."""
    rows = [row for row in t.json_file(t.child(release, "host/frameworks.json"))
            if row["file"].startswith("host/frameworks/sourcemod-")]
    if len(rows) != 1:
        raise ValueError("Expected exactly one pinned SourceMod archive.")
    p = t.child(release, rows[0]["file"])
    if t.sha(p) != rows[0]["sha256"]:
        raise ValueError("Unexpected SourceMod archive digest.")
    with zipfile.ZipFile(p) as archive:
        return frozenset(entry.filename.casefold() for entry in archive.infolist()
                         if not entry.is_dir() and entry.filename.casefold().startswith("addons/sourcemod/gamedata/")
                         and entry.filename.casefold().endswith(".txt") and "/custom/" not in entry.filename.casefold())


def _audit_target(sandbox):
    # Explicit QA path is not a Steam registration and must never select an actual library.
    game = Path(sandbox).absolute()
    if (game.name.casefold() != "left4dead2"
            or any(part.casefold() in ("steam", "steamapps") for part in game.parts)
            or (game / ".coop-isolated-install-fixture").read_bytes() != b"L4D2-COOP-ISOLATED\n"):
        raise ValueError("隔离测试必须指定新建的 left4dead2 目录，且不能位于 Steam 游戏库。")
    return game


def run(pack, args):
    audit=bool(args.isolated_game)
    if audit:
        game=_audit_target(args.isolated_game)
        # In audit mode official assets may be read from the actual game, but it
        # is never a deployment target and Steam/account writes are not used.
        assets=find_game(steam_root(),args.game)
        root=game.parent
        state_dir=t.child(root,"installer-state")
    else:
        game=find_game(steam_root(),args.game)
        assets=game
        t.require_idle()
        key=hashlib.sha256(str(game).casefold().encode()).hexdigest()[:16]
        root=t.child(Path(os.environ["LOCALAPPDATA"]),"L4D2-Coop-Setup")
        state_dir=t.child(root,"managed-"+key)
    local_state=state_dir / "transactions"
    cache=t.child(root,"download-cache")
    root.mkdir(parents=True,exist_ok=True)
    state_dir.mkdir(exist_ok=True)
    cache.mkdir(exist_ok=True)
    items, priority, retired, prior=_profile(pack,args.plugins_only,not args.guest)
    records=install_profiles.load(pack,args.plugins_only,not args.guest)
    with t.exclusive(state_dir), tempfile.TemporaryDirectory(dir=state_dir,prefix="verify-") as temp:
        case=Path(temp)
        release=t.stage_release(pack,case)
        materialize(release,cache,plugins_only=args.plugins_only,host=not args.guest,game=assets)
        stage=t.build_stage(release,case,args.plugins_only,not args.guest)
        install_profiles.verify_stage(stage,records)
        if not audit:
            t.require_idle()
        runtime_gamedata=_shipped_sourcemod_gamedata(release) if not args.guest else frozenset()
        result=managed_install.install(game,stage,prior,items,priority,retired,local_state,args.confirm_reset,runtime_gamedata)
    print("Steam 启动选项、云文件和工坊订阅没有改动。", flush=True)
    switches=t.launch_options(None,not args.guest)
    print(f"第一次使用本整合包时，可在 Steam → 游戏属性 → 启动选项中保留自己的参数并添加：{switches}",flush=True)
    return result
