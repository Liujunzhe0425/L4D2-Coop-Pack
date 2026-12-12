// Keep the engine's visibility state. Move only the listed panels while hidden,
// then put each live panel back where its own layout last placed it.
namespace CampaignHud {
static bool hidden, lastChoice, stockHidden, deadLocal;
struct Moved { VPANEL panel; int x; };
static std::vector<Moved> moved;
static constexpr int Away=-30000;
static bool HasStockWeapons(VPANEL p,int depth){
    if(!p || depth<0 || !panels->IsVisible(p))return false;
    const char *name=panels->GetName(p);
    if(name && !strcmp(name,"HudWeaponSelection"))return true;
    for(int i=0;i<panels->GetChildCount(p);++i)
        if(HasStockWeapons(panels->GetChild(p,i),depth-1))return true;
    return false;
}
// show_menu (including the Chinese Admin Menu) uses the native viewport HudMenu.
// B4B mounts roster pieces on that same viewport at 21000+, above the stock z=1.
// Raise each viewport's menu, not its parent, without changing focus or visibility.
// SetZPos reorders siblings; defer each change until that sibling scan has ended.
static constexpr int MenuZ = 32000;
static void RaiseMenus(VPANEL parent,int depth){
    if(!parent || depth<=0)return;
    VPANEL menu=0;
    for(int i=0,n=panels->GetChildCount(parent);i<n;++i){
        VPANEL child=panels->GetChild(parent,i);
        if(!child)continue;
        const char *name=panels->GetName(child);
        if(name && (!strcmp(name,"HudMenu") || !strcmp(name,"CHudMenu")))menu=child;
        else if(depth>1 && panels->GetChildCount(child)>0)RaiseMenus(child,depth-1);
    }
    if(menu && panels->GetZPos(menu)<MenuZ)panels->SetZPos(menu,MenuZ);
}
static bool Sync(bool dead){
    deadLocal=dead;
    if(!engine || !engine->IsInGame() || !view || !panels){stockHidden=false;return hidden;}
    auto root=view->GetPanel(PANEL_CLIENTDLL);
    const bool b4b=FindNamed(FindNamed(root,"CHudVote",5),"CoopB4BStyle",1)!=0;
    if(b4b)RaiseMenus(root,5);
    stockHidden=b4b && (deadLocal || !HasStockWeapons(root,7) || (drawHud&&!drawHud->GetBool()) || (hideHud && (hideHud->GetInt()&12)));
    return hidden || stockHidden;
}
static void Walk(VPANEL p,bool pickup,int depth,bool suppress){
    if(!p || depth>12)return;
    const char* n=panels->GetName(p);
    if(!n)n="";
    bool managed=!strcmp(n,"CHudLocalPlayerDisplay")||!strcmp(n,"CHudTeamDisplay")||!strcmp(n,"HudWeaponSelection")
        ||!strncmp(n,"CoopOwnFace",11)||!strcmp(n,"CoopOwnDownSign")||!strncmp(n,"CoopOwnItem",11)
        ||!strncmp(n,"CoopB4BCard",11)||!strncmp(n,"CoopB4BItemBg",13)||!strncmp(n,"CoopNative",10)||!strncmp(n,"CoopMultiRight",14)||!strncmp(n,"CoopSlide",9)
        ||(pickup&&(!strcmp(n,"digits5")||!strcmp(n,"digits6")||!strcmp(n,"digits7")||!strcmp(n,"Arc-ai")||!strncmp(n,"time_",5)));
    if(managed){
        int x,y;panels->GetPos(p,x,y);
        auto i=std::find_if(moved.begin(),moved.end(),[p](const Moved& item){return item.panel==p;});
        if(suppress && x!=Away){
            if(i==moved.end())moved.push_back({p,x});else i->x=x;
            panels->SetPos(p,Away,y);
        }else if(!suppress && x==Away && i!=moved.end())panels->SetPos(p,i->x,y);
        return;
    }
    pickup=pickup||!strcmp(n,"CItemPickupPanel");
    for(int i=0;i<panels->GetChildCount(p);i++)Walk(panels->GetChild(p,i),pickup,depth+1,suppress);
}
static void Paint(){
    const bool suppress=hidden||stockHidden;
    if((!suppress && moved.empty())||!engine||!engine->IsInGame()||!view||!panels)return;
    auto root=view->GetPanel(PANEL_CLIENTDLL);
    if(!FindNamed(FindNamed(root,"CHudVote",5),"CoopB4BStyle",1))return;
    Walk(root,false,0,suppress);
    if(!suppress)moved.clear();
}
static void Toggle(){if(engine&&engine->IsInGame()){lastChoice=hidden=!hidden;Paint();}}
static void Reset(const CCommand &args){
    if(args.ArgC()==2 && !strcmp(args[1],"resume"))hidden=lastChoice;
    else hidden=lastChoice=false;
    // Apply on the next regular HUD frame, never during level initialization.
}
static ConCommand toggle("coop_toggle_hud",Toggle,"Toggle the B4B HUD.");
static ConCommand reset("coop_hud_reset",Reset,"Restore the B4B HUD for a new campaign.",FCVAR_SERVER_CAN_EXECUTE);
}
