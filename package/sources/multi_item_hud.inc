// Client resources and input proxy for a server that has sent this client's nine-bit bag.
namespace Multi {
static bool active;
#include "private_pickup.inc"
static int mask, selected=-1;
static VPANEL right[5][9], own[9], ownBg, cardBg[7], weaponPanel;
static int originalTall, clippedTall;
static const char *const keys[]={"slot3","slot4","slot5","invnext","invprev"};
static const char *const actions[]={"slot3","slot4","slot5","next","prev"};
static ConCommand *original[5];
static void Key(const CCommand &args) {
    for(int i=0;i<5;++i) if(!_stricmp(keys[i],args[0])){
        if(active && engine && engine->IsInGame()){
            char cmd[40];sprintf_s(cmd,"coop_inv_cmd %s",actions[i]);engine->ServerCmd(cmd,true);
        } else if(original[i]) original[i]->Dispatch(args);
        return;
    }
}
static ConCommand k3("slot3",Key,"",FCVAR_UNREGISTERED), k4("slot4",Key,"",FCVAR_UNREGISTERED),
    k5("slot5",Key,"",FCVAR_UNREGISTERED), kn("invnext",Key,"",FCVAR_UNREGISTERED),kp("invprev",Key,"",FCVAR_UNREGISTERED);
static ConCommand *const proxies[]={&k3,&k4,&k5,&kn,&kp};
static void Keys(bool enable){
    if(!g_pCVar)return;
    for(int i=0;i<5;i++){
        if(enable && !original[i]){
            auto cmd=g_pCVar->FindCommand(keys[i]);if(!cmd || cmd==proxies[i])continue;
            original[i]=cmd;g_pCVar->UnregisterConCommand(cmd);g_pCVar->RegisterConCommand(proxies[i]);
        }else if(!enable && original[i]){
            g_pCVar->UnregisterConCommand(proxies[i]);g_pCVar->RegisterConCommand(original[i]);original[i]=nullptr;
        }
    }
}
static void Receive(const CCommand &a){
    if(!engine || !engine->IsInGame() || a.ArgC()!=4)return;
    int who,m,b=-1;const char *p=a[1];if(!ReadInt(p,1,64,0,who)||who!=engine->GetLocalPlayer())return;
    p=a[2];if(!ReadInt(p,0,511,0,m))return;
    p=a[3];if(strcmp(p,"-1") && !ReadInt(p,0,8,0,b))return;
    if(!active){Keys(true);PackPickup::Hook();}
    active=true;mask=m;selected=b;
}
static ConCommand receive("coop_multi_hud",Receive,"Receive local supplies.",FCVAR_SERVER_CAN_EXECUTE);
static void Forget(){
    Keys(false);active=false;mask=0;selected=-1;weaponPanel=0;originalTall=clippedTall=0;
    memset(right,0,sizeof(right));memset(own,0,sizeof(own));memset(cardBg,0,sizeof(cardBg));ownBg=0;
}
static VPANEL Resolve(VPANEL parent,VPANEL root,const char* name){
    auto p=FindNamed(parent,name,1);return p?p:FindNamed(root,name,8);
}
static void Draw(VPANEL p,VPANEL parent,int z,int x,int y,int w,int h,bool on){
    if(!p)return;
    if(on){
        if(panels->GetParent(p)!=parent)panels->SetParent(p,parent);
        panels->SetPos(p,x,y);panels->SetSize(p,w,h);panels->SetZPos(p,z);
    }
    panels->SetVisible(p,on);
}
static void Paint(bool hidden) {
    if(!engine||!engine->IsInGame()||!view||!panels)return;
    auto root=view->GetPanel(PANEL_CLIENTDLL),team=FindStock(root,0);
    if(!team)return;
    auto parent=panels->GetParent(team);
    if(!parent)return;
    auto me=VisibleLocal(root,5);
    if(me)parent=panels->GetParent(me);
    auto wp=FindNamed(parent,"HudWeaponSelection",1);
    const bool b4b=FindNamed(FindNamed(root,"CHudVote",5),"CoopB4BStyle",1)!=0;
    const bool use=active && b4b;
    if(wp && wp==weaponPanel && !use){
        int w,h;panels->GetSize(wp,w,h);if(h==clippedTall)panels->SetSize(wp,w,originalTall);
        weaponPanel=0;
    }
    int width,height;panels->GetSize(parent,width,height);
    auto s=[height](int v){return MulDiv(v,height,480);};
    if(b4b && me && (ownBg || FindNamed(FindNamed(root,"CHudVote",5),"CoopOwnItemBg",1))){
        int mx,my;panels->GetPos(me,mx,my);
        int anchor=height-s(use?103:90);
        if(my!=anchor)panels->SetPos(me,mx,anchor);
        auto localPanel=FindNamed(me,"LocalPlayer",1);
        const char* slots[]={"IconForSlot_Grenade","IconForSlot_First_Aid","IconForSlot_Pills"};
        for(int i=0;i<3;i++)if(auto icon=FindNamed(localPanel,slots[i],1)){
            int x,y;panels->GetPos(icon,x,y);
            if(use && x>-10000)panels->SetPos(icon,-24000,y);
            if(!use && x<-10000)panels->SetPos(icon,s(138+10*i),y);
        }
    }
    if(!use && !ownBg)return;
    if(use && wp){
        int x,y,w,h;panels->GetPos(wp,x,y);panels->GetSize(wp,w,h);
        if(weaponPanel!=wp || h!=clippedTall)originalTall=h;
        weaponPanel=wp;clippedTall=(std::min)(originalTall,(std::max)(1,s(382)-y));
        if(h!=clippedTall)panels->SetSize(wp,w,clippedTall);
    }
    if(use){
        // Prefer panels already mounted in this viewport. A level change clears the handles.
        if(!ownBg){
            ownBg=Resolve(parent,root,"CoopOwnItemBg");
            if(!ownBg)return;
            static const char *const modes[]={"Bg","SelBg","Grey","White","Blue"};
            for(int b=0;b<9;b++){
                char n[48];sprintf_s(n,"CoopOwnItem%d",b);own[b]=Resolve(parent,root,n);
                for(int k=0;k<5;k++){sprintf_s(n,"CoopMultiRight%s%d",modes[k],b);right[k][b]=Resolve(parent,root,n);}
            }
            for(int j=0;j<7;j++){char n[32];sprintf_s(n,"CoopB4BItemBg%d",j);cardBg[j]=Resolve(parent,root,n);}
        }
    }
    const bool show=use&&!hidden&&(!drawHud || drawHud->GetBool())&&(!hideHud||!(hideHud->GetInt()&12));
    // Mirrors the real weapon panel, not merely player/bag availability. During
    // intro/outro cameras, spectating, or other stock suppression, the overlay
    // cannot outlive its native counterpart. Stock weapon layout itself is unchanged.
    const bool showRight=show && wp && VisibleBranch(wp);
    int ownX=0,ownY=0,px=0,py=0;
    if(me){panels->GetAbsPos(me,ownX,ownY);panels->GetAbsPos(parent,px,py);}
    int count=0;
    for(int b=0;b<9;b++){
        int group=b<3?0:b<7?1:2, end=group==0?3:group==1?7:9;
        // Match B4B HudWeaponSelection: IconSize=24, aligned to its stock column.
        const int cell=s(24), gap=s(2);
        int x=width-s(20)-cell-(end-1-b)*(cell+gap),y=s(385)+group*(cell+gap);
        bool held=(mask&(1<<b))!=0,current=held&&b==selected;
        for(int k=0;k<5;k++)
            Draw(right[k][b],parent,24000+(k>=2),x,y,cell,cell,showRight && (k==(current?1:0)||k==(current?4:held?3:2)));
        Draw(own[b],parent,24001,ownX-px+s(17+count*15),ownY-py+s(78),s(12),s(12),show&&me&&held);
        if(held)count++;
    }
    Draw(ownBg,parent,24000,ownX-px+s(16),ownY-py+s(77),s(count*15),s(14),show&&me&&count>0);
}
static void CardRow(int card,VPANEL parent,int x,int y,int height,int count){
    Draw(cardBg[card],parent,NativeZ+1450,x+MulDiv(11,height,480),y+MulDiv(61,height,480),
        MulDiv((count*27+1)/2,height,480),MulDiv(13,height,480),count>0);
}
}
