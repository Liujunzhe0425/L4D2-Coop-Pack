"""Release deployment manifests. Build from fully materialized package files before sealing SHA256SUMS.

    py -B tools/install_profiles.py --pack PATH_TO_MATERIALIZED_PACKAGE --output PATH_TO_INSTALL_PROFILES_JSON
"""
import argparse
import hashlib
from pathlib import Path
import re
import tempfile

import stock_files as depot
import transaction as t


FILENAME = "install-profiles.json"
PROFILES = {"FullHost": (False, True), "FullGuest": (False, False),
            "PluginsHost": (True, True), "PluginsGuest": (True, False)}


def profile_name(plugins, host):
    return ("Plugins" if plugins else "Full") + ("Host" if host else "Guest")


def stage_files(stage):
    records = {}
    for source in depot.regular_files(stage):
        name = source.relative_to(stage).as_posix().casefold()
        if name == "gameinfo.txt":
            continue
        if name in records:
            raise ValueError("构建目录包含同名文件：" + name)
        sha1, sha256 = hashlib.sha1(), hashlib.sha256()
        size = 0
        with source.open("rb") as stream:
            for data in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(data)
                sha1.update(data)
                sha256.update(data)
        records[name] = [size, sha1.hexdigest(), sha256.hexdigest()]
    if "addonlist.txt" not in records:
        raise ValueError("方案构建目录缺少 addonlist.txt。")
    return dict(sorted(records.items()))


def load(pack, plugins, host):
    document = t.json_file(pack / "tools" / FILENAME)
    if document.get("version") != 1 or set(document.get("profiles", {})) != set(PROFILES):
        raise ValueError("正式发布件缺少有效的安装方案清单。")
    records = document["profiles"][profile_name(plugins, host)]
    if not isinstance(records, dict) or "addonlist.txt" not in records:
        raise ValueError("安装方案清单缺少加载顺序文件。")
    for name, row in records.items():
        if (name != depot.relative(name).casefold() or name == "gameinfo.txt"
                or not isinstance(row, list) or len(row) != 3 or type(row[0]) is not int or row[0] < 0
                or not isinstance(row[1], str) or not re.fullmatch("[0-9a-f]{40}", row[1])
                or not isinstance(row[2], str) or not re.fullmatch("[0-9a-f]{64}", row[2])):
            raise ValueError("安装方案中的文件路径或摘要无效：" + name)
    return records


def target(records, stock, host):
    # Files.scan records deviations from this player's installed depot. A release file
    # that equals its official counterpart is already represented by the depot inventory.
    files = {}
    for name, (size, sha1, sha256) in records.items():
        relative = "left4dead2/" + name
        if stock.get(relative) != (size, sha1):
            files["game/" + relative] = sha256
    return {"files": files, "missing": [], "launch": t.launch_options(None, host),
            "cloud": {}, "subscriptions": []}


def verify_stage(stage, expected):
    actual = stage_files(stage)
    if actual != expected:
        changed = sorted(key for key in set(actual) | set(expected) if actual.get(key) != expected.get(key))
        raise ValueError(f"准备好的方案与正式发布清单不一致（{len(changed)} 项）：" + "、".join(changed[:8]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True, help="已实体化本地模组和房主框架的发布件目录")
    parser.add_argument("--output", type=Path, required=True, help="待封包配置目录中的 tools/install-profiles.json")
    for profile in PROFILES:
        parser.add_argument("--" + re.sub(r"(?<!^)([A-Z])", r"-\1", profile).lower() + "-stage",
                            type=Path, dest=profile, help="复用刚通过验收的该方案 stage 目录")
    args = parser.parse_args()
    pack = args.pack.resolve(strict=True)
    profiles = {}
    for name, (plugins, host) in PROFILES.items():
        stage = getattr(args, name)
        if stage is not None:
            stage = stage.resolve(strict=True)
            t.deploy(pack, stage, "verify", plugins, host)
            profiles[name] = stage_files(stage)
        else:
            with tempfile.TemporaryDirectory(prefix="l4d2-profile-") as temp:
                stage = t.build_stage(pack, Path(temp), plugins, host)
                profiles[name] = stage_files(stage)
        print(f"{name}: {len(profiles[name])} 个部署文件", flush=True)
    t.save(args.output.resolve(), {"version": 1, "profiles": profiles})


if __name__ == "__main__":
    main()
