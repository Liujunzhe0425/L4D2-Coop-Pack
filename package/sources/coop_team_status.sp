#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <left4dhooks>

public Plugin myinfo = {
    name = "Co-op team roster", author = "L4D2 Coop Pack", description = "Publishes surviving, downed and dead teammates, local survivor arm identity, per-player keybind isolation, and third-person slide camera.", version = "2.5"
};

static const int DEFAULT_SLIDE_BIT = 25;
static const int DEFAULT_CARRY_MASK = 262144;

static const char Items[][] = {
    "", "weapon_pipe_bomb", "weapon_molotov", "weapon_vomitjar", "weapon_first_aid_kit",
    "weapon_defibrillator", "weapon_upgradepack_incendiary", "weapon_upgradepack_explosive",
    "weapon_pain_pills", "weapon_adrenaline"
};
static const char Models[][] = {
    "models/survivors/survivor_gambler.mdl","models/survivors/survivor_producer.mdl",
    "models/survivors/survivor_coach.mdl","models/survivors/survivor_mechanic.mdl",
    "models/survivors/survivor_namvet.mdl","models/survivors/survivor_teenangst.mdl",
    "models/survivors/survivor_biker.mdl","models/survivors/survivor_manager.mdl"
};
ConVar pillDecay;
int nextArrival;
int arrival[MAXPLAYERS + 1];
int arrivalUser[MAXPLAYERS + 1];
native int CoopMultiItems_GetMask(int client);
public APLRes AskPluginLoad2(Handle me,bool late,char[] error,int length) {
    MarkNativeAsOptional("CoopMultiItems_GetMask");
    return APLRes_Success;
}
#if defined VNEXT_HUD_TOGGLE
bool g_MapTransition, g_HudSent[MAXPLAYERS+1];
StringMap g_HudTravelers, g_HudArrivals;
char g_HudNext[PLATFORM_MAX_PATH];
public void MapTransition(Event event,const char[] name,bool quiet){g_MapTransition=true;}
void RememberNextChapter(){
    if(g_HudNext[0])return;
    int e=FindEntityByClassname(-1,"info_changelevel");
    if(e>MaxClients && HasEntProp(e,Prop_Data,"m_mapName"))GetEntPropString(e,Prop_Data,"m_mapName",g_HudNext,sizeof(g_HudNext));
}
#endif
char lastSent[MAXPLAYERS + 1][320];
float lastTime[MAXPLAYERS + 1];
int g_SlideBit[MAXPLAYERS + 1];
int g_CarryMask[MAXPLAYERS + 1];
int g_CarryButtons[MAXPLAYERS + 1];
bool g_JumpDown[MAXPLAYERS+1],g_AirJumpEdge[MAXPLAYERS+1],g_MantleCam[MAXPLAYERS+1];
bool g_KeysKnown[MAXPLAYERS + 1];
bool g_KeysSynced[MAXPLAYERS + 1];
int g_KeyReqTries[MAXPLAYERS + 1];
float g_LastKeyReq[MAXPLAYERS + 1];
bool g_HooksPending;
int g_HookTicks;


// Recipient-only progress caption. We only observe: never repopulate use
// handles or action ids after Freely Healing detaches its native interaction.
int careSubject[MAXPLAYERS+1], careActor[MAXPLAYERS+1], careKind[MAXPLAYERS+1], careShown[MAXPLAYERS+1];
float careBegan[MAXPLAYERS+1], careNext[MAXPLAYERS+1];
int careCount;
ConVar careTrace;

void CareSend(int t,int mode) {
    if(IsClientInGame(t) && GetClientUserId(t)==careSubject[t]){
        if(!IsFakeClient(t)) ClientCommand(t,"coop_care_caption %d %d %d",t,careSubject[t],mode);
        if(careTrace.BoolValue && mode!=careShown[t])
            PrintToServer("[CareBar] t=%.3f subject=%d actor=%d mode=%d fake=%d",GetGameTime(),careSubject[t],careActor[t],mode,IsFakeClient(t));
    }
    careShown[t]=mode;
}
void CareOff(int t) {
    if(!careSubject[t])return;
    if(careTrace.BoolValue) PrintToServer("[CareBar] off subject=%d began=%.4f now=%.4f",careSubject[t],careBegan[t],GetGameTime());
    if(careShown[t])CareSend(t,0);
    careSubject[t]=0;careActor[t]=0;careKind[t]=0;careCount--;
}
void CareForget(int uid){
    if(uid<=0 || !careCount)return;
    for(int t=1;t<=MaxClients;t++)if(careSubject[t]==uid || careActor[t]==uid)CareOff(t);
}
void CareClear(){
    for(int t=1;t<=MaxClients;t++)CareOff(t);
}
public void CareRoundEnd(Event e,const char[] name,bool silent){CareClear();}
public void CareLife(Event e,const char[] name,bool silent){CareForget(e.GetInt("userid"));}
public void CarePair(Event e,const char[] name,bool silent){
    CareForget(e.GetInt("player"));CareForget(e.GetInt("bot"));
}
public void CareEvent(Event e,const char[] name,bool silent){
    int src=e.GetInt("userid"),uid=e.GetInt("subject");
    int t=GetClientOfUserId(uid);
    if(careTrace.BoolValue) PrintToServer("[CareBar] %s uid=%d subject=%d slot=%d",name,src,uid,t);
    if(t<=0 || !IsClientInGame(t))return;
    int kind=(name[0]=='r')?2:1;
    if(StrEqual(name,"heal_begin") || StrEqual(name,"revive_begin")){
        if(src<=0 || src==uid){if(src==uid)CareOff(t);return;}
        if(careKind[t]==2 && kind==1 && GetEntPropEnt(t,Prop_Send,"m_reviveOwner")>0)return;
        if(careSubject[t]==uid && careActor[t]==src && careKind[t]==kind)return;
        CareOff(t);
        careSubject[t]=uid;careActor[t]=src;careKind[t]=kind;careCount++;
        careBegan[t]=GetGameTime();careNext[t]=0.0;
    }else if(careKind[t]==kind && careActor[t]==src && careSubject[t]==uid){
        // An early native heal_end can be emitted as the scripted heal takes
        // over. Only the actual progress and script pair can cancel it.
        if(StrEqual(name,"heal_end"))careNext[t]=0.0;
        else CareOff(t);
    }
}
public void CareInterrupted(Event e,const char[] name,bool silent){
    int t=GetClientOfUserId(e.GetInt("userid"));
    if(t>0 && careKind[t]==1)careNext[t]=0.0;
}
bool CareFriend(int uid,int actor){
    char code[240],out[16];
    Format(code,sizeof(code),"<RETURN>((\"FreelyHealing\" in getroottable()) && (%d in ::FreelyHealing.IsHealing) && (::FreelyHealing.IsHealing[%d]==%d)) ? \"YES\" : \"NO\"</RETURN>;",actor,actor,uid);
    bool ok=L4D2_GetVScriptOutput(code,out,sizeof(out));
    if(careTrace.BoolValue && !StrEqual(out,"YES")) PrintToServer("[CareBar] pair=%s ok=%d",out,ok);
    return ok && StrEqual(out,"YES");
}
bool CareAlive(int c){
    return c>0 && IsClientInGame(c) && GetClientTeam(c)==2 && IsPlayerAlive(c);
}
public void OnGameFrame(){
    if(!careCount)return;
    float now=GetGameTime();
    for(int t=1;t<=MaxClients;t++){
        if(!careSubject[t])continue;
        int m=GetClientOfUserId(careActor[t]);
        if(careTrace.BoolValue && !careShown[t]) PrintToServer("[CareBar] pending t=%d m=%d tOk=%d mOk=%d now=%.4f began=%.4f",t,m,CareAlive(t),CareAlive(m),now,careBegan[t]);
        if(GetClientOfUserId(careSubject[t])!=t || !CareAlive(t) || !CareAlive(m) || m==t
            || now+1.0<careBegan[t] || now-careBegan[t]>60.0){CareOff(t);continue;}
        if(now<=careBegan[t])continue;
        int rev=GetEntPropEnt(t,Prop_Send,"m_reviveOwner");
        bool down=GetEntProp(t,Prop_Send,"m_isIncapacitated")!=0;
        bool ledge=GetEntProp(t,Prop_Send,"m_isHangingFromLedge")!=0;
        if(ledge || (careKind[t]==1 && (down || rev>0))){CareOff(t);continue;}
        float dur=GetEntPropFloat(t,Prop_Send,"m_flProgressBarDuration");
        float start=GetEntPropFloat(t,Prop_Send,"m_flProgressBarStartTime");
        bool active=dur>0.0 && start<=now+0.10 && start+dur>now;
        if(careKind[t]==2)active=active && down && rev==m;
        else {
            int act=GetEntProp(t,Prop_Send,"m_iCurrentUseAction");
            int owner=GetEntPropEnt(t,Prop_Send,"m_useActionOwner");
            active=active && (act==0 || (act==1 && owner==m))
                   && GetEntPropFloat(m,Prop_Send,"m_flProgressBarDuration")>0.0;
        }
        if(!active){
            if(careTrace.BoolValue)PrintToServer("[CareBar] idle %.3f st=%.3f dur=%.3f rev=%d down=%d",now,start,dur,rev,down);
            if(careShown[t] || now-careBegan[t]>0.35)CareOff(t);
            continue;
        }
        if(now<careNext[t])continue;
        careNext[t]=now+0.20;
        if(careKind[t]==1 && !CareFriend(careSubject[t],careActor[t])){
            if(careShown[t] || now-careBegan[t]>0.35)CareOff(t);
            continue;
        }
        CareSend(t,careKind[t]);
    }
}
void CareInit(){
    careTrace=CreateConVar("coop_care_trace","0","Log recipient caption transitions only.",FCVAR_DONTRECORD);
    HookEvent("heal_begin",CareEvent);
    HookEventEx("heal_end",CareEvent);
    HookEventEx("heal_interrupted",CareInterrupted);
    HookEvent("heal_success",CareEvent);
    HookEvent("revive_begin",CareEvent);
    HookEvent("revive_end",CareEvent);
    HookEvent("revive_success",CareEvent);
    HookEvent("player_spawn",CareLife);
    HookEvent("player_incapacitated",CareLife);
    HookEvent("bot_player_replace",CarePair);
    HookEvent("round_end",CareRoundEnd,EventHookMode_PostNoCopy);
}

public void OnPluginStart() {
    CareInit();
#if defined VNEXT_HUD_TOGGLE
    g_HudTravelers=new StringMap();
    g_HudArrivals=new StringMap();
    HookEvent("map_transition", MapTransition, EventHookMode_PostNoCopy);
#endif
    pillDecay = FindConVar("pain_pills_decay_rate");
    HookEvent("player_team", TeamChanged, EventHookMode_Post);
    HookEvent("round_start", OnRoundRefresh, EventHookMode_PostNoCopy);
    HookEvent("round_start_post_nav", OnRoundRefresh, EventHookMode_PostNoCopy);
    HookEvent("player_say", OnPlayerSay, EventHookMode_Post);
    HookEvent("player_bot_replace", OnPlayerBotReplace, EventHookMode_Post);
    HookEvent("player_death", OnPlayerDeath, EventHookMode_Post);
    RegConsoleCmd("coop_my_keys", Cmd_MyKeys, "Receive this client's local slide/carry key settings.");
    RegConsoleCmd("coop_keys_status", Cmd_KeysStatus, "Inspect per-player local key isolation state.");
    RegServerCmd("coop_slide_evt", Cmd_SlideEvt, "Forward VScript slide camera transitions to the sliding player.");
    RegServerCmd("coop_climb_evt", Cmd_MantleEvt, "Forward VScript mantle phases to their owning client.");
    HookEvent("round_end", ClearMantleCameras, EventHookMode_PostNoCopy);
    for (int i = 1; i <= MAXPLAYERS; i++) ResetKeys(i, true);
    g_HooksPending = true;
    g_HookTicks = 0;
    CreateTimer(0.25, Publish, _, TIMER_REPEAT);
}

public void OnMapStart() {
    CareClear();
#if defined VNEXT_HUD_TOGGLE
    char map[PLATFORM_MAX_PATH];GetCurrentMap(map,sizeof(map));
    StringMap spare=g_HudArrivals;g_HudArrivals=g_HudTravelers;g_HudTravelers=spare;g_HudTravelers.Clear();
    if(!g_MapTransition && (!g_HudNext[0] || !StrEqual(g_HudNext,map,false)))g_HudArrivals.Clear();
    g_HudNext[0]=0;
    g_MapTransition=false;
#endif
    for (int i = 1; i <= MaxClients; i++) {
        Reset(i);
#if defined VNEXT_HUD_TOGGLE
        g_HudSent[i]=false;
#endif
        ResetKeys(i, false);
    }
    g_HooksPending = true;
    g_HookTicks = 0;
}
public void OnClientPutInServer(int client) {
    Reset(client);
#if defined VNEXT_HUD_TOGGLE
    g_HudSent[client]=false;
#endif
    ResetKeys(client, true);
    if (arrivalUser[client]!=GetClientUserId(client)) {
        arrival[client]=0;
        arrivalUser[client]=GetClientUserId(client);
    }
}
public void OnClientDisconnect(int client) {
    CareForget(GetClientUserId(client));
    int uid = GetClientUserId(client);
    if (uid > 0 && !IsFakeClient(client)) RemoveClientKeysFromVScript(uid);
    ResetKeys(client, true);
    arrival[client]=0;
    arrivalUser[client]=0;
}
public void OnRoundRefresh(Event event, const char[] name, bool silent) {
    CareClear();
    g_HooksPending = true;
    g_HookTicks = 0;
    for (int i = 1; i <= MaxClients; i++) {
        {StopMantleCam(i);if (IsClientInGame(i) && !IsFakeClient(i)) ClientCommand(i, "coop_slide_cam 0");}
    }
}
public void OnPlayerBotReplace(Event event, const char[] name, bool silent) {
    CareForget(event.GetInt("player"));CareForget(event.GetInt("bot"));
    int uid = event.GetInt("player");
    int client = GetClientOfUserId(uid);
    if (client > 0 && IsClientInGame(client) && !IsFakeClient(client)) {
        ClientCommand(client, "coop_slide_cam 0");
    }
    StopMantleCam(client);
    ClearSlideCamState(uid);
}
public void OnPlayerDeath(Event event, const char[] name, bool silent) {
    CareForget(event.GetInt("userid"));
    int uid = event.GetInt("userid");
    int client = GetClientOfUserId(uid);
    if (client > 0 && IsClientInGame(client) && !IsFakeClient(client)) {
        ClientCommand(client, "coop_slide_cam 0");
    }
    StopMantleCam(client);
    ClearSlideCamState(uid);
}
void ClearSlideCamState(int uid) {
    if (!IsServerProcessing() || !IsValidEntity(0) || uid <= 0) return;
    char code[160];
    Format(code, sizeof(code),
        "if(\"Slide\" in getroottable()&&\"_coopCam\" in ::Slide&&%d in ::Slide._coopCam)delete ::Slide._coopCam[%d];",
        uid, uid);
    L4D2_ExecVScriptCode(code);
}
public Action Cmd_SlideEvt(int args) {
    if (args < 2) return Plugin_Handled;
    char buf[16];
    GetCmdArg(1, buf, sizeof(buf));
    int uid = StringToInt(buf);
    GetCmdArg(2, buf, sizeof(buf));
    int active = StringToInt(buf) != 0 ? 1 : 0;
    int client = GetClientOfUserId(uid);
    if (client > 0 && IsClientInGame(client) && !IsFakeClient(client)) {
        ClientCommand(client, "coop_slide_cam %d", active);
    }
    return Plugin_Handled;
}
void ResetKeys(int client, bool clearValues) {
    g_CarryButtons[client] = 0;
    g_JumpDown[client] = g_AirJumpEdge[client] = false;
    StopMantleCam(client);
    if (clearValues) {
        g_SlideBit[client] = DEFAULT_SLIDE_BIT;
        g_CarryMask[client] = DEFAULT_CARRY_MASK;
        g_KeysKnown[client] = false;
    }
    g_KeysSynced[client] = false;
    g_KeyReqTries[client] = 0;
    g_LastKeyReq[client] = -10.0;
}
void ExecVScriptSafe(const char[] code) {
    if (!IsServerProcessing() || !IsValidEntity(0)) return;
    char buf[1000];
    strcopy(buf, sizeof(buf), code);
    L4D2_ExecVScriptCode(buf);
}
void InstallKeyIsolationHooks() {
    if (!IsServerProcessing() || !IsValidEntity(0)) return;
    ExecVScriptSafe(
        "if(\"Slide\" in getroottable()&&!(\"_coopKeyIso\" in ::Slide)){" ...
        "::Slide._coopKeyIso<-true;::Slide._coopKeys<-{};" ...
        "::Slide.update=function(){" ...
        "if(!(\"init\" in cfg))cfg=::Wabisuke.cfgUpdate(cfg);" ...
        "local now=Time(),h=GetListenServerHost(),hu=(h&&h.IsValid())?h.GetPlayerUserId():-1;" ...
        "foreach(p in ::Wabisuke.survivorsHuman){if(p&&p.IsValid()){" ...
        "local u=p.GetPlayerUserId(),k=(u in _coopKeys)?_coopKeys[u]:((u==hu)?cfg.keybind.tointeger():25);" ...
        "if(k<0||k>30)k=25;useSlide(p,now,(p.GetButtonMask()&(1<<k))!=0);" ...
        "if(\"_coopCamTick\" in this)_coopCamTick(p,now);}}" ...
        "return 0.0;};}"
    );
    ExecVScriptSafe(
        "if(\"Slide\" in getroottable()&&!(\"_coopCamHook\" in ::Slide)){" ...
        "::Slide._coopCamHook<-true;::Slide._coopCam<-{};::Slide._coopOrigPerform<-::Slide.perform;" ...
        "::Slide.perform=function(p){" ...
        "if(p&&p.IsValid()){local u=p.GetPlayerUserId();_coopCam[u]<-{s=1,t=0.0};SendToServerConsole(\"coop_slide_evt \"+u+\" 1\");};" ...
        "return _coopOrigPerform.call(this,p);};" ...
        "::Slide._coopCamTick<-function(p,now){" ...
        "local u=p.GetPlayerUserId();if(!(u in _coopCam))return;" ...
        "local st=_coopCam[u];" ...
        "if(st.s==1){local d=(p in statesCam)?statesCam[p]:0.2;if(d>0){st.s=2;st.t=now+d+0.06;}}" ...
        "else if(now>=st.t){delete _coopCam[u];SendToServerConsole(\"coop_slide_evt \"+u+\" 0\");}};}"
    );
    ExecVScriptSafe(
        "if(\"Slide\" in getroottable()&&!(\"_coopKeyCmd\" in ::Slide)){" ...
        "::Slide._coopKeyCmd<-function(pm,c,a){" ...
        "local p=GetPlayerFromUserID(pm.userid);if(!p||!p.IsValid())return null;" ...
        "local u=pm.userid,h=GetListenServerHost(),isH=(h&&h.IsValid()&&p==h);" ...
        "local k=(u in _coopKeys)?_coopKeys[u]:(isH?c.keybind.tointeger():25);" ...
        "if(a.len()==2){ClientPrint(p,3,\"slide keybind=\"+k);return null;};" ...
        "local v=-1;try{v=a[2].tointeger();}catch(e){};" ...
        "if(v<0||v>30)return null;" ...
        "_coopKeys[u]<-v;if(isH){c.keybind=v;::Wabisuke.cfgWrite(c);};" ...
        "ClientPrint(p,3,\"slide keybind(only you): \"+k+\"->\"+v);return null;};}"
    );
    ExecVScriptSafe(
        "if(\"Wabisuke\" in getroottable()&&\"Slide\" in getroottable()&&!(\"_coopKeyIso\" in ::Wabisuke)){" ...
        "::Wabisuke._coopKeyIso<-true;::Wabisuke._coopOrigCfgCmd<-::Wabisuke.cfgCmd;" ...
        "::Wabisuke.cfgCmd=function(pm,c){" ...
        "if(\"text\" in pm&&\"userid\" in pm&&\"chatCmd\" in c&&c.chatCmd==\"slide\"){" ...
        "local a=split(strip(pm.text),\" \");" ...
        "if(a.len()>=2&&a[0]==\"!slide\"&&a[1]==\"keybind\")return ::Slide._coopKeyCmd(pm,c,a);" ...
        "if(a.len()==1&&a[0]==\"!slide\"){" ...
        "local p=GetPlayerFromUserID(pm.userid),h=GetListenServerHost();" ...
        "if(h&&h.IsValid()&&p!=h){if(p&&p.IsValid())ClientPrint(p,3,\"reloading local slide keybind\");return null;};" ...
        "local r=_coopOrigCfgCmd.call(this,pm,c);" ...
        "if(r&&h&&h.IsValid()){local k=r.keybind.tointeger();if(k>=0&&k<=30)::Slide._coopKeys[h.GetPlayerUserId()]<-k;};" ...
        "return r;}};return _coopOrigCfgCmd.call(this,pm,c);};}"
    );
    ExecVScriptSafe(
        "if(\"CarryIncap\" in getroottable()&&!(\"_coopKeyIso\" in ::CarryIncap)){" ...
        "::CarryIncap._coopKeyIso<-true;::CarryIncap._coopGrab<-{};::CarryIncap._coopUid<-0;::CarryIncap._coopFastUntil<-{};" ...
        "::CarryIncap._coopOrigCatch<-::CarryIncap._TryCatchThrownPass;" ...
        "::CarryIncap._TryCatchThrownPass=function(r){_coopUid=(r&&r.IsValid())?r.GetPlayerUserId():0;return _coopOrigCatch.call(this,r);};" ...
        "::CarryIncap._coopMaskFor<-function(u){" ...
        "local h=GetListenServerHost(),hu=(h&&h.IsValid())?h.GetPlayerUserId():-1;" ...
        "local b=(u in _coopGrab)?_coopGrab[u]:((u==hu)?CarryIncapConfig.Get().grab_button:262144);" ...
        "return b>0?b:262144;};" ...
        "::CarryIncap._PressedGrabKey=function(cm,pm){" ...
        "if(_coopUid in _coopFastUntil && Time()<_coopFastUntil[_coopUid])return false;" ...
        "local b=_coopMaskFor(_coopUid);return ((cm&b)!=0)&&((pm&b)==0);};}"
    );
    ExecVScriptSafe(
        "if(\"CarryIncap\" in getroottable()&&\"_coopFastUntil\" in ::CarryIncap&&!(\"_coopInput\" in ::CarryIncap)){" ...
        "::CarryIncap._coopInput<-function(u,cm,pm){" ...
        "local p=GetPlayerFromUserID(u);if(!_IsSurvivorPlayer(p)||IsPlayerABot(p))return;" ...
        "local b=_coopMaskFor(u);if(!(cm&b)||(pm&b))return;" ...
        "_coopFastUntil[u]<-Time()+0.12;" ...
        "local idx=_Idx(p),now=Time();" ...
        "if(_HasCarry(p)||(idx in CarryState.victimToCarrier))return;" ...
        "if(_TryCatchThrownPass(p)||(idx in cooldown&&now<cooldown[idx]))return;" ...
        "local cfg=CarryIncapConfig.Get(),target=_FindTargetInFront(p,cfg.grab_distance,cfg.grab_dot);" ...
        "if(target){StartCarry(p,target);cooldown[idx]<-now+0.35;}};}"
    );
}

// Think can sample two B-up frames and miss a short intervening B tap.
// Capture each native command after the server applies its view angles.
public void OnPlayerRunCmdPost(int client,int buttons,int impulse,const float vel[3],const float angles[3],int weapon,int subtype,int cmdnum,int tickcount,int seed,const int mouse[2]){
    if(!IsClientInGame(client)||IsFakeClient(client))return;
    if(g_AirJumpEdge[client]){g_AirJumpEdge[client]=false;TryAirMantle(client);}
    int prior=g_CarryButtons[client];
    g_CarryButtons[client]=buttons;
    int mask=g_CarryMask[client];
    if(!(buttons&mask)||(prior&mask)||GetClientTeam(client)!=2||!IsPlayerAlive(client))return;
    int uid=GetClientUserId(client);
    if(uid<=0)return;
    char code[192];
    Format(code,sizeof(code),
        "if(\"CarryIncap\" in getroottable()&&\"_coopInput\" in ::CarryIncap)::CarryIncap._coopInput(%d,%d,%d);",
        uid,buttons,prior);
    ExecVScriptSafe(code);
}


void SetMantleCam(int c,bool active){
    if(c<1||c>MaxClients||g_MantleCam[c]==active)return;
    g_MantleCam[c]=active;
    if(IsClientInGame(c)&&!IsFakeClient(c))ClientCommand(c,"coop_mantle_cam %d %d",c,active?1:0);
}
void StopMantleCam(int c){SetMantleCam(c,false);}
public void ClearMantleCameras(Event event,const char[] name,bool quiet){
    for(int c=1;c<=MaxClients;c++)StopMantleCam(c);
}
public void OnPluginEnd(){
    CareClear();
    for(int c=1;c<=MaxClients;c++)StopMantleCam(c);
}
public Action Cmd_MantleEvt(int args){
    if(args!=2)return Plugin_Handled;
    char id[16],on[4];int uid;
    GetCmdArg(1,id,sizeof(id));GetCmdArg(2,on,sizeof(on));
    if(StringToIntEx(id,uid)!=strlen(id)||uid<=0||strlen(on)!=1||(on[0]!='0'&&on[0]!='1'))return Plugin_Handled;
    int c=GetClientOfUserId(uid);
    if(c>0&&IsClientInGame(c)&&!IsFakeClient(c)&&(on[0]=='0'||(GetClientTeam(c)==2&&IsPlayerAlive(c))))
        SetMantleCam(c,on[0]=='1');
    return Plugin_Handled;
}
bool AirMantleInputEligible(int c){
    return GetClientTeam(c)==2&&IsPlayerAlive(c)&&GetEntityMoveType(c)==MOVETYPE_WALK&&
        !GetEntProp(c,Prop_Send,"m_isIncapacitated")&&!GetEntProp(c,Prop_Send,"m_isHangingFromLedge")&&
        (!HasEntProp(c,Prop_Send,"m_nWaterLevel")||GetEntProp(c,Prop_Send,"m_nWaterLevel")<2);
}
// The pre-command ground state prevents the ground jump's own input from
// also entering the air path after the engine applies takeoff.
public void OnPlayerRunCmdPre(int c,int buttons,int impulse,const float vel[3],const float angles[3],int weapon,int subtype,int cmdnum,int tickcount,int seed,const int mouse[2]){
    if(!IsClientInGame(c)||IsFakeClient(c))return;
    bool down=(buttons&IN_JUMP)!=0;
    g_AirJumpEdge[c]=down&&!g_JumpDown[c]&&!(GetEntityFlags(c)&FL_ONGROUND)&&AirMantleInputEligible(c);
    g_JumpDown[c]=down;
}
public bool MantleTraceFilter(int entity,int mask,any c){return entity!=c;}
bool MantleHullClear(const float a[3],const float b[3],const float mins[3],const float maxs[3],int c){
    Handle h=TR_TraceHullFilterEx(a,b,mins,maxs,MASK_PLAYERSOLID,MantleTraceFilter,c);
    bool clear=!TR_DidHit(h)&&!TR_StartSolid(h)&&!TR_AllSolid(h);
    delete h;
    return clear;
}
void TryAirMantle(int c){
    if(!AirMantleInputEligible(c)||(GetEntityFlags(c)&FL_ONGROUND))return;
    int uid=GetClientUserId(c);
    if(uid<=0)return;
    char code[300],line[230],pieces[6][30];
    Format(code,sizeof(code),
        "<RETURN>((\"MANTLE_SYSTEM\" in DirectorScript)&&(\"AirCandidate\" in DirectorScript.MANTLE_SYSTEM))?DirectorScript.MANTLE_SYSTEM.AirCandidate(%d):\"\"</RETURN>;",uid);
    if(!L4D2_GetVScriptOutput(code,line,sizeof(line))||ExplodeString(line," ",pieces,sizeof(pieces),sizeof(pieces[]))!=6)return;
    float x,y,height,to[3],mid[3],from[3],mins[3],maxs[3];
    if(StringToFloatEx(pieces[0],x)!=strlen(pieces[0])||StringToFloatEx(pieces[1],y)!=strlen(pieces[1])||
        StringToFloatEx(pieces[2],height)!=strlen(pieces[2])||height<59.0||height>90.0)return;
    for(int k=0;k<3;k++)if(StringToFloatEx(pieces[k+3],to[k])!=strlen(pieces[k+3]))return;
    GetClientAbsOrigin(c,from);GetClientMins(c,mins);GetClientMaxs(c,maxs);
    // Keep air mantle to one climbable current-body ledge, with a real
    // trajectory clearance test and enough headroom for the standing hull.
    if(to[2]-from[2]<60.0||to[2]-from[2]>93.0)return;
    if(maxs[2]<72.0)maxs[2]=72.0;
    mid[0]=from[0];mid[1]=from[1];mid[2]=to[2];from[2]+=1.0;
    if(!MantleHullClear(from,mid,mins,maxs,c)||!MantleHullClear(mid,to,mins,maxs,c))return;
    Format(code,sizeof(code),"DirectorScript.MANTLE_SYSTEM.CommitAir(%d,%.7f,%.7f,%.5f);",uid,x,y,height);
    ExecVScriptSafe(code);
}

void PushClientKeysToVScript(int client) {
    if (!IsServerProcessing() || !IsValidEntity(0)) return;
    if (client <= 0 || client > MaxClients || !IsClientInGame(client) || IsFakeClient(client)) return;
    int uid = GetClientUserId(client);
    if (uid <= 0) return;
    char code[384];
    Format(code, sizeof(code),
        "if(\"Slide\" in getroottable()&&\"_coopKeys\" in ::Slide)::Slide._coopKeys[%d]<-%d;" ...
        "if(\"CarryIncap\" in getroottable()&&\"_coopGrab\" in ::CarryIncap)::CarryIncap._coopGrab[%d]<-%d;",
        uid, g_SlideBit[client], uid, g_CarryMask[client]);
    L4D2_ExecVScriptCode(code);
}
void RemoveClientKeysFromVScript(int uid) {
    if (!IsServerProcessing() || !IsValidEntity(0) || uid <= 0) return;
    char code[640];
    Format(code, sizeof(code),
        "if(\"Slide\" in getroottable()&&\"_coopKeys\" in ::Slide&&%d in ::Slide._coopKeys)delete ::Slide._coopKeys[%d];" ...
        "if(\"Slide\" in getroottable()&&\"_coopCam\" in ::Slide&&%d in ::Slide._coopCam)delete ::Slide._coopCam[%d];" ...
        "if(\"CarryIncap\" in getroottable()&&\"_coopGrab\" in ::CarryIncap&&%d in ::CarryIncap._coopGrab)delete ::CarryIncap._coopGrab[%d];" ...
        "if(\"CarryIncap\" in getroottable()&&\"_coopFastUntil\" in ::CarryIncap&&%d in ::CarryIncap._coopFastUntil)delete ::CarryIncap._coopFastUntil[%d];",
        uid, uid, uid, uid, uid, uid, uid, uid);
    L4D2_ExecVScriptCode(code);
}
void PushAllKnownKeysToVScript() {
    for (int i = 1; i <= MaxClients; i++) {
        if (IsClientInGame(i) && !IsFakeClient(i) && g_KeysKnown[i]) {
            PushClientKeysToVScript(i);
        }
    }
}
public Action Cmd_MyKeys(int client, int args) {
    if (client <= 0 || client > MaxClients || !IsClientInGame(client) || IsFakeClient(client)) return Plugin_Handled;
    if (args < 2) return Plugin_Handled;
    char buf[24];
    GetCmdArg(1, buf, sizeof(buf));
    int slideBit = StringToInt(buf);
    if (slideBit < 0 || slideBit > 30) slideBit = DEFAULT_SLIDE_BIT;
    GetCmdArg(2, buf, sizeof(buf));
    int carryMask = StringToInt(buf);
    if (carryMask <= 0) carryMask = DEFAULT_CARRY_MASK;
    g_SlideBit[client] = slideBit;
    g_CarryMask[client] = carryMask;
    g_KeysKnown[client] = true;
    g_KeysSynced[client] = true;
    InstallKeyIsolationHooks();
    PushClientKeysToVScript(client);
    return Plugin_Handled;
}
public void OnPlayerSay(Event event, const char[] name, bool silent) {
    int client = GetClientOfUserId(event.GetInt("userid"));
    if (client <= 0 || !IsClientInGame(client) || IsFakeClient(client)) return;
    char text[128];
    event.GetString("text", text, sizeof(text));
    TrimString(text);
    if (StrEqual(text, "!slide", false) || StrEqual(text, "!carryreload", false)) {
        g_KeysSynced[client] = false;
        g_KeyReqTries[client] = 0;
        ClientCommand(client, "coop_report_local_keys");
    } else if (strncmp(text, "!slide keybind ", 15, false) == 0) {
        char rest[32];
        strcopy(rest, sizeof(rest), text[15]);
        TrimString(rest);
        if (rest[0] >= '0' && rest[0] <= '9') {
            int val = StringToInt(rest);
            if (val >= 0 && val <= 30) {
                g_SlideBit[client] = val;
                g_KeysKnown[client] = true;
            }
        }
    }
}
public Action Cmd_KeysStatus(int client, int args) {
    char vs[256];
    char query[480];
    strcopy(query, sizeof(query),
        "<RETURN>(\"Slide\" in getroottable()&&\"_coopKeyIso\" in ::Slide?\"S=1\":\"S=0\")+\" \"+" ...
        "(\"Slide\" in getroottable()&&\"_coopCamHook\" in ::Slide?\"SC=1\":\"SC=0\")+\" \"+" ...
        "(\"Wabisuke\" in getroottable()&&\"_coopKeyIso\" in ::Wabisuke?\"W=1\":\"W=0\")+\" \"+" ...
        "(\"CarryIncap\" in getroottable()&&\"_coopKeyIso\" in ::CarryIncap?\"C=1\":\"C=0\")</RETURN>;");
    if (IsServerProcessing() && IsValidEntity(0)) {
        L4D2_GetVScriptOutput(query, vs, sizeof(vs));
    } else {
        strcopy(vs, sizeof(vs), "inactive");
    }
    ReplyToCommand(client, "[coop_keys] vscript={%s} pending=%d", vs, g_HooksPending ? 1 : 0);
    for (int i = 1; i <= MaxClients; i++) {
        if (!IsClientInGame(i) || IsFakeClient(i)) continue;
        ReplyToCommand(client, "[coop_keys] client=%d uid=%d synced=%d known=%d slide=%d carry=%d",
            i, GetClientUserId(i), g_KeysSynced[i] ? 1 : 0, g_KeysKnown[i] ? 1 : 0,
            g_SlideBit[i], g_CarryMask[i]);
    }
    return Plugin_Handled;
}
void MarkArrival(int client) {
    int uid=GetClientUserId(client);
    if (!arrival[client] || arrivalUser[client]!=uid) {
        arrivalUser[client]=uid;arrival[client]=++nextArrival;
    }
}
public void TeamChanged(Event event,const char[] name,bool silent) {
    CareForget(event.GetInt("userid"));
    int client=GetClientOfUserId(event.GetInt("userid"));
    if(client && event.GetInt("team")==2)MarkArrival(client);
    else if(client)StopMantleCam(client);
}
public int CompareArrival(int a,int b,const int[] list,Handle data) {
    return arrival[a]-arrival[b];
}
void Reset(int client) { lastSent[client][0] = 0; lastTime[client] = -10.0; }
int Actor(int client) {
    char model[PLATFORM_MAX_PATH]; GetClientModel(client,model,sizeof(model));
    for (int i=0;i<sizeof(Models);i++) if (StrEqual(model,Models[i],false)) return i;
    // Conventional cosmetic replacements retain official model paths. For a
    // custom path fall back to the mission's network character bank.
    int code=GetEntProp(client,Prop_Send,"m_survivorCharacter");
    if(code<0 || code>7) return 0;
    return L4D2_GetSurvivorSetMap()==1 ? (code+4)%8 : code;
}

int Item(int client, int slot) {
    int entity = GetPlayerWeaponSlot(client, slot);
    if (entity <= MaxClients || !IsValidEntity(entity)) return 0;
    char name[64];
    GetEntityClassname(entity, name, sizeof(name));
    for (int i = 1; i < sizeof(Items); i++) if (StrEqual(name, Items[i])) return i;
    return 0;
}
public Action Publish(Handle timer) {
    char members[288], line[40];
    bool multi=LibraryExists("coop_multi_items");
    int count, ownFace[MAXPLAYERS + 1], ownArm[MAXPLAYERS + 1], oldBankCount;
    bool oldBank[MAXPLAYERS + 1];
    int mission=L4D2_GetSurvivorSetMap();
    float now = GetGameTime();
    if (g_HooksPending && IsServerProcessing() && IsValidEntity(0)) {
        if ((g_HookTicks % 4) == 0) {
            InstallKeyIsolationHooks();
            PushAllKnownKeysToVScript();
        }
        g_HookTicks++;
        if (g_HookTicks >= 36) g_HooksPending = false;
    }
    int survivors[MAXPLAYERS+1];
    for(int i=1;i<=MaxClients;i++){
        if(!IsClientInGame(i) || GetClientTeam(i)!=2)continue;
        MarkArrival(i);survivors[count++]=i;
    }
    SortCustom1D(survivors,count,CompareArrival);
    for(int n=0;n<count && n<8;n++){
        int i=survivors[n];
        bool alive = IsPlayerAlive(i);
        int state = !alive ? 2 : (GetEntProp(i, Prop_Send, "m_isIncapacitated") || GetEntProp(i, Prop_Send, "m_isHangingFromLedge") ? 1 : 0);
        int health = alive ? GetClientHealth(i) : 0;
        float buffer = alive ? GetEntPropFloat(i, Prop_Send, "m_healthBuffer") : 0.0;
        if (buffer > 0.0) buffer -= (now - GetEntPropFloat(i, Prop_Send, "m_healthBufferTime")) * pillDecay.FloatValue;
        int actor=Actor(i);
        if(mission==1 && actor<4) { oldBank[i]=true; oldBankCount++; }
        if(state==0 && ((mission==1 && actor<4) || (mission==2 && actor>=4))) ownFace[i]=actor+1;
        // On L4D1 campaigns, L4D2 actors (0..3) render L4D1 first-person arms both while standing and downed.
        if(alive && mission==1 && actor<4) ownArm[i]=actor+1;
        Format(line, sizeof(line), " %d,%d,%d,%d,%d,%d,%d,%d", i, actor, Clamp(health), Clamp(RoundToCeil(buffer)), state,
            alive ? Item(i, 2) : 0, alive ? Item(i, 3) : 0, alive ? Item(i, 4) : 0);
        if(multi){
            int mask=0;
            if(alive && IsFakeClient(i)){
                // Existing three-slot wire IDs are 1-based and predate the nine-bit bag.
                static const int bits[]={0,1,2,4,8,16,64,32,256,128};
                for(int slot=2;slot<=4;slot++) mask|=bits[Item(i,slot)];
            }else if(alive) mask=CoopMultiItems_GetMask(i);
            char extra[8];FormatEx(extra,sizeof(extra),",%d",mask);StrCat(line,sizeof(line),extra);
        }
        StrCat(members, sizeof(members), line);
    }
    int l4d1 = (mission == 1) ? 1 : 0;
    for (int i = 1; i <= MaxClients; i++) {
        if (!IsClientInGame(i) || IsFakeClient(i)) continue;
        if (!g_KeysSynced[i] && g_KeyReqTries[i] < 6 && now - g_LastKeyReq[i] >= 1.5) {
            ClientCommand(i, "coop_report_local_keys");
            g_LastKeyReq[i] = now;
            g_KeyReqTries[i]++;
        }
#if defined VNEXT_HUD_TOGGLE
        if(!g_HudSent[i] && GetClientTeam(i)==2 && IsPlayerAlive(i)){
            RememberNextChapter();
            char id[40];int travel;
            if(GetClientAuthId(i,AuthId_Steam2,id,sizeof(id))){
                g_HudTravelers.SetValue(id,1);
                if(g_HudArrivals.GetValue(id,travel)){
                    ClientCommand(i,"coop_hud_reset resume");g_HudArrivals.Remove(id);
                } else ClientCommand(i,"coop_hud_reset");
                g_HudSent[i]=true;
            }
        }
#endif
        char message[320];
        if (GetClientTeam(i) == 2 && count<=8) {
            bool showRoster=(multi && count>=2) || count>=5 || (count>=2 && oldBankCount>(oldBank[i]?1:0));
            if(showRoster) Format(message,sizeof(message)," %d %d %d%s",ownFace[i],ownArm[i],l4d1,members);
            else if(ownFace[i] || ownArm[i]) Format(message,sizeof(message)," %d %d %d",ownFace[i],ownArm[i],l4d1);
        }
        if (StrEqual(lastSent[i], message) && (!message[0] || now - lastTime[i] < 2.0)) continue;
        ClientCommand(i, "coop_team_state %d%s", i, message);
        strcopy(lastSent[i], sizeof(lastSent[]), message);
        lastTime[i] = now;
    }
    return Plugin_Continue;
}
int Clamp(int x) { return x < 0 ? 0 : (x > 999 ? 999 : x); }
