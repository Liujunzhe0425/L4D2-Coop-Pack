#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdlib>
#include <cstring>
#include "cdll_int.h"
#include "ienginevgui.h"
#include "vgui/IPanel.h"
#include "engine/iserverplugin.h"
#include "icvar.h"
#include "tier1/tier1.h"
#include "tier1/convar.h"

static IVEngineClient *engine;
static IEngineVGui *view;
static vgui::IPanel *panels;
static int primaryIndex;
static double expires[2];
static UINT_PTR clockId;
static bool diagnostics;
static const char* const imageNames[]={"CoopMarkerhit","CoopMarkerhit_head","CoopMarkerkill","CoopMarkerheadshot"};
// Each marker has its own reserved Z order in our resource. Cache index paths,
// never panel pointers, so a HUD reload cannot leave a dangling panel reference.
struct Route { int depth; int indices[14]; };
static Route routes[2][4];
static bool Locate(vgui::VPANEL p,int z,Route &r,int depth,int &budget) {
    if (!p||depth>=14||--budget<0) return false;
    if (panels->GetZPos(p)==z) {r.depth=depth;return true;}
    for(int i=0;i<panels->GetChildCount(p);++i) {
        r.indices[depth]=i;
        if(Locate(panels->GetChild(p,i),z,r,depth+1,budget))return true;
    }
    return false;
}
static vgui::VPANEL Root(int slot) {
    auto client=view->GetPanel(PANEL_CLIENTDLL);
    if(!client||panels->GetChildCount(client)<2)return 0;
    auto a=panels->GetChild(client,0), b=panels->GetChild(client,1);
    int ax,ay,bx,by;panels->GetPos(a,ax,ay);panels->GetPos(b,bx,by);
    // The second player occupies the lower or right viewport. Only the primary
    // root paints in normal online play. Retail creates that root second.
    if(ay<by||(ay==by&&ax<bx))return slot?b:a;
    if(by<ay||(by==ay&&bx<ax))return slot?a:b;
    return slot?a:b;
}
static vgui::VPANEL Resolve(int slot,int kind) {
    const int z=17041+kind;
    Route &r=routes[slot][kind]; auto root=Root(slot),p=root;
    for(int i=0;p&&i<r.depth;i++){
        int j=r.indices[i];
        p=j>=0&&j<panels->GetChildCount(p)?panels->GetChild(p,j):0;
    }
    if(p&&panels->GetZPos(p)==z) return p;
    int budget=6000;r.depth=0;
    if(!Locate(root,z,r,0,budget))return 0;
    p=root;for(int i=0;i<r.depth;++i)p=panels->GetChild(p,r.indices[i]);
    return p;
}
static void Display(int slot,int kind) {
    for(int i=0;i<4;++i){auto p=Resolve(slot,i);if(p){
        auto root=Root(slot);
        if(panels->GetParent(p)!=root)panels->SetParent(p,root);
        int rw,rh,pw,ph;panels->GetSize(root,rw,rh);panels->GetSize(p,pw,ph);
        if(rw>0&&rh>0&&pw>0&&ph>0)panels->SetPos(p,(rw-pw)/2,(rh-ph)/2);
        panels->SetVisible(p,kind==i+1);
    }}
}
static void StopClock(){if(clockId){KillTimer(NULL,clockId);clockId=0;}}
static void CALLBACK Expire(HWND,UINT,UINT_PTR,DWORD) {
    double now=Plat_FloatTime();
    for(int s=0;s<2;++s)if(expires[s] && now>=expires[s]){Display(s,0);expires[s]=0;}
    if(!expires[0]&&!expires[1])StopClock();
}
static void Reset(){StopClock();for(int s=0;s<2;++s){if(expires[s]&&panels&&view)Display(s,0);expires[s]=0;}primaryIndex=0;}
static bool Number(const char* str,int lo,int hi,int& value) {
    char *end=NULL; long n=strtol(str,&end,10);
    if (end==str||*end||n<lo||n>hi) return false;
    value=(int)n;return true;
}
static void Receive(const CCommand &a) {
    int target,kind,ms,sound;
    if (!engine || !engine->IsInGame() || a.ArgC()!=5 ||
        !Number(a[1],1,64,target) || !Number(a[2],0,4,kind) ||
        !Number(a[3],0,5000,ms) || !Number(a[4],0,4,sound)) return;
    auto primary=Root(0),secondary=Root(1);
    if (!primary) return;
    int px=0,py=0,sx=0,sy=0;
    panels->GetPos(primary,px,py);
    if (secondary) panels->GetPos(secondary,sx,sy);
    bool split=secondary && (px!=sx || py!=sy);
    if (!split || !primaryIndex) primaryIndex=engine->GetLocalPlayer();
    if (!split && target!=primaryIndex) return;
    int slot=split && target!=primaryIndex?1:0;
    if (kind && ms) {
        expires[slot]=Plat_FloatTime()+ms/1000.0;
        if(!clockId)clockId=SetTimer(NULL,0,16,Expire);
        Display(slot,kind);
    }
    if(diagnostics) Msg("[coop_hit] target=%d primary=%d slot=%d kind=%d ms=%d sound=%d\n",target,primaryIndex,slot,kind,ms,sound);
}
static void Status() {
    diagnostics=true;
    Msg("[coop_hit] local=%d primary=%d\n",engine?engine->GetLocalPlayer():0,primaryIndex);
    for(int k=0;k<2;++k) {
        Msg("[coop_hit] slot=%d",k);
        for(int i=0;i<4;++i){auto p=Resolve(k,i);int x=0,y=0,w=0,h=0;if(p){panels->GetAbsPos(p,x,y);panels->GetSize(p,w,h);}
          Msg(" %s=%d(%d,%d %dx%d)",imageNames[i],p?(int)panels->IsVisible(p):-1,x,y,w,h);}
        Msg("\n");
    }
}
static ConCommand received("coop_hit_event",Receive,"Draw this survivor's co-op HUD marker.",FCVAR_SERVER_CAN_EXECUTE);
static ConCommand status("coop_hit_status",Status,"Inspect private marker panels until the next map.");
class PrivateHUD : public IServerPluginCallbacks {
public:
 bool Load(CreateInterfaceFn factory,CreateInterfaceFn) override {
    engine=(IVEngineClient*)factory(VENGINE_CLIENT_INTERFACE_VERSION,NULL);
    view=(IEngineVGui*)factory(VENGINE_VGUI_VERSION,NULL);
    const HMODULE mod=GetModuleHandleW(L"vgui2.dll");
    auto vf=mod?(CreateInterfaceFn)GetProcAddress(mod,"CreateInterface"):NULL;
    panels=vf?(vgui::IPanel*)vf(VGUI_PANEL_INTERFACE_VERSION,NULL):NULL;
    if (!engine||!panels||!view ) return false;
    ConnectTier1Libraries(&factory,1); if(!g_pCVar) return false;
    ConVar_Register(); return true;
 }
 void Unload() override { Reset(); ConVar_Unregister(); DisconnectTier1Libraries(); engine=NULL; }
 void GameFrame(bool) override { if(engine && engine->IsInGame() && !primaryIndex) primaryIndex=engine->GetLocalPlayer();
        if(!clockId&&(expires[0]||expires[1]))Expire(NULL,0,0,0); }
 const char *GetPluginDescription() override {return "Co-op private hit feedback 1.0";}
 void LevelInit(const char*) override {Reset();diagnostics=false;}
 void LevelShutdown() override {Reset();}
 void Pause() override {} void UnPause() override {}
 void ServerActivate(edict_t*,int,int) override {}
 void ClientActive(edict_t*) override {} void ClientDisconnect(edict_t*) override {}
 void ClientPutInServer(edict_t*,const char*) override {} void SetCommandClient(int) override {}
 void ClientSettingsChanged(edict_t*) override {}
 PLUGIN_RESULT ClientConnect(bool*,edict_t*,const char*,const char*,char*,int) override {return PLUGIN_CONTINUE;}
 PLUGIN_RESULT ClientCommand(edict_t*,const CCommand&) override {return PLUGIN_CONTINUE;}
 PLUGIN_RESULT NetworkIDValidated(const char*,const char*) override {return PLUGIN_CONTINUE;}
 void OnQueryCvarValueFinished(QueryCvarCookie_t,edict_t*,EQueryCvarValueStatus,const char*,const char*) override {}
};
static PrivateHUD hud;
extern "C" __declspec(dllexport) void *CreateInterface(const char *name,int *result) {
 bool ok=!strcmp(name,INTERFACEVERSION_ISERVERPLUGINCALLBACKS);
 if(result)*result=ok?0:1;
 return ok?static_cast<IServerPluginCallbacks*>(&hud):NULL;
}
