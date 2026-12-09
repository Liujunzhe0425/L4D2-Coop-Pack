#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <left4dhooks>

public Plugin myinfo = {
    name = "Co-op team roster", author = "L4D2 Coop Pack", description = "Publishes surviving, downed and dead teammates and local survivor arm identity to the expanded client HUD.", version = "2.1"
};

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
char lastSent[MAXPLAYERS + 1][256];
float lastTime[MAXPLAYERS + 1];

public void OnPluginStart() {
    pillDecay = FindConVar("pain_pills_decay_rate");
    HookEvent("player_team", TeamChanged, EventHookMode_Post);
    CreateTimer(0.25, Publish, _, TIMER_REPEAT);
}

public void OnMapStart() {
    for (int i = 1; i <= MaxClients; i++) Reset(i);
}
public void OnClientPutInServer(int client) {
    Reset(client);
    if (arrivalUser[client]!=GetClientUserId(client)) {
        arrival[client]=0;
        arrivalUser[client]=GetClientUserId(client);
    }
}
public void OnClientDisconnect(int client) { arrival[client]=0; arrivalUser[client]=0; }
void MarkArrival(int client) {
    int uid=GetClientUserId(client);
    if (!arrival[client] || arrivalUser[client]!=uid) {
        arrivalUser[client]=uid;arrival[client]=++nextArrival;
    }
}
public void TeamChanged(Event event,const char[] name,bool silent) {
    int client=GetClientOfUserId(event.GetInt("userid"));
    if(client && event.GetInt("team")==2)MarkArrival(client);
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
    char members[256], line[36];
    int count, ownFace[MAXPLAYERS + 1], ownArm[MAXPLAYERS + 1], oldBankCount;
    bool oldBank[MAXPLAYERS + 1];
    int mission=L4D2_GetSurvivorSetMap();
    float now = GetGameTime();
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
        StrCat(members, sizeof(members), line);
    }
    int l4d1 = (mission == 1) ? 1 : 0;
    for (int i = 1; i <= MaxClients; i++) {
        if (!IsClientInGame(i) || IsFakeClient(i)) continue;
        char message[256];
        if (GetClientTeam(i) == 2 && count<=8) {
            bool showRoster=count>=5 || (count>=2 && oldBankCount>(oldBank[i]?1:0));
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
