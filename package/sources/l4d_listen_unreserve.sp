#include <sourcemod>

#define PLUGIN_VERSION "1.1.0"

ConVar g_hTrigger;
ConVar g_hSlots;
bool g_bUnreserved;

public Plugin myinfo =
{
    name = "L4D2 Listen 8-Player Manager",
    author = "Local",
    description = "Keeps a local listen server at eight slots and removes the four-player lobby reservation",
    version = PLUGIN_VERSION,
    url = ""
};

public void OnPluginStart()
{
    CreateConVar("l4d_listen_unreserve_version", PLUGIN_VERSION, "Local listen-server lobby unreserve version", FCVAR_NOTIFY|FCVAR_DONTRECORD);
    g_hTrigger = CreateConVar("l4d_listen_unreserve_trigger", "4", "Number of real players required before removing the lobby reservation", FCVAR_NOTIFY, true, 1.0, true, 8.0);
    g_hSlots = CreateConVar("l4d_listen_slots", "8", "Maximum and visible player slots for the local listen server", FCVAR_NOTIFY, true, 4.0, true, 8.0);
    AutoExecConfig(true, "l4d_listen_unreserve");
    CreateTimer(1.0, Timer_ApplySlots, _, TIMER_FLAG_NO_MAPCHANGE);
    CreateTimer(5.0, Timer_CheckPlayers, _, TIMER_FLAG_NO_MAPCHANGE);
}

public void OnMapStart()
{
    g_bUnreserved = false;
    CreateTimer(1.0, Timer_ApplySlots, _, TIMER_FLAG_NO_MAPCHANGE);
    CreateTimer(5.0, Timer_CheckPlayers, _, TIMER_FLAG_NO_MAPCHANGE);
}

public void OnClientPutInServer(int client)
{
    if (client > 0 && !IsFakeClient(client))
        CreateTimer(1.0, Timer_CheckPlayers, _, TIMER_FLAG_NO_MAPCHANGE);
}

public Action Timer_CheckPlayers(Handle timer)
{
    if (g_bUnreserved)
        return Plugin_Stop;

    int realPlayers;
    for (int i = 1; i <= MaxClients; i++)
    {
        if (IsClientInGame(i) && !IsFakeClient(i))
            realPlayers++;
    }

    if (realPlayers >= g_hTrigger.IntValue)
    {
        // L4DToolZ exposes sv_cookie; zero removes the lobby reservation.
        ServerCommand("sv_cookie 0");
        ConVar lobbyOnly = FindConVar("sv_allow_lobby_connect_only");
        if (lobbyOnly != null)
            lobbyOnly.SetInt(0);
        ServerExecute();
        g_bUnreserved = true;
        LogMessage("Removed local lobby reservation at %d real players; slots 5-8 are now connectable.", realPlayers);
    }

    return Plugin_Stop;
}

public Action Timer_ApplySlots(Handle timer)
{
    ApplySlotSettings();
    return Plugin_Stop;
}

void ApplySlotSettings()
{
    int slots = g_hSlots.IntValue;

    // L4DToolZ provides sv_maxplayers after the server plugins are loaded.
    ConVar maxPlayers = FindConVar("sv_maxplayers");
    if (maxPlayers != null)
        maxPlayers.SetInt(slots);
    else
        ServerCommand("sv_maxplayers %d", slots);

    ConVar visibleMaxPlayers = FindConVar("sv_visiblemaxplayers");
    if (visibleMaxPlayers != null)
        visibleMaxPlayers.SetInt(slots);

    ConVar lobbyOnly = FindConVar("sv_allow_lobby_connect_only");
    if (lobbyOnly != null)
        lobbyOnly.SetInt(0);

    ServerExecute();
    LogMessage("Applied persistent local server settings: sv_maxplayers=%d, sv_visiblemaxplayers=%d.", slots, slots);
}
