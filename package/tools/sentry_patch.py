"""Derive the shipped TF2 Sentry script changes from the sealed Workshop base.

The input digest is the engineer_sentry member of the exact archived
local_3828748697.vpk. No script assets or textures are fetched or embedded.
"""
from hashlib import sha256

MEMBER = "scripts/vscripts/engineer_sentry.nut"
BASE_SHA256 = "1ae9b6b8113c97353ace5bb21f7c7db973215481adee4cbd5901882df83b7c41"
BASE_VPK_SHA256 = "84c03253ab252579aff9b7076c8fde70d8a47c5b57b52e05db50c800b6db4a96"


def patch_engineer_sentry(data: bytes) -> bytes:
    if sha256(data).hexdigest() != BASE_SHA256:
        raise ValueError("Unexpected sealed Engineer Sentry script member")
    script = data.decode("utf-8")

    def replace(old: str, new: str) -> None:
        nonlocal script
        if script.count(old) != 1:
            raise ValueError(f"Engineer Sentry patch anchor count: {old[:80]}")
        script = script.replace(old, new, 1)

    def region(start: str, end: str, new: str) -> None:
        nonlocal script
        if script.count(start) != 1 or script.count(end) != 1:
            raise ValueError(f"Engineer Sentry patch boundary: {start}")
        left = script.index(start)
        right = script.index(end, left + len(start))
        script = script[:left] + new + script[right:]

    replace("    REDEPLOY_BUILD_TIME = 4.2\n",
        "    REDEPLOY_BUILD_TIME = 4.2\n    SENTRY_PICKUP_SECONDS = 2.0\n")
    replace("pickupStarted = -1.0, carryState = null",
        "pickupStarted = -1.0, pickupTarget = null, pickupHandled = false, carryState = [null, null]")
    replace('targetname = "tf2_engineer_sentry_thinker"', 'targetname = "tf2_coop_sentry_limit_v1"')
    replace('targetname = "tf2_eng_sentry"',
        'targetname = makeMini ? "tf2_coop_sentry_mini" : "tf2_coop_sentry_standard"')
    replace("            mini = makeMini,\n", "            mini = makeMini,\n            active = true,\n")
    replace("        if (!b) return\n        if ((\"animDriver\" in b)",
        "        if (!b) return\n        b.active = false\n        if ((\"animDriver\" in b)")
    region("    function FindOwnedSentry(owner)\n", "    // v0.4do:", '''    // One standard and one mini may exist concurrently across all owners.
    function IsActiveSentry(b)
    {
        return b && b.active && b.ent && b.ent.IsValid()
    }

    function FindTeamSentryByType(mini)
    {
        foreach (b in sentries)
            if (IsActiveSentry(b) && b.mini == mini) return b
        return null
    }

    function AimedSentry(player, ownerOnly, built, offsetZ, radius, minDot, forPickup = false)
    {
        local eye = player.EyePosition()
        local angles = player.EyeAngles()
        local yaw = angles.Yaw() * 0.017453292519943295
        local pitch = angles.Pitch() * 0.017453292519943295
        local forward = Vector(cos(pitch)*cos(yaw), cos(pitch)*sin(yaw), -sin(pitch))
        local best = null, bestDot = minDot, bestDist = radius + 1.0
        foreach (b in sentries)
        {
            if (!IsActiveSentry(b) || b.built != built || (ownerOnly && b.owner != player)) continue
            if (forPickup && b.upgrading) continue
            local delta = b.ent.GetOrigin() + Vector(0, 0, offsetZ) - eye
            local dist = delta.Length()
            if (dist < 0.1 || dist > radius) continue
            local dot = forward.Dot(delta * (1.0 / dist))
            if (dot < minDot || dot < bestDot || (dot == bestDot && dist >= bestDist)) continue
            best = b
            bestDot = dot
            bestDist = dist
        }
        return best
    }

    function PickupCandidate(player)
    {
        return AimedSentry(player, true, true, 32.0, 150.0, 0.73, true)
    }

    function PickUpHoldReady(st, candidate, now)
    {
        if (!candidate)
        {
            st.pickupStarted = -1.0
            st.pickupTarget = null
            return false
        }
        if (st.pickupTarget != candidate.ent)
        {
            st.pickupTarget = candidate.ent
            st.pickupStarted = now
            return false
        }
        return now - st.pickupStarted >= SENTRY_PICKUP_SECONDS
    }

    function PackInInventory(player, classname)
    {
        local inv = {}
        GetInvTable(player, inv)
        if (!("slot3" in inv) || !inv.slot3 || !inv.slot3.IsValid()) return false
        return inv.slot3.GetClassname() == classname
    }

    function FinishPickup(player, st, b)
    {
        if (!IsActiveSentry(b) || b.owner != player) return
        local kind = b.mini ? 1 : 0
        if (st.carryState[kind] != null) return
        local classname = b.mini ? "weapon_upgradepack_incendiary" : "weapon_upgradepack_explosive"
        local item = b.mini ? "upgradepack_incendiary" : "upgradepack_explosive"
        // Only remove the physical sentry after confirming that THIS attempt
        // equipped a new matching pack. GiveItem itself has no reliable result.
        try
        {
            if (PackInInventory(player, classname)) return
            player.GiveItem(item)
            if (!PackInInventory(player, classname))
            {
                Log("PICKUP did not acquire a pack; sentry stays deployed")
                return
            }
        }
        catch(err) { Log("PICKUP could not stow pack: " + err); return }
        st.carryState[kind] = { level = b.level, mini = b.mini, hp = b.hp, maxhp = b.maxhp,
            ammo = b.sentryAmmo, ammoMax = b.sentryAmmoMax,
            rockets = b.rocketAmmo, rocketsMax = b.rocketAmmoMax, upgrade = b.upgrade }
        RemoveSentry(b)
        for (local i = sentries.len()-1; i >= 0; i--) if (sentries[i] == b) sentries.remove(i)
        ClientPrint(player, 5, "SENTRY PICKED UP - EQUIP PACK TO REDEPLOY")
        Log("PICKUP saved level=" + st.carryState[kind].level + " ammo=" + st.carryState[kind].ammo)
    }

''')
    region("        local old = FindOwnedSentry(player)\n", "        local place = GetPlacement(player)\n", '''        if (FindTeamSentryByType(makeMini)) return false

''')
    region("    function NearestSentry(player, maxDist)\n", "    function RestoreCarriedStats(b)\n", "")
    region("        local b = FindOwnedSentry(player)\n", "        st.lastBuildHit = now\n", '''        local b = AimedSentry(player, true, false, 25.0, 105.0, 0.84)
        if (!b) return false
''')
    replace("        local b = NearestSentry(player, 110.0)\n        if (!b || !b.built) return false",
        "        local b = AimedSentry(player, false, true, 25.0, 110.0, 0.73)\n        if (!b) return false")
    region("            local heldUse = (buttons & IN_USE) != 0\n", "            s.lastMeleeAttack = attacking\n", '''            local heldUse = (buttons & IN_USE) != 0
            if (!heldUse) s.pickupHandled = false
            if (heldUse && !s.pickupHandled && !IsHoldingSentryPack(p))
            {
                local candidate = PickupCandidate(p)
                local oldTarget = s.pickupTarget
                if (PickUpHoldReady(s, candidate, now))
                {
                    s.pickupHandled = true
                    PickUpHoldReady(s, null, now)
                    FinishPickup(p, s, candidate)
                }
                else if (candidate && candidate.ent != oldTarget)
                {
                    ClientPrint(p, 5, "HOLD E FOR 2 SECONDS TO PICK UP SENTRY")
                    Log("PICKUP HOLD START range/aim valid")
                }
            }
            else PickUpHoldReady(s, null, now)
''')
    replace("            if (!p.IsSurvivor() || !IsAliveEntity(p)) continue\n            local s = GetState(p)\n            local buttons",
        "            if (!p.IsSurvivor() || !IsAliveEntity(p))\n"
        "            {\n"
        "                foreach (st in playerStates)\n"
        "                    if (st.player == p) { PickUpHoldReady(st, null, 0.0); st.pickupHandled = false; }\n"
        "                continue\n"
        "            }\n"
        "            local s = GetState(p)\n"
        "            local buttons")
    region("        pack.Kill()\n        Log((mini ?", "        DestroyPreview(state)\n", '''        // Defensive backstop: only an actual placement failure below may
        // spawn a recoverable held pack. A duplicate never does.
        if (FindTeamSentryByType(mini)) return
        local state = GetState(player)
        local kind = mini ? 1 : 0
        local carried = state.carryState[kind]
        if (CreateSentry(player, mini, carried))
        {
            pack.Kill()
            if (carried != null) state.carryState[kind] = null
        }
        else
        {
            // The paired host guard rejects duplicates before native use.
            // Only a genuine placement failure reaches this fallback.
            local returned = SpawnEntityFromTable(mini ? "weapon_upgradepack_incendiary" : "weapon_upgradepack_explosive",
                { origin = pack.GetOrigin() + Vector(0, 0, 10) })
            if (returned && returned.IsValid()) pack.Kill()
        }
''')
    return script.encode("utf-8")
