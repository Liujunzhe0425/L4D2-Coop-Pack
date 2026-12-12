#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cwchar>
#include <cstring>
#include <cstdlib>
#include <algorithm>
#include <string>
#include <vector>
#include "cdll_int.h"
#include "ienginevgui.h"
#include "engine/iserverplugin.h"
#include "materialsystem/imaterial.h"
#include "icvar.h"
#include "tier1/tier1.h"
#include "tier1/convar.h"

#include "vgui/IPanel.h"
#include "tier1/keyvalues.h"


using vgui::VPANEL;
static IVEngineClient *engine;
static IEngineVGui *view;
static vgui::IPanel *panels;
static void *matSystem;
static void *fileSystem;
static std::string armFallbackVpk;
static std::string gameRootDir;
static std::wstring gameModDir;
static bool armVpkMounted;
static UINT_PTR menuWatchId;
static UINT_PTR slideWatchId;
static bool slideAutoThird;
enum MotionCameraSource { MotionSlide, MotionMantle, MotionSourceCount };
static double motionCamExpiry[MotionSourceCount];
static int reportedSlide = 25, reportedCarry = 262144;
static bool localKeysReported;

static ConVar *drawHud, *hideHud;
extern "C" IMAGE_DOS_HEADER __ImageBase;
static constexpr wchar_t timerClass[]=L"CoopPackTeamHudTimer";
static HWND timerWindow;
static UINT_PTR clockId;
static double expires;
static int local, used;
struct Member { int entity,character,health,temp,state,throwable,medical,pills,mask; };
static Member roster[8];

static int rendered;

// Retail L4D2 exports VFileSystem018 (filesystem_stdio.dll):
//   slot 108 (+0x1B0): void RemoveVPKFile(const char *pszName)
//   slot 109 (+0x1B4): void RepositionOrAddVPKFile(const char *pszName, int addType)
// Placing addons\coop_eight\arms_fallback.vpk immediately before the official pak01_dir.vpk entries
// in m_VPKFiles guarantees every enabled addon / Steam Workshop character skin VPK takes priority
// over paired stock arms, while paired stock arms still override official update/pak01_dir.vpk.
typedef void (__thiscall *RemoveVpkFn)(void *self, const char *pszName);
typedef void (__thiscall *RepositionVpkFn)(void *self, const char *pszName, int addType);

static std::string WideToAcpPath(const std::wstring &wpath) {
    BOOL usedDefault = FALSE;
    int needed = WideCharToMultiByte(CP_ACP, 0, wpath.c_str(), -1, nullptr, 0, nullptr, &usedDefault);
    std::wstring chosen = wpath;
    if (needed <= 1 || usedDefault) {
        wchar_t shortPath[1024] = {};
        DWORD slen = GetShortPathNameW(wpath.c_str(), shortPath, 1024);
        if (slen && slen < 1024) chosen.assign(shortPath, slen);
        needed = WideCharToMultiByte(CP_ACP, 0, chosen.c_str(), -1, nullptr, 0, nullptr, nullptr);
        if (needed <= 1) return {};
    }
    std::string out(static_cast<size_t>(needed - 1), '\0');
    if (WideCharToMultiByte(CP_ACP, 0, chosen.c_str(), -1, &out[0], needed, nullptr, nullptr) <= 1) return {};
    return out;
}

static void ResolveGameModDir() {
    if (!gameModDir.empty()) return;
    wchar_t modPath[1024] = {};
    DWORD len = GetModuleFileNameW(reinterpret_cast<HMODULE>(&__ImageBase), modPath, 1024);
    if (!len || len >= 1024) return;
    std::wstring waddons(modPath, len);
    size_t slash = waddons.find_last_of(L"\\/");
    if (slash == std::wstring::npos) return;
    waddons.resize(slash);
    size_t s1 = waddons.find_last_of(L"\\/");
    if (s1 == std::wstring::npos) return;
    gameModDir = waddons.substr(0, s1);
}

static void ResolveArmFallbackPaths() {
    if (!armFallbackVpk.empty() && !gameRootDir.empty()) return;
    ResolveGameModDir();
    if (gameModDir.empty()) return;
    std::wstring wvpk = gameModDir + L"\\addons\\coop_eight\\arms_fallback.vpk";
    DWORD attr = GetFileAttributesW(wvpk.c_str());
    if (attr == INVALID_FILE_ATTRIBUTES || (attr & FILE_ATTRIBUTE_DIRECTORY)) return;
    size_t s2 = gameModDir.find_last_of(L"\\/");
    if (s2 == std::wstring::npos) return;
    std::wstring wroot = gameModDir.substr(0, s2);
    armFallbackVpk = WideToAcpPath(wvpk);
    gameRootDir = WideToAcpPath(wroot);
}

static bool ReadSmallTextFile(const std::wstring &path, std::string &out) {
    out.clear();
    HANDLE fh = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
        nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (fh == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER sz = {};
    bool ok = GetFileSizeEx(fh, &sz) && sz.QuadPart > 0 && sz.QuadPart <= 65536;
    if (ok) {
        out.resize(static_cast<size_t>(sz.QuadPart));
        DWORD got = 0;
        ok = ReadFile(fh, &out[0], static_cast<DWORD>(sz.QuadPart), &got, nullptr) != 0;
        out.resize(got);
    }
    CloseHandle(fh);
    if (!ok) { out.clear(); return false; }
    if (out.size() >= 3 && static_cast<unsigned char>(out[0]) == 0xEF &&
        static_cast<unsigned char>(out[1]) == 0xBB && static_cast<unsigned char>(out[2]) == 0xBF) {
        out.erase(0, 3);
    }
    return true;
}

static std::string TrimAscii(const std::string &s) {
    size_t lo = 0, hi = s.size();
    while (lo < hi && static_cast<unsigned char>(s[lo]) <= ' ') ++lo;
    while (hi > lo && static_cast<unsigned char>(s[hi - 1]) <= ' ') --hi;
    return s.substr(lo, hi - lo);
}

static bool ParseStrictPositiveInt(const std::string &s, int lo, int hi, int &out) {
    if (s.empty()) return false;
    size_t i = (s[0] == '+') ? 1 : 0;
    if (i >= s.size()) return false;
    long long v = 0;
    for (; i < s.size(); ++i) {
        if (s[i] < '0' || s[i] > '9') return false;
        v = v * 10 + (s[i] - '0');
        if (v > hi) return false;
    }
    if (v < lo) return false;
    out = static_cast<int>(v);
    return true;
}

static bool ParseKeyValueLine(const std::string &rawLine, std::string &key, std::string &val) {
    std::string line = rawLine;
    size_t cmt = line.find("//");
    if (cmt != std::string::npos) line.resize(cmt);
    size_t eq = line.find('=');
    if (eq == std::string::npos) return false;
    key = TrimAscii(line.substr(0, eq));
    val = TrimAscii(line.substr(eq + 1));
    return !key.empty() && !val.empty();
}

static int ReadLocalSlideBit() {
    ResolveGameModDir();
    std::string text;
    if (gameModDir.empty() || !ReadSmallTextFile(gameModDir + L"\\ems\\wabisuke\\slide.cfg", text)) return 25;
    size_t pos = 0;
    while (pos < text.size()) {
        size_t nl = text.find('\n', pos);
        std::string line = (nl == std::string::npos) ? text.substr(pos) : text.substr(pos, nl - pos);
        pos = (nl == std::string::npos) ? text.size() : nl + 1;
        std::string k, v;
        int bit = 25;
        if (ParseKeyValueLine(line, k, v) && k == "keybind" && ParseStrictPositiveInt(v, 0, 30, bit))
            return bit;
    }
    return 25;
}

static int ReadLocalCarryMask() {
    ResolveGameModDir();
    std::string text;
    if (gameModDir.empty() || !ReadSmallTextFile(gameModDir + L"\\ems\\carryincap\\carryincapconfig.txt", text)) return 262144;
    size_t pos = 0;
    while (pos < text.size()) {
        size_t nl = text.find('\n', pos);
        std::string line = (nl == std::string::npos) ? text.substr(pos) : text.substr(pos, nl - pos);
        pos = (nl == std::string::npos) ? text.size() : nl + 1;
        std::string k, v;
        int mask = 262144;
        if (ParseKeyValueLine(line, k, v) && k == "grab_button" && ParseStrictPositiveInt(v, 1, 0x7FFFFFFF, mask))
            return mask;
    }
    return 262144;
}

static bool ToggleThirdPersonShoulder() {
    if (!g_pCVar) return false;
    ConCommand *cmd = g_pCVar->FindCommand("thirdpersonshoulder");
    if (!cmd) return false;
    CCommand args;
    args.Tokenize("thirdpersonshoulder");
    cmd->Dispatch(args);
    return true;
}

static void StopSlideWatch() {
    if (slideWatchId && timerWindow) { KillTimer(timerWindow, slideWatchId); slideWatchId = 0; }
}

static void RestoreSlideCamera(bool forceCvarOff) {
    StopSlideWatch();
    for (double &expiry : motionCamExpiry) expiry = 0.0;
    if (!slideAutoThird) return;
    slideAutoThird = false;
    ConVar *tp = g_pCVar ? g_pCVar->FindVar("c_thirdpersonshoulder") : nullptr;
    if (!tp || !tp->GetBool()) return;
    if (engine && engine->IsInGame()) {
        ToggleThirdPersonShoulder();
    } else if (forceCvarOff) {
        tp->SetValue(0);
    }
}

static bool MotionCameraEngaged() {
    for (double expiry : motionCamExpiry) if (expiry != 0.0) return true;
    return false;
}

// Slide and mantle can briefly overlap. Only the first lease chooses the
// perspective and only the last can restore it.
static void MotionCameraTransition(MotionCameraSource source, bool active) {
    if (!active) {
        motionCamExpiry[source] = 0.0;
        if (!MotionCameraEngaged()) RestoreSlideCamera(false);
        return;
    }
    if (!engine || !engine->IsInGame() || !g_pCVar) return;
    ConVar *tp = g_pCVar->FindVar("c_thirdpersonshoulder");
    if (!tp) return;
    if (!MotionCameraEngaged() && !tp->GetBool()) {
        if (!ToggleThirdPersonShoulder() || !tp->GetBool()) return;
        slideAutoThird = true;
    }
    motionCamExpiry[source] = Plat_FloatTime() + 5.0;
    if (!slideWatchId && timerWindow) slideWatchId = SetTimer(timerWindow, 4, 100, nullptr);
}

static void SlideCamCommand(const CCommand &a) {
    if (a.ArgC() != 2) return;
    const char *flag = a[1];
    if (!strcmp(flag,"0") || !strcmp(flag,"1"))
        MotionCameraTransition(MotionSlide, *flag == '1');
}

static bool ReadInt(const char *&p, int lo, int hi, char sep, int &out);

static void MantleCamCommand(const CCommand &a) {
    if (!engine || !engine->IsInGame() || a.ArgC() != 3) return;
    int target, active;
    const char *field = a[1];
    if (!ReadInt(field,1,64,0,target) || target != engine->GetLocalPlayer()) return;
    field = a[2];
    if (ReadInt(field,0,1,0,active)) MotionCameraTransition(MotionMantle, active != 0);
}

static void CheckSlideCameraWatchdog() {
    if (!engine || !engine->IsInGame()) {
        RestoreSlideCamera(true);
        return;
    }
    const double now = Plat_FloatTime();
    for (double &expiry : motionCamExpiry) if (expiry != 0.0 && now >= expiry) expiry = 0.0;
    if (!MotionCameraEngaged()) RestoreSlideCamera(true);
}

static void ReportLocalKeys() {
    if (!engine || !engine->IsConnected()) return;
    reportedSlide = ReadLocalSlideBit();
    reportedCarry = ReadLocalCarryMask();
    localKeysReported = true;
    char cmd[96];
    sprintf_s(cmd, "coop_my_keys %d %d", reportedSlide, reportedCarry);
    engine->ServerCmd(cmd, true);
}

static void EnsureArmFallbackVpk() {
    if (!fileSystem) {
        HMODULE mod = GetModuleHandleW(L"filesystem_stdio.dll");
        auto create = mod ? reinterpret_cast<CreateInterfaceFn>(GetProcAddress(mod, "CreateInterface")) : nullptr;
        if (create) fileSystem = create("VFileSystem018", nullptr);
    }
    if (!fileSystem) return;
    ResolveArmFallbackPaths();
    if (armFallbackVpk.empty() || gameRootDir.empty()) return;
    void **vtbl = *reinterpret_cast<void***>(fileSystem);
    auto moveOrAdd = reinterpret_cast<RepositionVpkFn>(vtbl[109]);
    moveOrAdd(fileSystem, armFallbackVpk.c_str(), 1);
    static constexpr const char *kStockVpks[] = {
        "\\update\\pak01",
        "\\left4dead2_dlc3\\pak01",
        "\\left4dead2_dlc2\\pak01",
        "\\left4dead2_dlc1\\pak01",
        "\\left4dead2\\pak02",
        "\\left4dead2\\pak01",
    };
    for (const char *rel : kStockVpks) {
        std::string base = gameRootDir + rel;
        std::string dirFile = base + "_dir.vpk";
        DWORD attr = GetFileAttributesA(dirFile.c_str());
        if (attr != INVALID_FILE_ATTRIBUTES && !(attr & FILE_ATTRIBUTE_DIRECTORY)) {
            moveOrAdd(fileSystem, base.c_str(), 1);
        }
    }
    armVpkMounted = true;
}

static void ReleaseArmFallbackVpk() {
    if (armVpkMounted && fileSystem && !armFallbackVpk.empty() && GetModuleHandleW(L"filesystem_stdio.dll")) {
        void **vtbl = *reinterpret_cast<void***>(fileSystem);
        auto removeVpk = reinterpret_cast<RemoveVpkFn>(vtbl[108]);
        removeVpk(fileSystem, armFallbackVpk.c_str());
    }
    armVpkMounted = false;
    fileSystem = nullptr;
    armFallbackVpk.clear();
    gameRootDir.clear();
}

// Retail L4D2 exports VMaterialSystem080 where FindMaterial is at vtable slot 71 (0x11C).
typedef IMaterial* (__thiscall *FindMaterialFn)(void *self, const char *name, const char *group, bool complain, const char *prefix);
struct ArmPair { const char *l1Mat, *l2Mat; int modeId; };
static constexpr ArmPair kArmPairs[4] = {
    { "models/coop_eight/arms/bill",    "models/coop_eight/arms/gambler_new",  1 },
    { "models/coop_eight/arms/zoey",    "models/coop_eight/arms/producer_new", 2 },
    { "models/coop_eight/arms/francis", "models/coop_eight/arms/coach_new",    3 },
    { "models/coop_eight/arms/louis",   "models/coop_eight/arms/mechanic_new", 4 },
};
static int ownArm;
static bool armsModified;
static bool l4d1Map;

static IMaterial* FindArmMaterial(const char *name) {
    if (!matSystem) return nullptr;
    void **vtbl = *reinterpret_cast<void***>(matSystem);
    auto fn = reinterpret_cast<FindMaterialFn>(vtbl[71]);
    IMaterial *m = fn(matSystem, name, "Model textures", false, nullptr);
    if (!m || m->IsErrorMaterial()) return nullptr;
    return m;
}
static void ApplyArms(int mode) {
    if (!matSystem || (!mode && !armsModified)) return;
    bool anyFound = false;
    for (int i = 0; i < 4; ++i) {
        bool useL2 = (mode == kArmPairs[i].modeId);
        IMaterial *m1 = FindArmMaterial(kArmPairs[i].l1Mat);
        IMaterial *m2 = FindArmMaterial(kArmPairs[i].l2Mat);
        if (m1) {
            anyFound = true;
            if (m1->GetMaterialVarFlag(MATERIAL_VAR_NO_DRAW) != useL2)
                m1->SetMaterialVarFlag(MATERIAL_VAR_NO_DRAW, useL2);
        }
        if (m2) {
            anyFound = true;
            if (m2->GetMaterialVarFlag(MATERIAL_VAR_NO_DRAW) != !useL2)
                m2->SetMaterialVarFlag(MATERIAL_VAR_NO_DRAW, !useL2);
        }
    }
    armsModified = (mode != 0) && anyFound;
}

static VPANEL FindStock(VPANEL p, int depth) {
    if (!p || depth > 4) return 0;
    const char *name = panels->GetName(p);
    if (name && !strcmp(name, "CHudTeamDisplay")) return p;
    for (int i = 0; i < panels->GetChildCount(p); ++i) {
        VPANEL child = FindStock(panels->GetChild(p,i),depth+1);
        if (child) return child;
    }
    return 0;
}

static bool ReadInt(const char *&p, int lo, int hi, char sep, int &out) {
    if (*p<'0' || *p>'9') return false;
    long n=0;
    while (*p>='0' && *p<='9') {
        n=n*10+(*p++-'0');
        if (n>hi) return false;
    }
    if (n<lo || *p!=sep) return false;
    if (sep) ++p;
    out=int(n);
    return true;
}
static bool Decode(const char *p, Member &m) {
    m.mask=-1;
    const bool withMask=std::count(p,p+strlen(p),',')==8;
    return ReadInt(p,1,64,',',m.entity) && ReadInt(p,0,7,',',m.character) &&
        ReadInt(p,0,999,',',m.health) && ReadInt(p,0,999,',',m.temp) && ReadInt(p,0,2,',',m.state) &&
        ReadInt(p,0,9,',',m.throwable) && ReadInt(p,0,9,',',m.medical) && ReadInt(p,0,9,withMask?',':0,m.pills) && (!withMask || ReadInt(p,0,511,0,m.mask));
}
static VPANEL FindNamed(VPANEL root,const char* name,int remaining);
static VPANEL VisibleLocal(VPANEL root,int depth);
static bool VisibleBranch(VPANEL panel);

struct PersonalAnchor {
    int savedX=0, appliedX=0;
    bool shifted=false;
};
static PersonalAnchor anchors[4];
static void AnchorPersonal(bool expanded) {
    if(!view || (!expanded && std::none_of(std::begin(anchors),std::end(anchors),
            [](const PersonalAnchor& a){return a.shifted;})))return;
    auto root=view->GetPanel(PANEL_CLIENTDLL);
    if(!root)return;
    int width,height;panels->GetSize(root,width,height);
    for(int i=0;i<panels->GetChildCount(root) && i<4;i++){
        PersonalAnchor& a=anchors[i];
        if(!expanded && !a.shifted)continue;
        auto parent=FindNamed(panels->GetChild(root,i),"CHudLocalPlayerDisplay",3);
        if(!parent){a.shifted=false;continue;}
        int x,y;panels->GetPos(parent,x,y);
        if(!expanded){
            if(x==a.appliedX)panels->SetPos(parent,a.savedX,y);
            a.shifted=false;continue;
        }
        if(a.shifted && x!=a.appliedX)a.shifted=false;
        if(!a.shifted && (x>=width/2 || y<height/2))continue;
        auto localPanel=FindNamed(parent,"LocalPlayer",1);
        auto health=FindNamed(localPanel,"Health",1);
        if(!health)continue;
        int px,py,hx,hy,hw,hh;
        panels->GetPos(localPanel,px,py);panels->GetPos(health,hx,hy);panels->GetSize(health,hw,hh);
        int side=(std::max)(height/9,12);
        int target=(std::max)(width*71/100,width-side-px-hx-hw);
        if(!a.shifted){a.savedX=x;a.shifted=true;}
        panels->SetPos(parent,target,y);a.appliedX=target;
    }
}

#if defined(VNEXT_MULTI_ITEMS) && __has_include("multi_item_hud.inc")
#define COOP_MULTI_HUD
namespace Multi { static void CardRow(int,VPANEL,int,int,int,int); }
#endif
#if defined(VNEXT_HUD_TOGGLE) && __has_include("hud_toggle.inc")
#define COOP_HUD_TOGGLE
#include "hud_toggle.inc"
#endif
#include "native_roster.inc"
#ifdef COOP_MULTI_HUD
#include "multi_item_hud.inc"
#endif
#ifdef VNEXT_FRENZY_LOCK_R
#include "reload_input.inc"
#endif
static int slideCharges=-1;
// Multiple CBaseViewports can own identically named readouts. The first one
// is often the dormant split-screen viewport. Never cache its panel handles.
static void SlideReadouts(VPANEL p,int depth,bool allowed) {
    if(!p || depth<0 || !panels->IsVisible(p))return;
    const char* n=panels->GetName(p);
    if(n && !strcmp(n,"CItemPickupPanel")){
        auto digit=FindNamed(p,"digits6",1);
        const bool show=allowed && digit && VisibleBranch(digit);
        for(int j=0,end=panels->GetChildCount(p);j<end;++j){
            auto child=panels->GetChild(p,j);
            if(!child)continue;
            auto name=panels->GetName(child);
            if(!name || strncmp(name,"CoopSlide",9))continue;
            auto part=name+9;
            const bool fill=!strncmp(part,"Inner",5);
            if(fill || !strncmp(part,"Outer",5))part+=5;
            else if(!strncmp(part,"Hollow",6))part+=6;
            else continue;
            if(part[0]<'0'||part[0]>'2'||part[1])continue;
            const bool on=show && (!fill || part[0]-'0'<slideCharges);
            if(panels->IsVisible(child)!=on)panels->SetVisible(child,on);
        }
        return;
    }
    for(int i=0,end=panels->GetChildCount(p);i<end;++i)
        SlideReadouts(panels->GetChild(p,i),depth-1,allowed);
}
static void PaintSlideCharges(bool hidden){
    if(!view || !panels || !engine)return;
    if(!engine->IsInGame()){slideCharges=-1;return;}
    SlideReadouts(view->GetPanel(PANEL_CLIENTDLL),7,!hidden && slideCharges>=0);
}
static void ReceiveSlideCharges(const CCommand &args){
    int recipient, count;
    if(!engine || !engine->IsInGame() || args.ArgC()!=3) return;
    const char *field=args[1];
    if(!ReadInt(field,1,64,0,recipient) || recipient!=engine->GetLocalPlayer()) return;
    field=args[2];
    if(!ReadInt(field,0,3,0,count)) return;
    slideCharges=count;
    PaintSlideCharges(
#ifdef COOP_HUD_TOGGLE
        CampaignHud::hidden || CampaignHud::stockHidden
#else
        false
#endif
    );
}
static ConCommand slideCharge("coop_slide_charge",ReceiveSlideCharges,
    "Display this survivor's slide charges.",FCVAR_SERVER_CAN_EXECUTE);
static void PaintExtraHud(){
#ifdef VNEXT_FRENZY_LOCK_R
    ReloadInput::Check();
#endif
    bool hidden=false;
#ifdef COOP_HUD_TOGGLE
    bool dead=false;
    const int viewer=engine?engine->GetLocalPlayer():0;
    for(int i=0;i<used;i++)if(roster[i].entity==viewer){dead=roster[i].state==2;break;}
    hidden=CampaignHud::Sync(dead);
#endif
#ifdef COOP_MULTI_HUD
    Multi::Paint(hidden);
#endif
#ifdef COOP_HUD_TOGGLE
    CampaignHud::Paint();
    hidden=hidden || CampaignHud::stockHidden;
#endif
    PaintSlideCharges(hidden);
}
static NativeRoster display;
// Attach only the corrected portrait to the original Head control. Its owner
// still decides when the card is visible, its dimensions and its other states.
static int ownFace;
static bool ownVisible;
static VPANEL FindNamed(VPANEL root,const char* name,int remaining) {
    if(!root)return 0;
    const char *id=panels->GetName(root);
    if(id&&!strcmp(id,name))return root;
    if(remaining==0)return 0;
    for(int i=0;i<panels->GetChildCount(root);i++){
        auto result=FindNamed(panels->GetChild(root,i),name,remaining-1);
        if(result)return result;
    }
    return 0;
}
#include "coop_skill_notice.inc"
static bool VisibleBranch(VPANEL panel){
    for(;panel;panel=panels->GetParent(panel))if(!panels->IsVisible(panel))return false;
    return true;
}
static VPANEL VisibleLocal(VPANEL root,int depth){
    if(!root || depth<0)return 0;
    const char* id=panels->GetName(root);
    if(id && !strcmp(id,"CHudLocalPlayerDisplay") && VisibleBranch(root))return root;
    for(int i=0;i<panels->GetChildCount(root);i++)
        if(auto found=VisibleLocal(panels->GetChild(root,i),depth-1))return found;
    return 0;
}
static void OwnPortrait(int face) {
    if(!face && !ownVisible && !(l4d1Map && ownArm))return;
    auto root=view->GetPanel(PANEL_CLIENTDLL);
    auto display=VisibleLocal(root,5);
    if(!display)return;
    auto localPanel=FindNamed(display,"LocalPlayer",1);
    if(!localPanel)return;
    bool b4b=Parts::B4BActive(root);
    bool down=b4b && !face && l4d1Map && ownArm;
    int actor=down?ownArm:face;
    // BackgroundImage is the real portrait in B4B's incap resource. Its
    // two Head fields represent an off-screen image and a status animation.
    auto target=FindNamed(localPanel,down?"BackgroundImage":"Head",1);
    auto viewport=panels->GetParent(display);
    auto setImage=[&](const char* tag,bool show,VPANEL bounds,int layer){
        auto part=FindNamed(display,tag,1);
        if(!part && show)part=FindNamed(viewport,tag,5);
        if(!part && show)part=FindNamed(root,tag,8);
        if(!part)return;
        if(!show || !bounds){panels->SetVisible(part,false);return;}
        int bx,by,dx,dy,w,h;panels->GetAbsPos(bounds,bx,by);panels->GetAbsPos(display,dx,dy);
        panels->GetSize(bounds,w,h);
        // This container survives the game's normal/incap resource switch.
        if(panels->GetParent(part)!=display)panels->SetParent(part,display);
        panels->SetZPos(part,layer);panels->SetPos(part,bx-dx,by-dy);
        panels->SetSize(part,w,h);panels->SetVisible(part,true);
    };
    for(int i=0;i<8;i++){
        char tag[24];sprintf_s(tag,"CoopOwnFace%d",i);
        setImage(tag,actor==i+1,target,20500);
    }
    // Draw the B4B incap animation above the corrected portrait.
    setImage("CoopOwnDownSign",down,target,20501);
    ownVisible=actor!=0;
}
static void StopClock(){if(clockId){KillTimer(timerWindow,clockId);clockId=0;}}
static void ClearRoster(){used=0;local=0;ownFace=0;ownArm=0;l4d1Map=false;expires=0;}
static void ResetLive(){StopClock();ClearRoster();display.Hide();OwnPortrait(0);ApplyArms(0);}
// CareBar display bridge. This is intentionally independent of use-action
// properties: the game still owns movement, input, kit consumption and timing.
namespace CareBar {
static int ownerSlot, ownerUid, mode;
static double until;
static UINT_PTR watch;
static void Reset(){
    if(watch && timerWindow)KillTimer(timerWindow,watch);
    ownerSlot=ownerUid=mode=0; until=0; watch=0;
}
static void Visit(VPANEL p,int depth){
    if(!p || depth<0 || !panels->IsVisible(p))return;
    const char *name=panels->GetName(p);
    if(name && (!_stricmp(name,"HudProgressBar") || !_stricmp(name,"CHudProgressBar"))){
        for(int i=0,n=panels->GetChildCount(p);i<n;i++){
            VPANEL label=panels->GetChild(p,i);
            if(!label || !panels->IsVisible(label))continue;
            const char *id=panels->GetName(label);
            if(!id || _stricmp(id,"BarLabel"))continue;
            // Only the main label, never the healer name, bar, or icon.
            // Respect unrelated recipient actions (including a newly started
            // self heal) even while an old packet is still in flight.
            auto *get=new KeyValues("GetText");
            const bool readable=panels->RequestInfo(label,get);
            const wchar_t *current=get->GetWString("text",L"");
            const bool revive=!wcscmp(current,L"正在被队友救起") || !wcscmp(current,L"被救活") ||
                !_wcsicmp(current,L"Being revived") || !_wcsicmp(current,L"#L4D_progress_being_revived");
            const bool heal=!wcscmp(current,L"正在接受治疗") || !wcscmp(current,L"被治療") ||
                !_wcsicmp(current,L"Being healed") || !_wcsicmp(current,L"#L4D_progress_being_healed");
            const bool update=readable && (mode==1 ? revive : heal);
            get->deleteThis();
            if(!update)continue;
            auto *msg=new KeyValues("SetText");
            msg->SetString("text",mode==1?"#L4D_progress_being_healed":"#L4D_progress_being_revived");
            panels->SendMessage(label,msg,0);
            msg->deleteThis();
        }
        return;
    }
    for(int i=0,n=panels->GetChildCount(p);i<n;i++)Visit(panels->GetChild(p,i),depth-1);
}
static void Tick(){
    if(!mode || Plat_FloatTime()>=until || !engine || !view || !panels || !engine->IsInGame() ||
       engine->GetLocalPlayer()!=ownerSlot || engine->GetPlayerForUserID(ownerUid)!=ownerSlot){Reset();return;}
    Visit(view->GetPanel(PANEL_CLIENTDLL),9);
}
static void Receive(const CCommand& a){
    if(!engine || !engine->IsInGame() || a.ArgC()!=4)return;
    int slot,uid,kind;
    const char *s=a[1];if(!ReadInt(s,1,64,0,slot) || slot!=engine->GetLocalPlayer())return;
    s=a[2];if(!ReadInt(s,1,99999999,0,uid) || engine->GetPlayerForUserID(uid)!=slot)return;
    s=a[3];if(!ReadInt(s,0,2,0,kind))return;
    if(!kind){Reset();return;}
    ownerSlot=slot;ownerUid=uid;mode=kind;until=Plat_FloatTime()+0.60;
    if(!watch && timerWindow)watch=SetTimer(timerWindow,5,50,nullptr);
    Tick();
}
} // namespace CareBar
static ConCommand careBarCommand("coop_care_caption",CareBar::Receive,"Local recipient progress caption.",FCVAR_SERVER_CAN_EXECUTE);

static void LeaveLevel(){CareBar::Reset();
    slideCharges=-1;
#ifdef VNEXT_FRENZY_LOCK_R
    ReloadInput::Enable(false);
#endif
#ifdef COOP_MULTI_HUD
    Multi::Forget();
#endif
#ifdef COOP_HUD_TOGGLE
    CampaignHud::moved.clear();CampaignHud::stockHidden=CampaignHud::deadLocal=false;
#endif
    RestoreSlideCamera(true);
    StopSkillNotice();
    ClearRoster();
    ApplyArms(0);
    // Engine-owned panels may already be gone here. If the next level reuses
    // them, undo the changed layout once its client viewport is available.
    if(!display.HasLayout() && !ownVisible)StopClock();
}
static void Tick(){
    if(!engine || !clockId)return;
    if(!engine->IsInGame()){LeaveLevel();return;}
    RefreshSkillNotice();
    if(Plat_FloatTime()>=expires){ResetLive();return;}
    display.Refresh();OwnPortrait(ownFace);ApplyArms(ownArm);PaintExtraHud();
}
static LRESULT CALLBACK TimerWindowProc(HWND window,UINT message,WPARAM id,LPARAM data){
    if(message==WM_TIMER && id==5){CareBar::Tick();return 0;}if(message==WM_TIMER && id==2){ExpireSkillNotice();return 0;}
    if(message==WM_TIMER && id==3){if(engine && !engine->IsInGame() && !engine->IsConnected()){
        EnsureArmFallbackVpk();
#ifdef COOP_HUD_TOGGLE
        CampaignHud::hidden=false;
#endif
    }else if(!clockId)PaintExtraHud();return 0;}
    if(message==WM_TIMER && id==4){CheckSlideCameraWatchdog();return 0;}
    if(message==WM_TIMER && clockId && id==clockId){Tick();return 0;}
    return DefWindowProcW(window,message,id,data);
}
static bool CreateClockWindow(){
    auto instance=reinterpret_cast<HINSTANCE>(&__ImageBase);
    WNDCLASSW wc={};wc.hInstance=instance;wc.lpszClassName=timerClass;wc.lpfnWndProc=TimerWindowProc;
    if(!RegisterClassW(&wc))return false;
    timerWindow=CreateWindowExW(0,timerClass,L"",0,0,0,0,0,HWND_MESSAGE,nullptr,instance,nullptr);
    if(!timerWindow)UnregisterClassW(timerClass,instance);
    return timerWindow!=nullptr;
}
static void DestroyClockWindow(){
    RestoreSlideCamera(true);
    StopSkillNotice();
    StopClock();
    if(menuWatchId && timerWindow){KillTimer(timerWindow,menuWatchId);menuWatchId=0;}
    if(timerWindow){DestroyWindow(timerWindow);timerWindow=nullptr;UnregisterClassW(timerClass,reinterpret_cast<HINSTANCE>(&__ImageBase));}
}
static void Receive(const CCommand &a) {
    if(!engine || !engine->IsInGame() || a.ArgC()<2 || a.ArgC()>13)return;
    int target;const char *field=a[1];
    if(!ReadInt(field,1,64,0,target)||target!=engine->GetLocalPlayer())return;
    if(a.ArgC()==2){ResetLive();PaintExtraHud();return;}
    if(a.ArgC()<5)return;
    int face, arm, l4d1;
    field=a[2];if(!ReadInt(field,0,8,0,face))return;
    field=a[3];if(!ReadInt(field,0,4,0,arm))return;
    field=a[4];if(!ReadInt(field,0,1,0,l4d1))return;
    const int count=a.ArgC()-5;if(count==1)return;
    Member update[8];bool present[65]={};
    for(int i=0;i<count;i++) {
        if(!Decode(a[i+5],update[i])||present[update[i].entity])return;
        present[update[i].entity]=true;
    }
    if(count && !present[target])return;
    memcpy(roster,update,count*sizeof(Member));used=count;local=target;ownFace=face;ownArm=arm;l4d1Map=l4d1!=0;expires=Plat_FloatTime()+6.0;
    RefreshSkillNotice();display.Refresh();OwnPortrait(face);ApplyArms(arm);PaintExtraHud();if(!clockId)clockId=SetTimer(timerWindow,1,150,nullptr);
}
static void Status() { display.Stats();
#ifdef COOP_HUD_TOGGLE
    Msg("[coop_battle] toggle=%d autoHidden=%d dead=%d\n",int(CampaignHud::hidden),int(CampaignHud::stockHidden),int(CampaignHud::deadLocal));
#endif
    ConVar *tp = g_pCVar ? g_pCVar->FindVar("c_thirdpersonshoulder") : nullptr;
#ifdef COOP_MULTI_HUD
    if(auto root=view->GetPanel(PANEL_CLIENTDLL)){
        auto dump=[](auto&& self,VPANEL p,int depth)->void{
            if(!p||depth>8)return;
            const char* n=panels->GetName(p);
            if(n && (!strcmp(n,"HudMenu")||!strcmp(n,"CHudMenu")))Msg("[coop_menu] %s parent=%s z=%d\n",n,panels->GetName(panels->GetParent(p)),panels->GetZPos(p));
            if(n && (!strncmp(n,"CoopSlide",9)||!strcmp(n,"digits6")||strstr(n,"WeaponSelection")||!strcmp(n,"CoopOwnItem3")||!strcmp(n,"CoopOwnItemBg")||!strcmp(n,"CHudLocalPlayerDisplay")||!strcmp(n,"CItemPickupPanel")||!strcmp(n,"Arc-ai")||!strcmp(n,"CoopMultiRightBg8")||!strcmp(n,"CHudTeamDisplay")||!strncmp(n,"time_",5)||!strcmp(n,"digits5"))){
                int x,y,w,h;panels->GetAbsPos(p,x,y);panels->GetSize(p,w,h);
                Msg("[coop_layout] %s parent=%s visible=%d/%d xy=%d,%d wh=%d,%d\n",n,panels->GetName(panels->GetParent(p)),int(panels->IsVisible(p)),int(VisibleBranch(p)),x,y,w,h);
            }
            for(int j=0;j<panels->GetChildCount(p);j++)self(self,panels->GetChild(p,j),depth+1);
        };
        Msg("[coop_slide] charges=%d\n",slideCharges);
        Msg("[coop_multi] active=%d mask=%d selected=%d pickupHook=%d privateCuesSuppressed=%u\n",int(Multi::active),Multi::mask,Multi::selected,int(Multi::PackPickup::slot!=nullptr),Multi::PackPickup::suppressed);
        dump(dump,root,0);
    }
#endif
    Msg("[coop_team] self=%d roster=%d paints=%d ownFace=%d ownArm=%d armFallback=%d keys=%d:%d/%d slideCam=%d/%d",
        local,used,rendered,ownFace,ownArm,int(armVpkMounted),int(localKeysReported),reportedSlide,reportedCarry,
        int(slideAutoThird),tp?int(tp->GetBool()):-1);
    Msg(" motionCamera=%d/%d", int(motionCamExpiry[MotionSlide] != 0.0), int(motionCamExpiry[MotionMantle] != 0.0));
    for(int i=0;i<used;i++)if(roster[i].entity!=local)Msg(" %d/%d:%d+%d:%d:%d,%d,%d",roster[i].entity,roster[i].character,
        roster[i].health,roster[i].temp,roster[i].state,roster[i].throwable,roster[i].medical,roster[i].pills);
    Msg("\n");
}
static ConCommand receive("coop_team_state",Receive,"Receive a survivor roster from the co-op host.",FCVAR_SERVER_CAN_EXECUTE);
static ConCommand reportLocalKeys("coop_report_local_keys",ReportLocalKeys,"Report this client's local slide/carry key configs to the co-op host.",FCVAR_SERVER_CAN_EXECUTE);
static ConCommand slideCamCmd("coop_slide_cam",SlideCamCommand,"Temporarily switch first-person camera to third-person during quick slide.",FCVAR_SERVER_CAN_EXECUTE);
static ConCommand mantleCamCmd("coop_mantle_cam",MantleCamCommand,"Temporarily switch the targeted local player's camera while climbing.",FCVAR_SERVER_CAN_EXECUTE);
static ConCommand status("coop_team_hud_status",Status,"Report this client's displayed roster.");
class TeamHUD final: public IServerPluginCallbacks {
public:
    bool Load(CreateInterfaceFn factory,CreateInterfaceFn) override {
        engine=(IVEngineClient*)factory(VENGINE_CLIENT_INTERFACE_VERSION,nullptr);view=(IEngineVGui*)factory(VENGINE_VGUI_VERSION,nullptr);
        panels=(vgui::IPanel*)factory("VGUI_Panel009",nullptr);
        matSystem=factory("VMaterialSystem080",nullptr);
        if(!matSystem){
            HMODULE mod=GetModuleHandleW(L"materialsystem.dll");
            auto create=mod?reinterpret_cast<CreateInterfaceFn>(GetProcAddress(mod,"CreateInterface")):nullptr;
            if(create)matSystem=create("VMaterialSystem080",nullptr);
        }
        fileSystem=factory("VFileSystem018",nullptr);
        if(!engine||!view||!panels)return false;
        ConnectTier1Libraries(&factory,1);
        if(!g_pCVar || !CreateClockWindow()){DisconnectTier1Libraries();return false;}
        EnsureArmFallbackVpk();
        menuWatchId=SetTimer(timerWindow,3,1000,nullptr);
        drawHud=g_pCVar->FindVar("cl_drawhud");hideHud=g_pCVar->FindVar("hidehud");ConVar_Register();return true;
    }
    // During engine shutdown VGUI and MaterialSystem may already be torn down.
    void Unload() override{
#ifdef VNEXT_FRENZY_LOCK_R
        ReloadInput::Enable(false);
#endif
#ifdef COOP_MULTI_HUD
        Multi::Forget();
        Multi::PackPickup::Unhook();
#endif
        CareBar::Reset();DestroyClockWindow();ClearRoster();ReleaseArmFallbackVpk();gameModDir.clear();localKeysReported=false;armsModified=false;matSystem=nullptr;engine=nullptr;view=nullptr;panels=nullptr;ConVar_Unregister();DisconnectTier1Libraries();}
    void GameFrame(bool) override{} void Pause() override{} void UnPause() override{}
    const char* GetPluginDescription() override{return "Co-op team HUD, B4B, arms, key isolation and slide cam 2.6";}
    void LevelInit(const char*) override{EnsureArmFallbackVpk();LeaveLevel();} void LevelShutdown() override{LeaveLevel();}
    void ServerActivate(edict_t*,int,int) override{} void ClientActive(edict_t*) override{} void ClientDisconnect(edict_t*) override{}
    void ClientPutInServer(edict_t*,const char*) override{} void SetCommandClient(int) override{} void ClientSettingsChanged(edict_t*) override{}
    PLUGIN_RESULT ClientConnect(bool*,edict_t*,const char*,const char*,char*,int) override{return PLUGIN_CONTINUE;}
    PLUGIN_RESULT ClientCommand(edict_t*,const CCommand&) override{return PLUGIN_CONTINUE;}
    PLUGIN_RESULT NetworkIDValidated(const char*,const char*) override{return PLUGIN_CONTINUE;}
    void OnQueryCvarValueFinished(QueryCvarCookie_t,edict_t*,EQueryCvarValueStatus,const char*,const char*) override{}
};
static TeamHUD plugin;
extern "C" __declspec(dllexport) void *CreateInterface(const char *name,int *result) {
    bool ok=!strcmp(name,INTERFACEVERSION_ISERVERPLUGINCALLBACKS);if(result)*result=ok?0:1;
    return ok?static_cast<IServerPluginCallbacks*>(&plugin):nullptr;
}
