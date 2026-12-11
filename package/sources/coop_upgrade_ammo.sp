#pragma semicolon 1
#pragma newdecls required

#include <sourcemod>
#include <sdktools>
#include <sdkhooks>
#include <dhooks>

public Plugin myinfo =
{
    name = "Co-op upgrade ammunition and sentry rules",
    author = "Local",
    description = "Restrict upgrade rounds and regulate each team's active sentries",
    version = "1.2"
};

static const char g_DeployedPacks[][] =
{
    "upgrade_ammo_incendiary",
    "upgrade_ammo_explosive"
};
// This order is also the private HUD event 6 wire format. Use live entity
// names rather than per-owner counts: a building can outlive its builder.
static const char g_HeldPacks[][] =
{
    "weapon_upgradepack_explosive",
    "weapon_upgradepack_incendiary"
};
static const char g_TurretNames[][] =
{
    "tf2_coop_sentry_standard",
    "tf2_coop_sentry_mini"
};
static const char g_TurretThinker[] = "tf2_coop_sentry_limit_v1";
static const int EFL_KILLME = (1 << 0);
DynamicDetour g_Begin;
DynamicDetour g_Complete;
DynamicDetour g_GrantUpgrade;
Handle g_Cancel;
bool g_NativeGuard;
int g_ReserveRef[sizeof(g_HeldPacks)];
bool g_NoticeLatched[MAXPLAYERS + 1];
int g_BlockedAttackRef[MAXPLAYERS + 1];

void ResetReservations()
{
    for (int i = 0; i < sizeof(g_ReserveRef); i++)
        g_ReserveRef[i] = INVALID_ENT_REFERENCE;
    for (int c = 1; c <= MaxClients; c++)
    {
        g_NoticeLatched[c] = false;
        g_BlockedAttackRef[c] = INVALID_ENT_REFERENCE;
    }
}

public void OnPluginStart()
{
    ResetReservations();
    HookEvent("round_start", OnRoundStart, EventHookMode_PostNoCopy);
    for (int i = 0; i < sizeof(g_DeployedPacks); i++)
    {
        int pack = -1;
        while ((pack = FindEntityByClassname(pack, g_DeployedPacks[i])) != -1)
            SDKHook(pack, SDKHook_Use, OnDeployedPackUse);
    }

    GameData data = new GameData("coop_upgrade_ammo");
    if (data != null)
    {
        if (data.GetMemSig("CoopUpgradeAmmo::GrantPrimaryUpgrade") != Address_Null)
            g_GrantUpgrade = DynamicDetour.FromConf(data, "CoopUpgradeAmmo::GrantPrimaryUpgrade");
        if (data.GetMemSig("CoopUpgradeAmmo::BeginUse") != Address_Null
            && data.GetMemSig("CoopUpgradeAmmo::CompleteUse") != Address_Null
            && data.GetMemSig("CoopUpgradeAmmo::CancelUse") != Address_Null)
        {
            g_Begin = DynamicDetour.FromConf(data, "CoopUpgradeAmmo::BeginUse");
            g_Complete = DynamicDetour.FromConf(data, "CoopUpgradeAmmo::CompleteUse");
            StartPrepSDKCall(SDKCall_Entity);
            PrepSDKCall_SetFromConf(data, SDKConf_Signature, "CoopUpgradeAmmo::CancelUse");
            g_Cancel = EndPrepSDKCall();
        }
        delete data;
    }

    if (g_Begin != null && g_Complete != null && g_Cancel != null
        && g_Begin.Enable(Hook_Pre, OnPackBegin))
    {
        bool reserve = g_Begin.Enable(Hook_Post, OnPackBegan);
        if (reserve)
        {
            g_NativeGuard = g_Complete.Enable(Hook_Pre, OnPackComplete);
            if (!g_NativeGuard)
                g_Begin.Disable(Hook_Post, OnPackBegan);
        }
        if (!g_NativeGuard)
            g_Begin.Disable(Hook_Pre, OnPackBegin);
    }
    if (!g_NativeGuard)
        LogError("Native bot-deployment/sentry guard unavailable on this game build; input-only fallback active.");
    if (g_GrantUpgrade == null || !g_GrantUpgrade.Enable(Hook_Pre, OnGrantPrimaryUpgrade))
        LogError("Native primary-upgrade guard unavailable on this game build; deployed pack Use hooks remain active.");
}

public void OnMapStart() { ResetReservations(); }
public void OnRoundStart(Event e, const char[] name, bool quiet) { ResetReservations(); }
public void OnClientDisconnect(int c)
{
    g_NoticeLatched[c] = false;
    g_BlockedAttackRef[c] = INVALID_ENT_REFERENCE;
}

public void OnEntityCreated(int entity, const char[] classname)
{
    if (entity > MaxClients && IsDeployedPack(classname))
        SDKHook(entity, SDKHook_Use, OnDeployedPackUse);
}

bool IsDeployedPack(const char[] classname)
{
    for (int i = 0; i < sizeof(g_DeployedPacks); i++)
        if (StrEqual(classname, g_DeployedPacks[i]))
            return true;
    return false;
}

int HeldPackKind(int weapon)
{
    char classname[40];
    if (weapon <= MaxClients || !IsValidEntity(weapon)
        || !GetEntityClassname(weapon, classname, sizeof(classname)))
        return -1;
    for (int i = 0; i < sizeof(g_HeldPacks); i++)
        if (StrEqual(classname, g_HeldPacks[i]))
            return i;
    return -1;
}

bool IsSurvivor(int client)
{
    return client >= 1 && client <= MaxClients && IsClientInGame(client)
        && GetClientTeam(client) == 2;
}

int WeaponOwner(int weapon)
{
    // Read the weapon's native combat owner; a bot takeover can change it.
    return HasEntProp(weapon, Prop_Send, "m_hOwner")
        ? GetEntPropEnt(weapon, Prop_Send, "m_hOwner")
        : GetEntPropEnt(weapon, Prop_Send, "m_hOwnerEntity");
}

bool HasNamedLiveEntity(const char[] classname, const char[] targetname)
{
    int e = -1;
    char name[64];
    while ((e = FindEntityByClassname(e, classname)) != -1)
    {
        if (HasEntProp(e, Prop_Data, "m_iEFlags")
            && (GetEntProp(e, Prop_Data, "m_iEFlags") & EFL_KILLME))
            continue;
        GetEntPropString(e, Prop_Data, "m_iName", name, sizeof(name));
        if (StrEqual(name, targetname))
            return true;
    }
    return false;
}

bool SentryLimitsActive()
{
    // If this optional VPK is disabled there are no turrets to reserve.
    return HasNamedLiveEntity("info_target", g_TurretThinker);
}

bool ReservedByOther(int kind, int weapon)
{
    int ref = g_ReserveRef[kind];
    int pending = EntRefToEntIndex(ref);
    if (pending <= MaxClients || HeldPackKind(pending) != kind)
    {
        g_ReserveRef[kind] = INVALID_ENT_REFERENCE;
        return false;
    }
    if (pending == weapon)
        return false;

    // The native action flag is set only during an active uninterrupted
    // deployment. Changing weapons, cancellation, dropping and takeover
    // release the claim without changing the engine's deployment duration.
    int owner = WeaponOwner(pending);
    if (!IsSurvivor(owner) || IsFakeClient(owner) || !IsPlayerAlive(owner)
        || GetEntPropEnt(owner, Prop_Send, "m_hActiveWeapon") != pending
        || !HasEntProp(pending, Prop_Send, "m_bPerformingAction")
        || !GetEntProp(pending, Prop_Send, "m_bPerformingAction"))
    {
        g_ReserveRef[kind] = INVALID_ENT_REFERENCE;
        return false;
    }
    return true;
}

bool SentrySlotTaken(int kind, int weapon)
{
    // Spawn() canonicalizes prop_dynamic_override to prop_dynamic. Accept the
    // exact negotiated name under either class, including its spawn frame.
    return HasNamedLiveEntity("prop_dynamic", g_TurretNames[kind])
        || HasNamedLiveEntity("prop_dynamic_override", g_TurretNames[kind])
        || ReservedByOther(kind, weapon);
}

void SentryNotice(int owner, int kind)
{
    if (g_NoticeLatched[owner])
        return;
    g_NoticeLatched[owner] = true;
    // Only this survivor sees it; reuse the normal two-second skill/saw HUD.
    ClientCommand(owner, "coop_skill_notice %d 6 %d 0", owner, kind);
}

public MRESReturn OnPackBegin(int weapon, DHookReturn result, DHookParam params)
{
    int kind = HeldPackKind(weapon);
    if (kind < 0)
        return MRES_Ignored;
    int owner = WeaponOwner(weapon);
    if (!IsSurvivor(owner))
        return MRES_Ignored;

    bool bot = IsFakeClient(owner);
    if (!bot && (!SentryLimitsActive() || !SentrySlotTaken(kind, weapon)))
        return MRES_Ignored;
    if (!bot)
        SentryNotice(owner, kind);

    result.Value = false;
    return MRES_Supercede;
}

public MRESReturn OnPackBegan(int weapon, DHookReturn result, DHookParam params)
{
    if (!result.Value)
        return MRES_Ignored;
    int kind = HeldPackKind(weapon);
    if (kind < 0)
        return MRES_Ignored;
    int owner = WeaponOwner(weapon);
    if (IsSurvivor(owner) && !IsFakeClient(owner) && SentryLimitsActive())
        g_ReserveRef[kind] = EntIndexToEntRef(weapon);
    return MRES_Ignored;
}

public MRESReturn OnPackComplete(int weapon)
{
    int kind = HeldPackKind(weapon);
    if (kind < 0)
        return MRES_Ignored;
    int owner = WeaponOwner(weapon);
    if (!IsSurvivor(owner))
        return MRES_Ignored;
    bool bot = IsFakeClient(owner);
    if (!bot && (!SentryLimitsActive() || !SentrySlotTaken(kind, weapon)))
        return MRES_Ignored;
    if (!bot)
        SentryNotice(owner, kind);

    // The untouched native completion would remove the held pack before
    // it emits the deployment event. Cancel its progress without that step.
    SDKCall(g_Cancel, weapon);
    return MRES_Supercede;
}

public Action OnPlayerRunCmd(int client, int &buttons)
{
    int attack = buttons & (IN_ATTACK | IN_ATTACK2);
    if (!(attack & IN_ATTACK))
    {
        g_NoticeLatched[client] = false;
        g_BlockedAttackRef[client] = INVALID_ENT_REFERENCE;
    }
    if (!attack || !IsSurvivor(client) || !IsPlayerAlive(client))
        return Plugin_Continue;

    bool bot = IsFakeClient(client);
    if ((bot && g_NativeGuard) || (!bot && !(attack & IN_ATTACK)))
        return Plugin_Continue;
    int held = GetEntPropEnt(client, Prop_Send, "m_hActiveWeapon");
    int kind = HeldPackKind(held);
    if (kind < 0)
        return Plugin_Continue;

    if (bot)
    {
        buttons &= ~(IN_ATTACK | IN_ATTACK2);
        return Plugin_Changed;
    }

    int ref = EntIndexToEntRef(held);
    if (g_BlockedAttackRef[client] != ref)
    {
        if (!SentryLimitsActive() || !SentrySlotTaken(kind, held))
            return Plugin_Continue;
        g_BlockedAttackRef[client] = ref;
        SentryNotice(client, kind);
    }
    // Do not start the stock weapon action. A held, rejected click also
    // cannot suddenly deploy if the slot opens; a fresh press can try.
    // Right mouse still rotates the blueprint.
    buttons &= ~IN_ATTACK;
    return Plugin_Changed;
}

bool BlocksSpecialAmmo(int client)
{
    if (!IsSurvivor(client))
        return false;

    // The engine grants firearm upgrades to slot 0, even if the active
    // item is a pistol or medkit. Do not modify live ammo, clips or lasers.
    char classname[40];
    int primary = GetPlayerWeaponSlot(client, 0);
    return primary > MaxClients && GetEntityClassname(primary, classname, sizeof(classname))
        && (StrEqual(classname, "weapon_grenade_launcher")
            || StrEqual(classname, "weapon_rifle_m60"));
}

public MRESReturn OnGrantPrimaryUpgrade(int client, DHookReturn result, DHookParam params)
{
    // Native engine enum: incendiary = 0, explosive = 1, laser sight = 2.
    // Native pickups, map triggers and VScript GiveUpgrade converge here.
    // A false return also leaves the pack unused for this survivor.
    int kind = params.Get(1);
    if ((kind != 0 && kind != 1) || !BlocksSpecialAmmo(client))
        return MRES_Ignored;
    result.Value = false;
    return MRES_Supercede;
}

public Action OnDeployedPackUse(int pack, int activator, int caller, UseType type, float value)
{
    // Preserve the entity-level veto as a second line and as a fallback on
    // a new engine build. This never changes who else can use the pack.
    return BlocksSpecialAmmo(activator) ? Plugin_Handled : Plugin_Continue;
}
