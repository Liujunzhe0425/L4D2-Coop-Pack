#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
public Plugin myinfo = {name="Co-op grenade launcher",author="Local",description="Keep the launcher in its magazine-only firing mode",version="1.0"};
// The installed Manual Gun Switch owns the empty-state sentinel: the native HUD
// shows 0, repeated fire produces no shots, and the same entity refills at a pile.
// Forcing its private clip to 0 makes the retail client select the pistol.
public Action OnPlayerRunCmd(int client,int &buttons) {
    if(!(buttons & IN_RELOAD) || !IsPlayerAlive(client) || GetClientTeam(client)!=2) return Plugin_Continue;
    int w=GetEntPropEnt(client,Prop_Send,"m_hActiveWeapon");
    char name[40];
    if(w<=MaxClients || !GetEntityClassname(w,name,sizeof(name)) || !StrEqual(name,"weapon_grenade_launcher")) return Plugin_Continue;
    buttons &= ~IN_RELOAD;
    return Plugin_Changed;
}
