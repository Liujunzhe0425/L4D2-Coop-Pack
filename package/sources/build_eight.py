"""Build the eight-player components in an x86 Native Tools Command Prompt for Visual Studio."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from smx_release import redact_debug_paths


PANEL_URL = ("https://raw.githubusercontent.com/alliedmodders/hl2sdk/"
             "f61c12390436451dbd2fe64362715ee9fc1cf1af/public/vgui/IPanel.h")
PANEL_SHA256 = "eeeabdf6990c43b400d8cfbbe43577b2a6f62c6dd87b0ddb09a6d2c6c0b6f266"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scripting", required=True, type=Path, help="SourceMod addons/sourcemod/scripting")
    cli.add_argument("--hooks-include", required=True, type=Path, help="Left4DHooks scripting/include")
    cli.add_argument("--sdk", required=True, type=Path, help="AlliedModders hl2sdk L4D2 checkout")
    cli.add_argument("--panel-header", type=Path, help="Optional offline copy of the pinned Portal 2 IPanel.h")
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    compiler = args.scripting.resolve()
    hooks = args.hooks_include.resolve()
    sdk = args.sdk.resolve()
    if not (hooks / "left4dhooks.inc").is_file():
        raise SystemExit("Missing Left4DHooks includes")
    if args.panel_header:
        panel = args.panel_header.read_bytes()
    else:
        with urllib.request.urlopen(PANEL_URL, timeout=30) as response:
            panel = response.read()
    if hashlib.sha256(panel).hexdigest() != PANEL_SHA256:
        raise SystemExit("IPanel.h does not match the pinned public header")

    with tempfile.TemporaryDirectory() as temp:
        private = Path(temp)
        overlay = private/"include"
        (overlay/"vgui").mkdir(parents=True)
        (overlay/"vgui/IPanel.h").write_bytes(panel)
        vnext = ("coop_chainsaw", "coop_gl", "coop_multi_items", "coop_frenzy_lock_r", "coop_air_slide",
                 "coop_upgrade_ammo")
        for name in ("coop_autojoin", "coop_survivor_identity", "coop_team_status", "coop_frenzy",
                     *(module for module in vnext if (ROOT / (module + ".sp")).is_file())):
            raw = private/(name+".smx")
            feature = ["VNEXT_HUD_TOGGLE=1"] if name == "coop_team_status" else []
            subprocess.run([str(compiler/"spcomp.exe"), str(ROOT/(name+".sp")),
                            "-E", "-i"+str(compiler/"include"), "-i"+str(hooks), *feature, "-o"+str(raw)], check=True)
            (out/raw.name).write_bytes(redact_debug_paths(raw.read_bytes()))
        headers = sdk/"public"
        subprocess.run([
            "cl", "/nologo", "/utf-8", "/std:c++17", "/O2", "/MT", "/EHsc", "/LD",
            "/DWIN32", "/D_WINDOWS", "/DCOMPILER_MSVC", "/D_ALLOW_COMPILER_AND_STL_VERSION_MISMATCH",
            "/DVNEXT_MULTI_ITEMS", "/DVNEXT_HUD_TOGGLE", "/DVNEXT_FRENZY_LOCK_R",
            "/D_CRT_SECURE_NO_WARNINGS", "/I"+str(overlay), "/I"+str(headers), "/I"+str(sdk/"common"), "/I"+str(headers/"tier0"),
            "/I"+str(headers/"tier1"), str(ROOT/"coop_team_hud.cpp"), "/link", "/MACHINE:X86",
            "/OUT:"+str(out/"coop_team_hud.dll"), "/IMPLIB:"+str(private/"coop_team_hud.lib"),
            "/LIBPATH:"+str(sdk/"lib/public"), "tier1.lib", "tier0.lib", "vstdlib.lib", "user32.lib",
            "legacy_stdio_definitions.lib",
        ], cwd=private, check=True)


if __name__ == "__main__":
    main()
