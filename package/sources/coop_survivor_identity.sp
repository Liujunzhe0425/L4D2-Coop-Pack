#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <left4dhooks>

public Plugin myinfo = {
    name="Cooperative survivor identities", author="L4D2-Coop-Pack",
    description="Choose additional survivors without replacing the campaign's character set", version="1.2"
};

static const char models[][] = {
    "models/survivors/survivor_gambler.mdl", "models/survivors/survivor_producer.mdl",
    "models/survivors/survivor_coach.mdl", "models/survivors/survivor_mechanic.mdl",
    "models/survivors/survivor_namvet.mdl", "models/survivors/survivor_teenangst.mdl",
    "models/survivors/survivor_biker.mdl", "models/survivors/survivor_manager.mdl"
};
static const char actors[][]={"Gambler","Producer","Coach","Mechanic","NamVet","TeenGirl","Biker","Manager"};
static const char names[][]={"Nick","Rochelle","Coach","Ellis","Bill","Zoey","Francis","Louis"};
// Only additional seats belong to this plugin. The four native actors and all
// non-player NPCs continue to use the mission's model and response criteria.
int assigned[MAXPLAYERS+1];
bool contextSet[MAXPLAYERS+1];
bool scheduled;
int generation;
int originalSet;
int alternateStart;
int extraCodes[4];
bool castKnown;
int departingActors;
int incomingActors;
bool healthQueued;
int departingOwners[8];
int incomingOwners[8];
bool leftSafeArea;

public APLRes AskPluginLoad2(Handle self,bool late,char[] error,int size) {
    if(GetEngineVersion()!=Engine_Left4Dead2) return APLRes_SilentFailure;
    CreateNative("CoopPrepareSurvivorIdentity",Native_Prepare);
    CreateNative("CoopCheckpointIdentityReady",Native_CheckpointReady);
    RegPluginLibrary("coop_survivor_identity");
    return APLRes_Success;
}
public void OnPluginStart() {
    HookEvent("player_spawn",Changed);
    HookEvent("player_team",Changed);
    HookEvent("player_transitioned",Changed);
    HookEvent("round_start",Changed);
    HookEvent("map_transition",Depart,EventHookMode_Pre);
    HookEvent("player_left_start_area",LeftStart);
    HookEvent("bot_player_replace",Replacement,EventHookMode_Pre);
    HookEvent("player_bot_replace",Replacement,EventHookMode_Pre);
}
public void OnMapStart() {
    for(int i=0;i<sizeof(models);i++) PrecacheModel(models[i],true);
    for(int c=1;c<=MaxClients;c++) contextSet[c]=false;
    incomingActors=departingActors;
    departingActors=0;
    leftSafeArea=false;
    healthQueued=false;
    for(int i=0;i<8;i++) incomingOwners[i]=departingOwners[i];
    // Left4DHooks' own map-start forward can run later than ours.
    RequestFrame(MapReady,generation);
}
public void MapReady(any epoch) {
    if(epoch!=generation) return;
    originalSet=L4D2_GetSurvivorSetMap();
    alternateStart=originalSet==1 ? 0 : 4;
    castKnown=false;
    for(int i=0;i<4;i++) extraCodes[i]=4+i;
    Reconcile();
}
public void Depart(Event event,const char[] name,bool quiet) {
    departingActors=0;
    for(int i=0;i<8;i++) departingOwners[i]=0;
    int count;
    for(int c=1;c<=MaxClients;c++) {
        if(!Survivor(c)) continue;
        int actor=Actor(c);
        if(actor<0) continue;
        departingActors|=1<<actor;
        if(!IsFakeClient(c)) departingOwners[actor]=GetSteamAccountID(c,false);
        count++;
    }
    if(count<=4) departingActors=0;
}
public void LeftStart(Event event,const char[] name,bool quiet) {
    leftSafeArea=true;
}
public void OnMapEnd() {
    generation++;
    scheduled=false;
    originalSet=0;
}
public void OnClientDisconnect(int c) {
    assigned[c]=0;
    contextSet[c]=false;
}
public void OnClientPutInServer(int c) {
    assigned[c]=0;
    contextSet[c]=false;
}
bool Survivor(int c) {
    return c>=1 && c<=MaxClients && IsClientInGame(c) && GetClientTeam(c)==2;
}
int Actor(int c) {
    char model[PLATFORM_MAX_PATH]; GetClientModel(c,model,sizeof(model));
    for(int i=0;i<sizeof(models);i++) if(StrEqual(model,models[i],false)) return i;
    return -1;
}
bool IsAlternate(int actor) {return actor>=alternateStart && actor<alternateStart+4;}
void Forget(int c) {
    if(contextSet[c] && IsClientInGame(c)) {
        SetVariantString("who"); AcceptEntityInput(c,"RemoveContext");
    }
    contextSet[c]=false;
    assigned[c]=0;
}
void Apply(int c,int actor) {
    int code=extraCodes[actor%4];
    if(GetEntProp(c,Prop_Send,"m_survivorCharacter")!=code) SetEntProp(c,Prop_Send,"m_survivorCharacter",code);
    if(Actor(c)!=actor) SetEntityModel(c,models[actor]);
    if(originalSet==1 || code!=actor) {
        // On a first-game mission the engine resolves both banks to first-game
        // actors. The engine's own response context supplies the extra actor.
        char key[32]; Format(key,sizeof(key),"who:%s:0",actors[actor]);
        SetVariantString(key); AcceptEntityInput(c,"AddContext");
        contextSet[c]=true;
    }
    if(IsFakeClient(c)) {
        char name[MAX_NAME_LENGTH]; GetClientName(c,name,sizeof(name));
        if(!StrEqual(name,names[actor])) SetClientName(c,names[actor]);
    }
    assigned[c]=actor+1;
}
void DetectCast(const int[] pending,int count) {
    if(castKnown || count<4) return;
    int codes=0,cast=0;
    for(int i=0;i<4;i++) {
        int actor=Actor(pending[i]);
        int code=GetEntProp(pending[i],Prop_Send,"m_survivorCharacter");
        if(actor<0 || code<0 || code>7) return;
        cast |= 1<<actor;
        codes |= 1<<code;
    }
    // A custom mission may choose a different four from its declared set.
    // Keep the original network character slots and use the four free ones.
    if(cast!=15 && cast!=240) return;
    int freeCodes[4],n;
    for(int i=0;i<8;i++) {
        if((codes & (1<<i))!=0) continue;
        if(n>=4) return;
        freeCodes[n++]=i;
    }
    if(n!=4) return;
    alternateStart=cast==15 ? 4 : 0;
    for(int i=0;i<4;i++) extraCodes[i]=freeCodes[i];
    castKnown=true;
}
void Reconcile() {
    if(originalSet!=1 && originalSet!=2) return;
    int occupants[8],pending[MAXPLAYERS],count,teamSize;
    // Preserve established roles first, including a human who went idle and
    // just handed their seat to a newly created bot.
    for(int c=1;c<=MaxClients;c++) {
        if(!Survivor(c)) continue;
        teamSize++;
        if(!assigned[c]) continue;
        int a=assigned[c]-1;
        if(!IsAlternate(a) || occupants[a]) {Forget(c);continue;}
        occupants[a]=c;
        Apply(c,a);
    }
    // Older entities get first claim to their existing model. Client slots
    // can be reused, so entity index alone is not a creation-order key.
    for(int c=1;c<=MaxClients;c++) {
        if(!Survivor(c) || assigned[c]) continue;
        int n=count++;
        while(n>0 && GetClientUserId(pending[n-1])>GetClientUserId(c)) {
            pending[n]=pending[n-1];
            n--;
        }
        pending[n]=c;
    }
    DetectCast(pending,count);
    for(int pass=0;pass<2;pass++) {
        for(int i=0;i<count;i++) {
            int c=pending[i];
            if(!c) continue;
            int a=Actor(c);
            if(a<0) continue;
            if(!pass && !occupants[a]) {
                occupants[a]=c;
                if(IsAlternate(a) && (teamSize>4 || ((incomingActors & (1<<a))!=0 &&
                    GetEntProp(c,Prop_Send,"m_survivorCharacter")==extraCodes[a%4]))) Apply(c,a);
                pending[i]=0;
            } else if(pass && teamSize>4) {
                for(int k=alternateStart;k<alternateStart+4;k++) if(!occupants[k]){
                    occupants[k]=c;
                    Apply(c,k);
                    break;
                }
            }
        }
    }
    if(incomingActors && teamSize && !healthQueued) {
        healthQueued=true;
        // MultiSlots sets a new bot's starter health on its own next frame.
        RequestFrame(RestoreHealth,generation);
    }
}
public void RestoreHealth(any epoch) {
    if(epoch!=generation) return;
    healthQueued=false;
    // The engine only recreates its initial four; subsequent MultiSlots
    // spawns do not fire player_transitioned. Use the checkpoint addon's
    // saved per-actor result for those arrivals in the same chapter handoff.
    for(int c=1;c<=MaxClients;c++) {
        if(!Survivor(c) || !IsPlayerAlive(c) || GetEntProp(c,Prop_Send,"m_isIncapacitated")) continue;
        int actor=Actor(c);
        if(actor<0 || !(incomingActors & (1<<actor))) continue;
        if(leftSafeArea && (IsFakeClient(c) || !incomingOwners[actor] ||
           GetSteamAccountID(c,false)!=incomingOwners[actor])) continue;
        char expression[300],saved[16];
        Format(expression,sizeof(expression),
            "(\"restHealVars\" in g_ModeScript && ((\"%s\".tolower()+\"_hp\") in g_ModeScript.restHealVars.healinfo)) ? g_ModeScript.restHealVars.healinfo[\"%s\".tolower()+\"_hp\"] : -1",actors[actor],actors[actor]);
        if(!L4D2_GetVScriptOutput(expression,saved,sizeof(saved))) continue;
        int hp;
        if(!StringToIntEx(saved,hp) || hp<=0) continue;
        int old=GetClientHealth(c);
        if(hp!=old) {
            float buffer=GetEntPropFloat(c,Prop_Send,"m_healthBuffer")-float(hp-old);
            SetEntityHealth(c,hp);
            SetEntPropFloat(c,Prop_Send,"m_healthBuffer",buffer>0.0 ? buffer : 0.0);
        }
        incomingActors&=~(1<<actor);
    }
}
/* 0=still reconciling, 1=ordinary stock actor, 2=pack-assigned actor finished. */
public any Native_CheckpointReady(Handle caller,int params){
    int c=GetNativeCell(1);
    if(!originalSet || scheduled || healthQueued || !Survivor(c)) return 0;
    int actor=Actor(c);
    if(actor<0 || (incomingActors&(1<<actor))) return 0;
    return assigned[c] ? 2 : 1;
}
public any Native_Prepare(Handle caller,int params) {
    int c=GetNativeCell(1);
    if(!originalSet || !Survivor(c) || Actor(c)<0) return false;
    Reconcile();
    return true;
}
void Schedule() {
    if(!scheduled) {scheduled=true;RequestFrame(NextFrame,generation);}
}
public void NextFrame(any epoch) {
    if(epoch!=generation) return;
    scheduled=false;
    Reconcile();
}
public void Changed(Event event,const char[] eventName,bool silent) {
    Schedule();
}
public void Replacement(Event event,const char[] eventName,bool silent) {
    int player=GetClientOfUserId(event.GetInt("player")),bot=GetClientOfUserId(event.GetInt("bot"));
    if(!player || !bot) return;
    bool entering=StrEqual(eventName,"bot_player_replace");
    int from=entering?bot:player, to=entering?player:bot;
    int role=assigned[from];
    Forget(to);
    if(role) {
        assigned[to]=role;
        if(Survivor(to)) Apply(to,role-1);
    }
    Forget(from);
    Schedule();
}
