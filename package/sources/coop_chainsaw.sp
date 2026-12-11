#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <sdkhooks>

public Plugin myinfo = {name="Co-op chainsaw", author="Local", description="Carried saw fuel and starting threshold", version="1.0"};
#define CHAINSAW_MAX_FUEL 250.0
#define REGEN_PER_SEC (250.0 / 480.0)
#define DRAIN_PER_SEC (250.0 / 30.0)
#define START_THRESHOLD 12.5
float g_Fuel[2049], g_LastNotice[MAXPLAYERS+1], previousTime;
bool g_FuelInit[2049], g_Sawing[MAXPLAYERS+1], g_WasAttack[MAXPLAYERS+1];

bool IsSaw(int weapon) {
    char classname[32];
    return weapon>MaxClients && weapon<sizeof(g_Fuel) && IsValidEntity(weapon)
        && GetEntityClassname(weapon,classname,sizeof(classname)) && StrEqual(classname,"weapon_chainsaw");
}
void InitFuel(int w) {
    int clip=GetEntProp(w,Prop_Send,"m_iClip1");
    if(!g_FuelInit[w] || clip>RoundToFloor(g_Fuel[w])+2) {
        g_FuelInit[w]=true;
        g_Fuel[w]=float(clip);
        if(g_Fuel[w]>CHAINSAW_MAX_FUEL) g_Fuel[w]=CHAINSAW_MAX_FUEL;
    }
}
void ResetPlayer(int c) {
    g_WasAttack[c]=false;
    g_Sawing[c]=false;
    g_LastNotice[c]=-2.0;
}
public void OnMapStart() {
    previousTime=GetGameTime();
    for(int i=0;i<sizeof(g_Fuel);i++) { g_Fuel[i]=0.0; g_FuelInit[i]=false; }
    for(int c=1;c<=MaxClients;c++) ResetPlayer(c);
}
public void OnPluginStart() {
    for(int c=1;c<=MaxClients;c++) if(IsClientInGame(c)) OnClientPutInServer(c);
}
public void OnClientPutInServer(int c) {
    ResetPlayer(c);
    SDKHook(c,SDKHook_WeaponSwitchPost,Switched);
}
public void OnClientDisconnect(int c) { ResetPlayer(c); }
public void OnEntityDestroyed(int w) {
    if(w>MaxClients && w<sizeof(g_Fuel)){g_FuelInit[w]=false;g_Fuel[w]=0.0;}
}
public void Switched(int c,int w) {
    g_Sawing[c]=false;
    g_WasAttack[c]=false;
    if(!IsSaw(w)) return;
    InitFuel(w);
    float now=GetGameTime();
    SetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack",now);
    SetEntPropFloat(w,Prop_Send,"m_flTimeWeaponIdle",now);
    SetEntPropFloat(c,Prop_Send,"m_flNextAttack",now);
}
public Action OnPlayerRunCmd(int c,int &buttons) {
    if(IsFakeClient(c) || !IsPlayerAlive(c) || GetClientTeam(c)!=2) return Plugin_Continue;
    int w=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon");
    if(!IsSaw(w)) return Plugin_Continue;
    InitFuel(w);
    if(!(buttons & IN_ATTACK) || GetEntProp(c,Prop_Send,"m_isIncapacitated")) {
        g_Sawing[c]=false; g_WasAttack[c]=false;
        return Plugin_Continue;
    }
    bool edge=!g_WasAttack[c];
    g_WasAttack[c]=true;
    if(!g_Sawing[c] && g_Fuel[w]<START_THRESHOLD) {
        float now=GetGameTime();
        if((edge && now-g_LastNotice[c]>=1.5) || now-g_LastNotice[c]>=2.0) {
            int seconds=RoundToCeil((START_THRESHOLD-g_Fuel[w])/REGEN_PER_SEC);
            ClientCommand(c,"coop_skill_notice %d 4 0 %d",c,seconds>15?15:seconds);
            g_LastNotice[c]=now;
        }
        buttons &= ~IN_ATTACK;
        return Plugin_Changed;
    }
    g_Sawing[c]=true;
    return Plugin_Continue;
}
public void OnGameFrame() {
    float now=GetGameTime(), dt=now-previousTime;
    previousTime=now;
    if(dt<=0.0) return;
    if(dt>0.25) dt=0.25;
    for(int c=1;c<=MaxClients;c++) {
        if(!IsClientInGame(c) || GetClientTeam(c)!=2 || !IsPlayerAlive(c)) continue;
        int w=GetPlayerWeaponSlot(c,1);
        if(!IsSaw(w)) continue;
        InitFuel(w);
        bool cutting=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon")==w && !GetEntProp(c,Prop_Send,"m_isIncapacitated") && (GetClientButtons(c)&IN_ATTACK);
        if(IsFakeClient(c)) g_Sawing[c]=cutting && (g_Sawing[c] || g_Fuel[w]>=START_THRESHOLD);
        g_Fuel[w]+=REGEN_PER_SEC*dt;
        if(cutting && g_Sawing[c]) g_Fuel[w]-=DRAIN_PER_SEC*dt;
        if(g_Fuel[w]<=0.0 && g_Sawing[c]) {
            g_Fuel[w]=0.0; g_Sawing[c]=false;
            if(!IsFakeClient(c)) ClientCommand(c,"coop_skill_notice %d 5 0 0",c);
            g_LastNotice[c]=now;
            SetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack",now+0.2);
        }
        if(g_Fuel[w]>CHAINSAW_MAX_FUEL) g_Fuel[w]=CHAINSAW_MAX_FUEL;
        // Retail CChainsaw can consume one native fuel unit inside PrimaryAttack.
        // Keep that private last unit until input is released. The gauge rounds it to empty.
        int clip=RoundToFloor(g_Fuel[w]);
        int floor=cutting && g_Sawing[c]?2:1;
        if(clip<floor)clip=floor;
        if(GetEntProp(w,Prop_Send,"m_iClip1")!=clip) SetEntProp(w,Prop_Send,"m_iClip1",clip);
    }
}
