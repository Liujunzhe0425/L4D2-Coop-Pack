#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
native bool CoopFrenzy_IsActive(int client);
public Plugin myinfo = {name="Co-op frenzy reload lock",author="Local",description="Route reload immediately outside frenzy; protect client prediction during frenzy",version="1.2"};
bool locked[MAXPLAYERS+1], waitRelease[MAXPLAYERS+1];
#define EDGE_COUNT 12
bool routed[MAXPLAYERS+1],routeDown[MAXPLAYERS+1],wireDown[MAXPLAYERS+1],edge[MAXPLAYERS+1][EDGE_COUNT];
int head[MAXPLAYERS+1],pending[MAXPLAYERS+1];
public Action BridgeInput(int c,int args){
    if(!c || !IsClientInGame(c) || IsFakeClient(c) || args!=1)return Plugin_Handled;
    char value[8];GetCmdArg(1,value,sizeof(value));
    if(StrEqual(value,"ready")){
        routed[c]=true;routeDown[c]=wireDown[c]=false;head[c]=pending[c]=0;return Plugin_Handled;
    }
    if(!routed[c] || (!StrEqual(value,"1")&&!StrEqual(value,"0")))return Plugin_Handled;
    bool down=value[0]=='1';
    if(wireDown[c]==down)return Plugin_Handled;
    wireDown[c]=down;
    if(pending[c]>=EDGE_COUNT){head[c]=pending[c]=0;routeDown[c]=!down;}
    edge[c][(head[c]+pending[c])%EDGE_COUNT]=down;pending[c]++;
    return Plugin_Handled;
}
public Action Advertise(Handle timer){
    for(int c=1;c<=MaxClients;c++)if(IsClientInGame(c)&&!IsFakeClient(c))
        ClientCommand(c,"coop_reload_route %d 1",c);
    return Plugin_Continue;
}
bool ReadReload(int c,int &buttons,bool discard){
    if(!routed[c])return (buttons&IN_RELOAD)!=0;
    if(discard){
        head[c]=pending[c]=0;
        routeDown[c]=wireDown[c];
    }else if(pending[c]){
        routeDown[c]=edge[c][head[c]];
        head[c]=(head[c]+1)%EDGE_COUNT;pending[c]--;
    }
    buttons&=~IN_RELOAD;
    return routeDown[c];
}
public APLRes AskPluginLoad2(Handle me,bool late,char[] error,int maxlength){
    MarkNativeAsOptional("CoopFrenzy_IsActive");
    return APLRes_Success;
}
void SetReloadLock(int c,bool lock){
    if(lock==locked[c])return;
    locked[c]=lock;
    if(!IsClientInGame(c))return;
    int bits=GetEntProp(c,Prop_Data,"m_afButtonDisabled");
    SetEntProp(c,Prop_Data,"m_afButtonDisabled",lock ? bits|IN_RELOAD : bits&~IN_RELOAD);
}
public Action OnPlayerRunCmd(int c,int &buttons){
    if(IsFakeClient(c))return Plugin_Continue;
    int before=buttons;
    bool alive=IsPlayerAlive(c) && GetClientTeam(c)==2;
    bool active=alive && LibraryExists("coop_frenzy") && CoopFrenzy_IsActive(c);
    SetReloadLock(c,active);
    bool down=ReadReload(c,buttons,active || !alive);
    if(active || !alive){
        // Drop all reload edges received during the skill, even if they
        // arrived faster than user commands. A held key needs a fresh press.
        waitRelease[c]=down;
        buttons&=~IN_RELOAD;
    }else if(waitRelease[c]){
        if(!down)waitRelease[c]=false;
        buttons&=~IN_RELOAD;
    }else if(down){
        // Restore the native reload bit on the first eligible command.
        // No reload/inspect arbitration or click timer.
        buttons|=IN_RELOAD;
    }
    return before!=buttons?Plugin_Changed:Plugin_Continue;
}
public void OnPluginStart(){
    RegConsoleCmd("coop_reload_input",BridgeInput);
    CreateTimer(1.0,Advertise,_,TIMER_REPEAT);
    HookEvent("player_death",Death);
    HookEvent("round_start",RoundStart,EventHookMode_PostNoCopy);
}
public void OnMapStart(){
    ClearAll();
    for(int c=1;c<=MaxClients;c++)routed[c]=false;
}
public void Death(Event e,const char[] name,bool silent){int c=GetClientOfUserId(e.GetInt("userid"));if(c)Clear(c);}
public void RoundStart(Event e,const char[] name,bool silent){ClearAll();}
public void OnClientDisconnect(int c){Clear(c);routed[c]=false;}
void Clear(int c){SetReloadLock(c,false);waitRelease[c]=false;head[c]=pending[c]=0;routeDown[c]=wireDown[c]=false;}
void ClearAll(){for(int c=1;c<=MaxClients;c++) Clear(c);}
public void OnPluginEnd(){
    if(IsServerProcessing())for(int c=1;c<=MaxClients;c++)if(IsClientInGame(c)&&!IsFakeClient(c))
        ClientCommand(c,"coop_reload_route %d 0",c);
    ClearAll();
}
public void OnLibraryRemoved(const char[] name){if(StrEqual(name,"coop_frenzy"))ClearAll();}
