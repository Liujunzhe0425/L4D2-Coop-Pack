// SPDX-License-Identifier: GPL-3.0-or-later
#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <left4dhooks>

native bool CoopPrepareSurvivorIdentity(int bot);

public Plugin myinfo = {
    name = "Coop automatic survivor entry",
    author = "L4D2 Coop Pack",
    description = "Complete the existing MultiSlots assignment for new cooperative players",
    version = "1.3"
};

// A pending entry belongs to one authenticated connection. Team changes by an
// established player (including going idle) never enqueue a second entry.
int pendingAccount[MAXPLAYERS+1];
bool finished[MAXPLAYERS+1];
bool explicitEntry[MAXPLAYERS+1];
int dispatchingJoin;
float nextAttempt[MAXPLAYERS+1];
int observedBot[MAXPLAYERS+1];
StringMap observersFromPriorMap;

int VerifiedAccount(int client) {
    if (!IsClientAuthorized(client)) return 0;
    // Match MultiSlots' validated Steam64 requirement. In LAN mode SourceMod
    // deliberately withholds this representation; a nonzero numeric ID alone
    // in that mode does not establish Steam backend verification.
    char steam64[32];
    if (!GetClientAuthId(client,AuthId_SteamID64,steam64,sizeof(steam64),true)) return 0;
    int account=GetSteamAccountID(client,true);
    if (account==0) return 0;
    for (int other=1; other<=MaxClients; other++) {
        if (other==client || !IsClientConnected(other) || IsFakeClient(other) || !IsClientAuthorized(other)) continue;
        if (GetSteamAccountID(other,true)==account) return 0;
    }
    return account;
}

public APLRes AskPluginLoad2(Handle myself, bool late, char[] error, int maxlen) {
    MarkNativeAsOptional("CoopPrepareSurvivorIdentity");
    return APLRes_Success;
}

public void OnPluginStart() {
    observersFromPriorMap = new StringMap();
    HookEvent("player_team", TeamChanged);
    HookEvent("player_bot_replace", WentIdle);
    AddCommandListener(StopAutomaticEntry, "go_away_from_keyboard");
    AddCommandListener(StopAutomaticEntry, "spectate");
    AddCommandListener(StopAutomaticEntry, "sm_afk");
    AddCommandListener(ExplicitJoin, "sm_join");
    AddCommandListener(ExplicitJoin, "sm_js");
    CreateTimer(0.25, CheckArrivals, _, TIMER_REPEAT);
}

public void OnMapEnd() {
    // SourceMod can fire fresh connection forwards when changing chapters.
    // Preserve an existing spectator's choice across that transition.
    observersFromPriorMap.Clear();
    char account[16];
    for (int c=1; c<=MaxClients; c++) {
        if (!IsClientInGame(c) || IsFakeClient(c) || GetClientTeam(c)!=1 || pendingAccount[c]) continue;
        int accountId=VerifiedAccount(c);
        if (accountId==0) continue;
        FormatEx(account,sizeof(account),"%u",accountId);
        observersFromPriorMap.SetValue(account,1);
    }
}

public void OnClientConnected(int c) {
    pendingAccount[c]=0;
    finished[c]=false;
    explicitEntry[c]=false;
    observedBot[c]=0;
}

public void OnClientPostAdminCheck(int c) {
    if (IsFakeClient(c) || IsClientSourceTV(c)) return;
    int accountId=VerifiedAccount(c);
    if (accountId==0) return;
    char account[16];
    FormatEx(account,sizeof(account),"%u",accountId);
    if (observersFromPriorMap.Remove(account)) {finished[c]=true;return;}
    if (GetClientTeam(c)>1 || finished[c]) return;
    pendingAccount[c]=accountId;
    nextAttempt[c]=GetEngineTime()+1.0;
}

public void OnClientDisconnect(int c) {
    pendingAccount[c]=0;
    finished[c]=false;
    explicitEntry[c]=false;
    observedBot[c]=0;
    nextAttempt[c]=0.0;
}

public Action StopAutomaticEntry(int c, const char[] command, int argc) {
    if (c>0) Finish(c);
    return Plugin_Continue;
}

public Action ExplicitJoin(int c, const char[] command, int argc) {
    if (c==0 || c==dispatchingJoin || !IsClientInGame(c) || IsFakeClient(c) || IsClientInKickQueue(c)
        || GetClientTeam(c)!=1 || !LibraryExists("l4dmultislots") || L4D_GetGameModeType()!=GAMEMODE_COOP)
        return Plugin_Continue;
    ConVar block=FindConVar("l4d_multislots_join_command_block");
    int account=VerifiedAccount(c);
    if (account==0 || block==null || block.BoolValue || !CheckCommandAccess(c,command,0))
        return Plugin_Continue;
    if (!explicitEntry[c] || pendingAccount[c]!=account) {
        explicitEntry[c]=true;
        finished[c]=false;
        pendingAccount[c]=account;
        observedBot[c]=0;
        // The original MultiSlots handler will receive this same command now.
        nextAttempt[c]=GetEngineTime()+5.0;
    }
    return Plugin_Continue;
}

void Finish(int c) {
    pendingAccount[c]=0;
    finished[c]=true;
    explicitEntry[c]=false;
}
public void TeamChanged(Event event,const char[] name,bool silent) {
    int c=GetClientOfUserId(event.GetInt("userid"));
    if (c && (event.GetInt("team")>=2 || event.GetInt("oldteam")>=2)) Finish(c);
}
public void WentIdle(Event event,const char[] name,bool silent) {
    int c=GetClientOfUserId(event.GetInt("player"));
    if (c) Finish(c);
}

public Action CheckArrivals(Handle timer) {
    int first=1;
    while (first<=MaxClients && !pendingAccount[first]) first++;
    if (first>MaxClients || !LibraryExists("l4dmultislots") || L4D_GetGameModeType()!=GAMEMODE_COOP)
        return Plugin_Continue;

    int humans, survivors, available, botFor[MAXPLAYERS+1];
    for (int i=1; i<=MaxClients; i++) {
        if (!IsClientInGame(i) || IsClientInKickQueue(i)) continue;
        bool fake=IsFakeClient(i);
        if (!fake) humans++;
        if (GetClientTeam(i)!=2) continue;
        survivors++;
        if (!fake || !HasEntProp(i,Prop_Send,"m_humanSpectatorUserID")) continue;
        int uid=GetEntProp(i,Prop_Send,"m_humanSpectatorUserID");
        if (uid<=0) {
            available++;
        } else {
            int owner=GetClientOfUserId(uid);
            if (owner) botFor[owner]=i;
        }
    }
    // The engine normally admits the original four. Enter an enlarged roster
    // only when MultiSlots has added a survivor or a fifth human is present.
    bool expanded=survivors>4 || humans>4;
    ConVar limit=FindConVar("l4d_multislots_max_survivors");
    ConVar block=FindConVar("l4d_multislots_join_command_block");
    ConVar fullAuth=FindConVar("l4d_multislots_steamid_validate");
    if (limit==null || block==null || block.BoolValue || fullAuth==null || !fullAuth.BoolValue) return Plugin_Continue;
    float now=GetEngineTime();
    bool requested;
    for (int c=first; c<=MaxClients; c++) {
        if (!pendingAccount[c] || !IsClientInGame(c) || IsClientInKickQueue(c) || GetClientTeam(c)!=1) continue;
        if (!expanded && !explicitEntry[c]) continue;
        if (!explicitEntry[c] && !CheckCommandAccess(c,"sm_join",0)) continue;
        if (VerifiedAccount(c)!=pendingAccount[c]) {
            Finish(c);
            continue;
        }
        int bot=botFor[c];
        if (!bot || !IsClientInGame(bot) || !IsFakeClient(bot) || IsClientInKickQueue(bot)) {
            observedBot[c]=0;
            // Serialize requests. MultiSlots owns free bot selection, spawn,
            // caps, authentication and reconnect policy, including manual !join.
            if (!requested && now>=nextAttempt[c] && (available>0 || survivors<limit.IntValue)) {
                nextAttempt[c]=now+5.0;
                dispatchingJoin=c;
                FakeClientCommand(c,"sm_join");
                dispatchingJoin=0;
                requested=true;
            }
            continue;
        }
        int serial=GetClientSerial(bot);
        if (observedBot[c]!=serial) {
            observedBot[c]=serial;
            // MultiSlots completes its spawn setup next frame. Confirm that the
            // exact same bot still belongs to this user on the following scan.
            nextAttempt[c]=now;
            continue;
        }
        if (now<nextAttempt[c]) continue;
        nextAttempt[c]=now+0.5;
        if (GetFeatureStatus(FeatureType_Native,"CoopPrepareSurvivorIdentity")==FeatureStatus_Available
            && !CoopPrepareSurvivorIdentity(bot)) continue;
        if (GetEntProp(bot,Prop_Send,"m_humanSpectatorUserID")!=GetClientUserId(c)) continue;
        bool explicitRequest=explicitEntry[c];
        if (L4D_TakeOverBot(c) && GetClientTeam(c)==2) {
            Finish(c);
            LogMessage("Completed MultiSlots %s: user %d, assigned bot serial %d",
                       explicitRequest ? "requested join" : "arrival",GetClientUserId(c),serial);
        }
    }
    return Plugin_Continue;
}
