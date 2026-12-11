"""Fetch verified archived mod bundle and host framework components from GitHub."""
from pathlib import Path
import tempfile
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

from steam_paths import atomic, create_temp, remove_file, replace_ready

FRAMEWORK_MIRRORS = {
    "568ad163a8bd48d9451193fb87aae4c790870bc1102f427e693635f5bea2c1a4":
        "https://mms.alliedmods.net/mmsdrop/1.12/mmsource-1.12.0-git1225-windows.zip",
    "564a50bca4cee553284ba63adfb9fc4049cb3acbc813b94c753e97da4b9a5309":
        "https://sm.alliedmods.net/smdrop/1.12/sourcemod-1.12.0-git7246-windows.zip",
}


def checksum_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checksum_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _download_resumable(part: Path, url: str, label: str):
    """Stream a large Release asset with HTTP Range resume and readable progress."""
    headers = {"User-Agent": "L4D2-Coop-Pack-Installer"}
    offset = part.stat().st_size if part.is_file() else 0
    if offset > 0:
        headers["Range"] = f"bytes={offset}-"
    req = urllib.request.Request(url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=90)
    except urllib.error.HTTPError as err:
        if err.code == 416 and offset > 0:
            remove_file(part, missing_ok=True)
            offset = 0
            req = urllib.request.Request(url, headers={"User-Agent": "L4D2-Coop-Pack-Installer"})
            resp = urllib.request.urlopen(req, timeout=90)
        else:
            raise
    with resp as src:
        status = getattr(src, "status", 200)
        mode = "ab" if (status == 206 and offset > 0) else "wb"
        written = offset if mode == "ab" else 0
        clen = src.headers.get("Content-Length")
        total = (written + int(clen)) if (clen and clen.isdigit()) else None
        if mode == "ab" and written > 0:
            print(f"安装：检测到未下完的 {label}，正从 {written / 1048576:.1f} MB 处继续下载...", flush=True)
        elif total:
            print(f"安装：开始下载 {label}（共 {total / 1048576:.1f} MB）...", flush=True)
        last_log = 0.0
        with part.open(mode) as dst:
            while True:
                chunk = src.read(256 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
                written += len(chunk)
                now = time.monotonic()
                if total and now - last_log >= 1.5:
                    pct = min(100, int(written * 100 / total))
                    print(f"安装：正在下载 {label}  {written / 1048576:.1f} / {total / 1048576:.1f} MB ({pct}%)", flush=True)
                    last_log = now
        if total and written != total:
            raise ConnectionError(f"下载不完整（已收到 {written}/{total} 字节）")
        if total:
            print(f"安装：{label} 下载完成（{total / 1048576:.1f} MB），正在校验...", flush=True)


def fetch(cache: Path, url: str, expected: str, *, label: str = "", resumable: bool = False, local_filename: str = "") -> Path:
    name = label or cache.name
    if cache.is_file() and checksum_file(cache) == expected:
        return cache
    # Reuse a verified copy placed next to the installer if the user downloaded it manually.
    installer_dir = os.environ.get("L4D_INSTALLER_DIR")
    if local_filename and installer_dir:
        candidate = Path(installer_dir) / local_filename
        if candidate.is_file() and checksum_file(candidate) == expected:
            print(f"安装：已在脚本同目录找到已校验的 {local_filename}，直接复用。", flush=True)
            cache.parent.mkdir(parents=True, exist_ok=True)
            tmp, fd = create_temp(cache.parent)
            os.close(fd)
            try:
                shutil.copyfile(candidate, tmp)
                replace_ready(tmp, cache)
            finally:
                remove_file(tmp, missing_ok=True)
            return cache
    if not url.startswith(("https://", "http://127.0.0.1:", "http://localhost:")):
        raise ValueError("仅允许使用安全的 HTTPS 地址下载组件。")
    cache.parent.mkdir(parents=True, exist_ok=True)
    mirror = FRAMEWORK_MIRRORS.get(expected)

    if resumable:
        part = cache.with_name(cache.name + ".part")
        for attempt in range(4):
            try:
                _download_resumable(part, url, name)
                break
            except (OSError, http.client.HTTPException) as error:
                if isinstance(error, urllib.error.HTTPError) and error.code not in (408, 416, 429, 500, 502, 503, 504):
                    raise RuntimeError(
                        f"安装：无法从服务器获取 {name}（HTTP {error.code}），请检查网络或重新下载最新安装器。"
                    ) from error
                if attempt == 3:
                    raise RuntimeError(
                        f"安装：下载 {name} 失败，请检查网络连接（访问 GitHub 较慢时请开启加速或代理），"
                        "网络恢复后重新双击安装器选择 1 或 2 即可自动从断点继续。"
                    ) from error
                time.sleep(2 ** attempt)
        if checksum_file(part) != expected:
            remove_file(part, missing_ok=True)
            raise ValueError(
                f"安装：{name} 校验不通过（文件可能传输损坏），已清理坏文件，请重新运行安装器选择 1 或 2 自动重下。"
            )
        replace_ready(part, cache)
        return cache

    temp, fd = create_temp(cache.parent)
    os.close(fd)
    try:
        for attempt in range(4):
            try:
                if mirror and attempt in (1, 3):
                    subprocess.run(
                        [
                            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; "
                            "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; "
                            "Invoke-WebRequest -UseBasicParsing -Uri $env:L4D2_FETCH_URL -OutFile $env:L4D2_FETCH_OUTPUT -TimeoutSec 90",
                        ],
                        env={**os.environ, "L4D2_FETCH_URL": mirror, "L4D2_FETCH_OUTPUT": str(temp)},
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        check=True,
                        timeout=110,
                    )
                    break
                req = urllib.request.Request(url, headers={"User-Agent": "L4D2-Coop-Pack-Installer"})
                with urllib.request.urlopen(req, timeout=90) as src, temp.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                    size = src.headers.get("Content-Length")
                    if size and size.isdigit() and dst.tell() != int(size):
                        raise ConnectionError("下载不完整")
                break
            except (OSError, http.client.HTTPException, subprocess.SubprocessError) as error:
                if not mirror and isinstance(error, urllib.error.HTTPError) and error.code not in (408, 429, 500, 502, 503, 504):
                    raise RuntimeError(
                        f"安装：下载组件 {name} 失败（HTTP {error.code}），请检查网络后重试。"
                    ) from error
                if attempt == 3:
                    raise RuntimeError(
                        f"安装：下载组件 {name} 失败，请检查网络连接（访问 GitHub 较慢时请开启加速或代理），"
                        "网络恢复后重新双击安装器选择 1 或 2 即可自动继续。"
                    ) from error
                time.sleep(2 ** attempt)
        if checksum_file(temp) != expected:
            raise ValueError(
                f"安装：下载的组件 {name} 校验不通过，请检查网络后重新双击安装器选择 1 或 2 重试。"
            )
        replace_ready(temp, cache)
    finally:
        remove_file(temp, missing_ok=True)
    return cache


def localized_mods(pack: Path, cache: Path, items: dict, meta: dict, game: Path, *,
                   plugins_only: bool = False, arm_fallback_sha256: str = "", overlays: bool = False):
    import native_resource
    if overlays:
        import release_resources
    if game is None:
        raise ValueError("未指定 App 550 游戏目录。")
    bundle = fetch(cache / meta["sha256"], meta["url"], meta["sha256"],
                   label="GitHub 本地模组封存包（L4D2-Mods-Bundle.zip）", resumable=True,
                   local_filename=meta.get("offline_name",meta["asset"]))
    pack_root = pack.resolve()
    print(f"安装：正在解包并校验 {len(items)} 个锁定版本本地模组...", flush=True)
    with zipfile.ZipFile(bundle) as archive:
        for index, (wid, (group, item)) in enumerate(items.items(), 1):
            name = f"local_{wid}.vpk"
            target = pack / group / "addons" / name
            if target.is_file() and checksum_file(target) == item["installed_sha256"]:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            entry = meta["files"][name]
            build_kind = entry.get("build")
            with tempfile.TemporaryDirectory(dir=target.parent) as temp:
                work = Path(temp)
                extracted = work / "member.vpk"
                with archive.open(entry["member"]) as src, extracted.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                if checksum_file(extracted) != entry["sha256"]:
                    raise ValueError(f"{name} 封存成员校验失败，请重新下载本地模组封存包。")
                built = extracted
                if build_kind:
                    built = work / name
                    native_resource.build(
                        extracted,
                        built,
                        game,
                        b4b=(build_kind == "b4b"),
                        hitmarker=(build_kind == "hitmarker"),
                        frenzy=(build_kind == "frenzy"),
                    )
                if overlays:
                    if checksum_file(built) != entry["previous_installed_sha256"]:
                        raise ValueError(f"{name} 与 GitHub 上版封存基底不符。")
                    delta = entry.get("release_delta")
                    previous_final = delta["prior_sha256"] if delta else item["installed_sha256"]
                    needs_patch = wid in release_resources.PATCH_IDS
                    if needs_patch != (entry["previous_installed_sha256"] != previous_final):
                        raise ValueError(f"{name} 发行覆盖白名单不一致。")
                    if needs_patch:
                        updated = work / "patched.vpk"
                        release_resources.gameplay(wid,built,updated,game)
                        built = updated
                    if delta:
                        import vpk_delta
                        updated = work / "current.vpk"
                        vpk_delta.install(pack, wid, delta, built, updated, item["installed_sha256"])
                        built = updated
                if checksum_file(built) != item["installed_sha256"]:
                    raise ValueError(f"{name} 成品校验失败，请在 Steam 验证游戏文件完整性后重试。")
                replace_ready(built, target)
            if index % 15 == 0 or index == len(items):
                print(f"安装：已就绪 {index}/{len(items)} 个本地模组。", flush=True)

        for relpath, spec in meta.get("settings", {}).items():
            if plugins_only and spec["group"] != "plugin":
                continue
            target = (pack / relpath).resolve()
            if not target.is_relative_to(pack_root):
                raise ValueError(f"配置路径异常：{relpath}")
            data = archive.read(spec["member"])
            if checksum_bytes(data) != spec["sha256"]:
                raise ValueError(f"配置文件校验失败：{relpath}")
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic(target, data)

    if "2314785668" in items:
        arms_target = pack / "plugin/addons/coop_eight/arms_fallback.vpk"
        if not (arms_target.is_file() and arm_fallback_sha256 and checksum_file(arms_target) == arm_fallback_sha256):
            native_resource.build_arm_fallback(arms_target, game)
            if arm_fallback_sha256 and checksum_file(arms_target) != arm_fallback_sha256:
                raise ValueError("arms_fallback.vpk 成品校验失败，请在 Steam 验证游戏文件完整性后重试。")


def apply_settings_overlay(pack,cache,meta,plugins_only):
    own=fetch(cache/meta["sha256"],meta["url"],meta["sha256"],
              label="GitHub 本版整合包自有设置",resumable=True,local_filename=meta["asset"])
    root=pack.resolve()
    with zipfile.ZipFile(own) as archive:
        for rel,spec in meta["settings"].items():
            if plugins_only and spec["group"]!="plugin":
                continue
            target=(pack/rel).resolve()
            if not target.is_relative_to(root):
                raise ValueError("预设路径超出配置包。")
            values=archive.read(spec["member"])
            if checksum_bytes(values)!=spec["sha256"]:
                raise ValueError("整合包自有设置校验失败。")
            atomic(target,values)


def materialize(pack: Path, shared_cache: Path, *, plugins_only: bool = False, host: bool = True, game: Path = None):
    sys.path.insert(0, str(pack / "tools"))
    manifest = json.loads((pack / "workshop.json").read_text("utf-8"))
    bundle_meta = json.loads((pack / "tools/mods-bundle.json").read_text("utf-8"))
    items = {}
    for group, collection in manifest["collections"].items():
        if (plugins_only and group != "plugin") or collection["storage"] != "localized":
            continue
        for item in collection["items"]:
            items.setdefault(item["id"], (group, item))
    if bundle_meta.get("source")=="github-pinned-foundation-v1":
        foundation=bundle_meta["foundation"]
        # Both VPK inputs and our own settings come from immutable GitHub assets.
        if foundation.get("tag")!="v2026.12.09.1" or foundation.get("tagged_commit")!="9e21c3ec7a7a437269df43285302aacd1ee04439":
            raise ValueError("不受支持的 GitHub 基底引用。")
        localized_mods(pack, shared_cache, items, foundation, game, plugins_only=plugins_only,
                       arm_fallback_sha256=manifest.get("arm_fallback_sha256", ""), overlays=True)
        apply_settings_overlay(pack,shared_cache,bundle_meta["settings_overlay"],plugins_only)
    else:
        localized_mods(pack, shared_cache, items, bundle_meta, game, plugins_only=plugins_only,
                       arm_fallback_sha256=manifest.get("arm_fallback_sha256", ""))

    if host:
        downloads = json.loads((pack / "tools/host-sources.json").read_text("utf-8"))["downloads"]
        print(f"安装：正在准备并校验八人房主组件（共 {len(downloads)} 项）...", flush=True)
        for idx, row in enumerate(downloads, 1):
            label = Path(row["url"]).name
            src = fetch(shared_cache / row["sha256"], row["url"], row["sha256"], label=f"房主组件 {idx}/{len(downloads)} ({label})")
            for spec in row["files"]:
                if row["kind"] == "file":
                    data = src.read_bytes()
                else:
                    with zipfile.ZipFile(src) as z:
                        data = z.read(spec["member"])
                if checksum_bytes(data) != spec["sha256"]:
                    raise ValueError(f"安装：房主组件校验不通过（{spec['target']}），请重试。")
                target = pack / spec["target"]
                target.parent.mkdir(parents=True, exist_ok=True)
                atomic(target, data)
        for framework in json.loads((pack / "host/frameworks.json").read_text("utf-8")):
            if checksum_file(pack / framework["file"]) != framework["sha256"]:
                raise ValueError(f"安装：房主框架校验不通过（{framework['file']}），请重试。")
