#include <sourcemod>
#include <sdktools>

public Plugin myinfo = { name = "Co-op sight selection", author = "Local", description = "Reports each survivor's equipped weapon to their sight control.", version = "1.0", url = "" };
int lastRef[MAXPLAYERS+1];
bool lastDual[MAXPLAYERS+1];

public void OnClientPutInServer(int client) { lastRef[client] = -2; }
public void OnMapStart() { for (int c=1; c<=MaxClients; c++) lastRef[c] = -2; }
public void OnClientDisconnect(int client) { lastRef[client] = -2; }
bool UsesIronSights(const char[] cls) {
    static const char guns[][] = {
        "weapon_pistol","weapon_pistol_magnum","weapon_smg","weapon_smg_silenced","weapon_smg_mp5",
        "weapon_pumpshotgun","weapon_shotgun_chrome","weapon_autoshotgun","weapon_shotgun_spas",
        "weapon_rifle","weapon_rifle_ak47","weapon_rifle_desert","weapon_rifle_m60","weapon_grenade_launcher"
    };
    for (int i=0; i<sizeof(guns); i++) if (StrEqual(guns[i],cls)) return true;
    return false;
}
public void OnPlayerRunCmdPost(int client, int buttons, int impulse, const float vel[3], const float angles[3], int weapon, int subtype, int cmdnum, int tickcount, int seed, const int mouse[2]) {
    if (IsFakeClient(client)) return;
    int gun = -1;
    if (GetClientTeam(client)==2 && IsPlayerAlive(client))
        gun = GetEntPropEnt(client,Prop_Send,"m_hActiveWeapon");
    int ref = gun > MaxClients ? EntIndexToEntRef(gun) : -1;
    bool dual = gun > MaxClients && HasEntProp(gun,Prop_Send,"m_isDualWielding") && GetEntProp(gun,Prop_Send,"m_isDualWielding") != 0;
    if (lastRef[client] == ref && lastDual[client] == dual) return;
    lastRef[client] = ref;
    lastDual[client] = dual;
    char cls[48] = "none";
    if (gun > MaxClients) GetEntityClassname(gun,cls,sizeof(cls));
    int slot = UsesIronSights(cls) ? 1 : 0;
    if (dual && StrEqual(cls,"weapon_pistol")) slot=2;
    ClientCommand(client,"coop_sight_equip %d %d %s",ref,slot,cls);
}
