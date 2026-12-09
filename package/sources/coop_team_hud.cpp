#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cwchar>
#include <cstring>
#include <cstdlib>
#include <algorithm>
#include <string>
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

static ConVar *drawHud, *hideHud;
extern "C" IMAGE_DOS_HEADER __ImageBase;
static constexpr wchar_t timerClass[]=L"CoopPackTeamHudTimer";
static HWND timerWindow;
static UINT_PTR clockId;
static double expires;
static int local, used;
struct Member { int entity,character,health,temp,state,throwable,medical,pills; };
static Member roster[8];

static int rendered;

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
    return ReadInt(p,1,64,',',m.entity) && ReadInt(p,0,7,',',m.character) &&
        ReadInt(p,0,999,',',m.health) && ReadInt(p,0,999,',',m.temp) && ReadInt(p,0,2,',',m.state) &&
        ReadInt(p,0,9,',',m.throwable) && ReadInt(p,0,9,',',m.medical) && ReadInt(p,0,9,0,m.pills);
}
static VPANEL FindNamed(VPANEL root,const char* name,int remaining);
static VPANEL VisibleLocal(VPANEL root,int depth);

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

#include "native_roster.inc"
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
static void LeaveLevel(){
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
    display.Refresh();OwnPortrait(ownFace);ApplyArms(ownArm);
}
static LRESULT CALLBACK TimerWindowProc(HWND window,UINT message,WPARAM id,LPARAM data){
    if(message==WM_TIMER && id==2){ExpireSkillNotice();return 0;}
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
    StopSkillNotice();
    StopClock();
    if(timerWindow){DestroyWindow(timerWindow);timerWindow=nullptr;UnregisterClassW(timerClass,reinterpret_cast<HINSTANCE>(&__ImageBase));}
}
static void Receive(const CCommand &a) {
    if(!engine || !engine->IsInGame() || a.ArgC()<2 || a.ArgC()>13)return;
    int target;const char *field=a[1];
    if(!ReadInt(field,1,64,0,target)||target!=engine->GetLocalPlayer())return;
    if(a.ArgC()==2){ResetLive();return;}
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
    RefreshSkillNotice();display.Refresh();OwnPortrait(face);ApplyArms(arm);if(!clockId)clockId=SetTimer(timerWindow,1,150,nullptr);
}
static void Status() { display.Stats();
    Msg("[coop_team] self=%d roster=%d paints=%d ownFace=%d ownArm=%d",local,used,rendered,ownFace,ownArm);
    for(int i=0;i<used;i++)if(roster[i].entity!=local)Msg(" %d/%d:%d+%d:%d:%d,%d,%d",roster[i].entity,roster[i].character,
        roster[i].health,roster[i].temp,roster[i].state,roster[i].throwable,roster[i].medical,roster[i].pills);
    Msg("\n");
}
static ConCommand receive("coop_team_state",Receive,"Receive a survivor roster from the co-op host.",FCVAR_SERVER_CAN_EXECUTE);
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
        if(!engine||!view||!panels)return false;
        ConnectTier1Libraries(&factory,1);
        if(!g_pCVar || !CreateClockWindow()){DisconnectTier1Libraries();return false;}
        drawHud=g_pCVar->FindVar("cl_drawhud");hideHud=g_pCVar->FindVar("hidehud");ConVar_Register();return true;
    }
    // During engine shutdown VGUI and MaterialSystem may already be torn down.
    void Unload() override{DestroyClockWindow();ClearRoster();armsModified=false;matSystem=nullptr;engine=nullptr;view=nullptr;panels=nullptr;ConVar_Unregister();DisconnectTier1Libraries();}
    void GameFrame(bool) override{} void Pause() override{} void UnPause() override{}
    const char* GetPluginDescription() override{return "Co-op team HUD, B4B and arms 2.3";}
    void LevelInit(const char*) override{LeaveLevel();} void LevelShutdown() override{LeaveLevel();}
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
