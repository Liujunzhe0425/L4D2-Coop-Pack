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
// show_menu is a native client-side menu. Z only sorts siblings: a menu
// inside a low viewport cannot cover a card in a higher, parallel viewport.
// Never reparent a menu (input, clipping and layout belong to the engine).
namespace AdminLayer {
static constexpr int MenuZ=32000;
static bool MenuId(const char *s){
    return s && (!_stricmp(s,"HudMenu") || !_stricmp(s,"CHudMenu")
        || !_stricmp(s,"ClientMenu") || !_stricmp(s,"CClientMenu"));
}
struct Lift { VPANEL panel,parent; int oldZ,newZ; std::string name; bool live,needed; };
static std::vector<Lift> lifted;
struct Snapshot {
    std::vector<VPANEL> menus,targets;
    void Scan(VPANEL p,int depth,bool active,bool report){
        if(!p || depth>12)return;
        const char* n=panels->GetName(p);if(!n)n="";
        active=active && panels->IsVisible(p);
        for(auto &a:lifted)if(a.panel==p && a.parent==panels->GetParent(p) && a.name==n)a.live=true;
        if(!active && !report && lifted.empty())return;
        bool card=!strncmp(n,"CoopB4BCard",11) || !strncmp(n,"CoopNative",10);
        bool anchor=!strcmp(n,"CHudTeamDisplay") || !strcmp(n,"CHudLocalPlayerDisplay");
        if(active && (anchor || card))targets.push_back(p);
        if(card && !report)return;
        const char *cls=panels->GetClassName(p);
        bool menu=MenuId(n) || MenuId(cls);
        if(menu && active)menus.push_back(p);
        if(report && (menu || anchor || strstr(n,"Menu") || (cls && strstr(cls,"Menu")))){
            Msg("[coop_admin] active=%d menu=%d class=%s path=",int(active),int(menu),cls?cls:"?");
            for(auto q=p;q;q=panels->GetParent(q)){
                auto label=panels->GetName(q);
                Msg("%s(%d)/",label?label:"?",panels->GetZPos(q));
            }
            Msg("\n");
        }
        for(int i=0,nc=panels->GetChildCount(p);i<nc;++i)Scan(panels->GetChild(p,i),depth+1,active,report);
    }
};
static void Above(VPANEL branch,VPANEL other){
    const int competitor=panels->GetZPos(other);
    const int z=panels->GetZPos(branch);
    for(auto& a:lifted)if(a.live && a.panel==branch){
        a.needed=true;
        if(z!=a.newZ)a.oldZ=z;
        if(z<=competitor){
            a.newZ=(std::min)(32767,competitor+1);
            panels->SetZPos(branch,a.newZ);
            panels->MoveToFront(branch);
        }else a.newZ=z;
        return;
    }
    if(z>competitor)return;
    const char* name=panels->GetName(branch);
    const int dest=(std::min)(32767,competitor+1);
    lifted.push_back({branch,panels->GetParent(branch),z,dest,name?name:"",true,true});
    panels->SetZPos(branch,dest);
    panels->MoveToFront(branch);
}
static void Update(VPANEL root){
    for(auto& a:lifted)a.live=a.needed=false;
    Snapshot s;s.Scan(root,0,true,false);
    // Do not reorder children from inside a GetChild() loop. Hidden copies
    // of the same menu can follow the active one in the same viewport.
    for(auto menu:s.menus){
        if(panels->GetZPos(menu)<MenuZ)panels->SetZPos(menu,MenuZ);
        auto parent=panels->GetParent(menu);
        int n=panels->GetChildCount(parent);
        if(n && panels->GetChild(parent,n-1)!=menu)panels->MoveToFront(menu);
        for(auto target:s.targets){
            // Ascend until we have siblings, never raise the whole client
            // tree against GameUI, Steam overlays or the console.
            VPANEL m=menu,t=target;
            int dm=0,dt=0;
            for(auto p=m;p && p!=root;p=panels->GetParent(p))++dm;
            for(auto p=t;p && p!=root;p=panels->GetParent(p))++dt;
            while(dm>dt){m=panels->GetParent(m);--dm;}
            while(dt>dm){t=panels->GetParent(t);--dt;}
            while(m && t && panels->GetParent(m)!=panels->GetParent(t)){
                m=panels->GetParent(m);t=panels->GetParent(t);
            }
            if(m && t && m!=t && m!=menu && m!=root)Above(m,t);
        }
    }
    for(auto& a:lifted)if(a.live && !a.needed && panels->GetZPos(a.panel)==a.newZ)
        panels->SetZPos(a.panel,a.oldZ);
    lifted.erase(std::remove_if(lifted.begin(),lifted.end(),[](const Lift& a){return !a.live || !a.needed;}),lifted.end());
}
static void Report(){
    if(!view || !panels || !engine || !engine->IsInGame())return;
    Snapshot s;s.Scan(view->GetPanel(PANEL_CLIENTDLL),0,true,true);
    Msg("[coop_admin] activeMenus=%d targets=%d lifted=%d Khidden=%d\n",int(s.menus.size()),int(s.targets.size()),int(lifted.size()),int(hidden));
}
static ConCommand status("coop_admin_layer_status",Report,"Report native menu and HUD stacking.");
}

static bool Sync(bool dead){
    deadLocal=dead;
    if(!engine || !engine->IsInGame() || !view || !panels){stockHidden=false;return hidden;}
    auto root=view->GetPanel(PANEL_CLIENTDLL);
    const bool b4b=FindNamed(FindNamed(root,"CHudVote",5),"CoopB4BStyle",1)!=0;
    if(b4b || !AdminLayer::lifted.empty())AdminLayer::Update(root);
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
