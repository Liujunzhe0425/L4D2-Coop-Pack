#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <sdkhooks>

public Plugin myinfo = {
    name = "Co-op grenade launcher",
    author = "Local",
    description = "Refill the primary launcher to 44 total without loading the magazine",
    version = "2.0"
};
static const int MAGAZINE = 4;
static const int NOMINAL_RESERVE = 40;


public void OnPluginStart(){
    int pile = -1;
    while((pile = FindEntityByClassname(pile, "weapon_ammo_spawn")) != -1)
        SDKHook(pile, SDKHook_UsePost, AmmoPileUsed);
}

public void OnConfigsExecuted(){
    // This remains the ordinary engine reserve cap. The pile may top up a
    // partly loaded magazine's missing rounds into reserve, up to 44 total.
    ConVar maxReserve = FindConVar("ammo_grenadelauncher_max");
    if(maxReserve != null) maxReserve.IntValue = NOMINAL_RESERVE;
}

public void OnEntityCreated(int entity, const char[] classname){
    if(entity > MaxClients && StrEqual(classname, "weapon_ammo_spawn"))
        SDKHook(entity, SDKHook_UsePost, AmmoPileUsed);
}

public void AmmoPileUsed(int pile, int activator, int caller, UseType type, float value){
    if(activator < 1 || activator > MaxClients || !IsClientInGame(activator)
        || GetClientTeam(activator) != 2 || !IsPlayerAlive(activator)
        || GetEntProp(activator, Prop_Send, "m_isIncapacitated") != 0)
        return;
    // Read slot 0, not m_hActiveWeapon: the pile works while holding any item.
    int launcher = GetPlayerWeaponSlot(activator, 0);
    char name[40];
    if(launcher <= MaxClients || !GetEntityClassname(launcher, name, sizeof(name))
        || !StrEqual(name, "weapon_grenade_launcher"))
        return;
    int clip = GetEntProp(launcher, Prop_Send, "m_iClip1");
    int ammo = GetEntProp(launcher, Prop_Send, "m_iPrimaryAmmoType");
    if(clip < 0 || clip > MAGAZINE || ammo < 0
        || ammo >= GetEntPropArraySize(activator, Prop_Send, "m_iAmmo"))
        return;
    int reserve = MAGAZINE + NOMINAL_RESERVE - clip;
    if(GetEntProp(activator, Prop_Send, "m_iAmmo", 4, ammo) != reserve)
        SetEntProp(activator, Prop_Send, "m_iAmmo", reserve, 4, ammo);
}
