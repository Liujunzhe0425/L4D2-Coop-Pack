#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
native bool CoopFrenzy_IsActive(int client);
public Plugin myinfo = {name="Co-op frenzy reload lock",author="Local",description="Preserve stock reload input and block reload during frenzy",version="2.0"};

bool locked[MAXPLAYERS+1], waitRelease[MAXPLAYERS+1];

public APLRes AskPluginLoad2(Handle me,bool late,char[] error,int maxlength){
    MarkNativeAsOptional("CoopFrenzy_IsActive");
    return APLRes_Success;
}

void PublishLock(int c,bool lock){
    ClientCommand(c,"coop_reload_state %d %d",c,lock ? 1 : 0);
}

void SetReloadLock(int c,bool lock){
    if(lock==locked[c])return;
    locked[c]=lock;
    if(!IsClientInGame(c) || IsFakeClient(c))return;
    int bits=GetEntProp(c,Prop_Data,"m_afButtonDisabled");
    SetEntProp(c,Prop_Data,"m_afButtonDisabled",lock ? bits|IN_RELOAD : bits&~IN_RELOAD);
    PublishLock(c,lock);
}

public Action Advertise(Handle timer){
    for(int c=1;c<=MaxClients;c++)if(IsClientInGame(c)&&!IsFakeClient(c))
        PublishLock(c,locked[c]);
    return Plugin_Continue;
}

public Action OnPlayerRunCmd(int c,int &buttons){
    if(IsFakeClient(c))return Plugin_Continue;
    bool alive=IsPlayerAlive(c) && GetClientTeam(c)==2;
    bool active=alive && LibraryExists("coop_frenzy") && CoopFrenzy_IsActive(c);
    SetReloadLock(c,active);
    bool down=(buttons&IN_RELOAD)!=0;
    if(active || !alive){
        // Do not queue or replay input from the blocked interval.
        waitRelease[c]=down;
    }else if(waitRelease[c] && !down){
        waitRelease[c]=false;
    }
    if(down && (active || !alive || waitRelease[c])){
        buttons&=~IN_RELOAD;
        return Plugin_Changed;
    }
    // Leave both the native user-command bit and client prediction intact.
    return Plugin_Continue;
}

public void OnPluginStart(){
    CreateTimer(1.0,Advertise,_,TIMER_REPEAT);
    HookEvent("player_death",Death);
    HookEvent("round_start",RoundStart,EventHookMode_PostNoCopy);
}
public void OnMapStart(){ClearAll();}
public void Death(Event e,const char[] name,bool silent){int c=GetClientOfUserId(e.GetInt("userid"));if(c)Clear(c);}
public void RoundStart(Event e,const char[] name,bool silent){ClearAll();}
public void OnClientDisconnect(int c){Clear(c);}
void Clear(int c){SetReloadLock(c,false);waitRelease[c]=false;}
void ClearAll(){for(int c=1;c<=MaxClients;c++)Clear(c);}
public void OnPluginEnd(){ClearAll();}
public void OnLibraryRemoved(const char[] name){if(StrEqual(name,"coop_frenzy"))ClearAll();}