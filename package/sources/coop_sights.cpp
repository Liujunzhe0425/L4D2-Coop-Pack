// Local input routing for stock L4D2 models. Uses the public L4D2 SDK interfaces.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <string>
#include <cstdlib>
#include <cstring>
#include "cdll_int.h"
#include "engine/iserverplugin.h"
#include "icvar.h"
#include "tier1/tier1.h"
#include "tier1/convar.h"

static IVEngineClient* engineClient;
// Source drops unregistered archived cvars from config.cfg on shutdown. Keep only
// the numeric Unrecord settings so a disabled session cannot erase calibrations.
static bool PrepareUnrecordSettings(const std::filesystem::path& cfg) {
    const auto saved = cfg / "coop_unrecord_saved.cfg";
    std::ifstream config(cfg / "config.cfg");
    std::string line, settings;
    bool hasControls = false;
    while (std::getline(config, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        const auto split = line.find(" \"");
        if (line.compare(0, 5, "wabi_") || split == std::string::npos ||
            line.back() != '"' || line.size() <= split + 3) continue;
        const std::string key = line.substr(0, split);
        const std::string value = line.substr(split + 2, line.size() - split - 3);
        if (key.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_") != std::string::npos ||
            value.find_first_not_of("0123456789 .eE+-") != std::string::npos) continue;
        settings += line + "\r\n";
        if (key == "wabi_control_ads") hasControls = true;
    }
    if (hasControls && !config.bad()) {
        const auto staging = cfg / ("coop_unrecord_saved." + std::to_string(GetCurrentProcessId()) + ".tmp");
        std::ofstream output(staging, std::ios::binary | std::ios::trunc);
        output.write(settings.data(), static_cast<std::streamsize>(settings.size()));
        output.close();
        if (!output || !MoveFileExW(staging.c_str(), saved.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
            DeleteFileW(staging.c_str());
            Warning("[coop_sights] Could not save the current Unrecord settings.\n");
        }
    }
    return std::filesystem::is_regular_file(saved);
}

// The native plugin manager scans loose VDFs before it mounts add-on VPKs.
// Generate the fixed local bootstrap before autoexec runs on this game launch.
extern "C" IMAGE_DOS_HEADER __ImageBase;
static void PrepareUnrecordMenu() {
    wchar_t modulePath[32768];
    const DWORD count = GetModuleFileNameW(reinterpret_cast<HMODULE>(&__ImageBase), modulePath, ARRAYSIZE(modulePath));
    if (!count || count >= ARRAYSIZE(modulePath)) return;
    const auto game = std::filesystem::path(modulePath).parent_path().parent_path();
    const auto cfg = game / "cfg";
    const auto bootstrap = cfg / "coop_unrecord_menu.cfg";
    try {
        const bool saved = PrepareUnrecordSettings(cfg);
        std::ifstream list(game / "addonlist.txt");
        bool enabled = false;
        std::string line;
        while (std::getline(list, line)) {
            std::istringstream tokens(line);
            std::string key, value;
            if (tokens >> std::quoted(key) >> std::quoted(value) && key == "local_3809533666.vpk") {
                enabled = value == "1"; break;
            }
        }
        std::string script = "// Generated from the local Unrecord selection at game startup.\r\n";
        if (enabled && std::filesystem::is_regular_file(game / "addons" / "local_3809533666.vpk")) {
            script += "plugin_load addons/freeaim\r\n";
            if (std::filesystem::is_regular_file(cfg / "coop_unrecord_preset.cfg"))
                script += "exec coop_unrecord_preset.cfg\r\n";
            if (saved) script += "exec coop_unrecord_saved.cfg\r\n";
        }
        const auto temp = cfg / ("coop_unrecord_menu." + std::to_string(GetCurrentProcessId()) + ".tmp");
        std::ofstream file(temp, std::ios::binary | std::ios::trunc);
        file.write(script.data(), static_cast<std::streamsize>(script.size()));
        file.close();
        if (!file || !MoveFileExW(temp.c_str(), bootstrap.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
            DeleteFileW(temp.c_str());
            DeleteFileW(bootstrap.c_str());
        }
    } catch (const std::exception&) {
        DeleteFileW(bootstrap.c_str());
    }
}

// 0 = stock zoom, 1 = single-gun pose, 2 = centered composition with both pistols.
static int sightSlot;
static int weaponRef = -1;
static char activeClass[48] = "none";
static bool aims;
static bool pressed;
static bool ShoulderView() {
    ConVar* var = g_pCVar->FindVar("c_thirdpersonshoulder");
    return var && var->GetBool();
}
static void SetAim(bool on) {
    ConVar* primary = g_pCVar->FindVar("wabi_ads_toggle1");
    ConVar* secondary = g_pCVar->FindVar("wabi_ads_toggle2");
    if (primary) primary->SetValue(on && sightSlot == 1 ? 1 : 0);
    if (secondary) secondary->SetValue(on && sightSlot == 2 ? 1 : 0);
    aims = on && (sightSlot == 1 ? primary != NULL : secondary != NULL);
}
static void PressSight() {
    if (pressed || !engineClient) return;
    pressed = true;
    ConVar* enabled = g_pCVar->FindVar("wabi_control_ads");
    if (sightSlot && !ShoulderView() && enabled && enabled->GetBool()) {
        SetAim(!aims);
    } else {
        if (aims) SetAim(false);
    }
}
static void ReleaseSight() {
    pressed = false;
}
static void SightStatus() {
    Msg("[coop_sights] %s %s ADS=%d slot=%d shoulder=%d\n", activeClass,
        sightSlot ? "Unrecord" : "native", aims, sightSlot, ShoulderView());
}
// The player's CFG issues the game's ordinary +zoom/-zoom directly from the key.
static ConCommand pressCommand("coop_iron_press", PressSight, "Toggle the optional Unrecord pose.");
static ConCommand releaseCommand("coop_iron_release", ReleaseSight, "Release the player's sight key.");
static ConCommand statusCommand("coop_sight_status", SightStatus, "Show current sight routing.");
// A matching co-op host sends only a numeric weapon reference, a routing flag, and a display name.
static void EquipNotice(const CCommand& args) {
    if (args.ArgC() != 4) return;
    int ref = atoi(args[1]);
    int slot = !strcmp(args[2], "1") ? 1 : (!strcmp(args[2], "2") ? 2 : 0);
    if (aims && (ref != weaponRef || slot != sightSlot)) SetAim(false);
    weaponRef = ref; sightSlot = slot;
    V_strncpy(activeClass, args[3], sizeof(activeClass));
}
static ConCommand equipCommand("coop_sight_equip", EquipNotice, "Accept co-op weapon selection.", FCVAR_SERVER_CAN_EXECUTE);

class SightRouter : public IServerPluginCallbacks {
public:
    bool Load(CreateInterfaceFn factory, CreateInterfaceFn) override {
        engineClient = static_cast<IVEngineClient*>(factory(VENGINE_CLIENT_INTERFACE_VERSION, NULL));
        if (!engineClient) return false;
        ConnectTier1Libraries(&factory, 1);
        if (!g_pCVar) return false;
        PrepareUnrecordMenu();
        ConVar_Register();
        return true;
    }
    void Unload() override {
        if (aims) SetAim(false);
        ReleaseSight();
        ConVar_Unregister(); DisconnectTier1Libraries();
        engineClient = NULL;
    }
    const char* GetPluginDescription() override { return "Co-op stock weapon sight routing 1.1"; }
    void Pause() override {} void UnPause() override {}
    void LevelInit(const char*) override { sightSlot = 0; weaponRef = -1; }
    void LevelShutdown() override { if (aims) SetAim(false); ReleaseSight(); sightSlot = 0; weaponRef = -1; }
    void ServerActivate(edict_t*, int, int) override {}
    void GameFrame(bool) override { if (aims && ShoulderView()) SetAim(false); }
    void ClientActive(edict_t*) override {} void ClientDisconnect(edict_t*) override {}
    void ClientPutInServer(edict_t*, const char*) override {}
    void SetCommandClient(int) override {} void ClientSettingsChanged(edict_t*) override {}
    PLUGIN_RESULT ClientConnect(bool*, edict_t*, const char*, const char*, char*, int) override {return PLUGIN_CONTINUE;}
    PLUGIN_RESULT ClientCommand(edict_t*, const CCommand&) override {return PLUGIN_CONTINUE;}
    PLUGIN_RESULT NetworkIDValidated(const char*, const char*) override {return PLUGIN_CONTINUE;}
    void OnQueryCvarValueFinished(QueryCvarCookie_t, edict_t*, EQueryCvarValueStatus, const char*, const char*) override {}
};
static SightRouter plugin;
extern "C" __declspec(dllexport) void* CreateInterface(const char* name, int* result) {
    bool match = !strcmp(name, INTERFACEVERSION_ISERVERPLUGINCALLBACKS);
    if (result) *result = match ? 0 : 1;
    return match ? static_cast<IServerPluginCallbacks*>(&plugin) : NULL;
}
