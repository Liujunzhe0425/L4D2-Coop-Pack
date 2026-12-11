IncludeScript("restore_checkpoint/coop_checkpoint_policy");

::coop_cp_runtime <- {
    restoreKind = null,
    committed = false,
    safeMode = false,
    key = "coop_cp_chapter_v1",
    chapter = function() {
        local state = {};
        RestoreTable(::coop_cp_runtime.key, state);
        local map = Director.GetMapName();
        if (!("map" in state) || state.map != map)
            return {map = map, attempts = 0, opening = [], common = {}, sealed = false};
        return state;
    },
    write = function(state) { SaveTable(::coop_cp_runtime.key, state); },
    begin = function() {
        if (Director.GetMissionWipes() == 0) {
            SaveTable(::coop_cp_runtime.key, {});
        }
    },
    clear = function() { SaveTable(::coop_cp_runtime.key, {}); },
    bag = function(uid) {
        local prefix = format("coop_cp_bag_%d_", uid);
        local mirror = Entities.FindByName(null, prefix + "*");
        if (mirror == null) return null;
        local name = mirror.GetName();
        if (name.len() != prefix.len() + 3) return null;
        return name.slice(prefix.len()).tointeger();
    },
    row = function(surv, uid) {
        local dead = surv.IsDead() || surv.IsDying();
        local incap = surv.IsIncapacitated() || surv.IsHangingFromLedge();
        local user = surv.GetPlayerUserId();
        return {
            uid = uid,
            character = ::rs_cp.getSurvivorCharacter(surv),
            networkid = ::rs_cp.getSurvivorNetworkID(surv),
            HP = surv.GetHealth(),
            HP_buff = surv.GetHealthBuffer(),
            is_active = !dead && !incap,
            coop_dead = dead,
            coop_incap = incap,
            coop_bag = dead ? 0 : ::coop_cp_runtime.bag(user),
            invdata = dead ? {} : ::rs_cp.GetPlayerAllInventory(surv)
        };
    },
    lookup = function(surv, scopeUID) {
        local list = ::rs_cp.restoreDataSurv.list;
        local account = ::rs_cp.getSurvivorNetworkID(surv);
        if (account != "") {
            foreach (i, row in list) {
                if (!::rs_cp.isRestoreRowUsed(i) && ("networkid" in row) && row.networkid == account) {
                    ::rs_cp.markRestoreRowUsed(i);
                    return row;
                }
            }
        }
        foreach (i, row in list) {
            if (::rs_cp.isRestoreRowUsed(i) || !("uid" in row) || row.uid != scopeUID) continue;
            if ("coop_dead" in row && "networkid" in row && row.networkid != "" && account != "" && row.networkid != account)
                continue;
            ::rs_cp.markRestoreRowUsed(i);
            return row;
        }
        // Do not give an ordinary client another account's saved goods, even on fallback.
        return null;
    },
    capture = function(data) {
        if (Director.GetMissionWipes() != 0 || ::rs_cp.leftSafeAreaSeen) return;
        local p = GetPlayerFromUserID(data.userid);
        if (p == null || !p.IsValid() || !p.IsSurvivor() || p.IsDead() || p.IsDying() || ::rs_cp.isTemporaryL4LSurvivorClient(p)) return;
        local state = ::coop_cp_runtime.chapter();
        if (state.sealed) return;
        local uid = ::rs_cp.EnsureSurvivorUID(p);
        if (uid == null) return;
        foreach (row in state.opening) {
            if (row.uid == uid) {
                if (IsPlayerABot(p) || (row.networkid != null && row.networkid != "" && row.networkid != "BOT")) return;
                row.networkid = ::rs_cp.getSurvivorNetworkID(p);
                ::coop_cp_runtime.write(state);
                return;
            }
        }
        state.opening.append(::coop_cp_runtime.row(p, uid));
        local pos = ::rs_cp.initialPos;
        state.common = {origin_x = pos.x, origin_y = pos.y, origin_z = pos.z, flow = 0, distance = 0.0};
        ::coop_cp_runtime.write(state);
    },
    seal = function() {
        if (Director.GetMissionWipes() != 0) return;
        local state = ::coop_cp_runtime.chapter();
        if (state.sealed) return;
        for (local p; p = Entities.FindByClassname(p, "player"); )
            if (p.IsValid() && p.IsSurvivor()) ::coop_cp_runtime.capture({userid = p.GetPlayerUserId()});
        state = ::coop_cp_runtime.chapter();
        state.sealed = true;
        ::coop_cp_runtime.write(state);
    },
    choose = function(common, survivors) {
        local state = ::coop_cp_runtime.chapter();
        local available = common.len() > 0 && "list" in survivors && survivors.list.len() > 0;
        local kind = ::coop_cp_policy.target(state.attempts, available, state.opening.len() > 0);
        ::coop_cp_runtime.restoreKind = kind;
        ::coop_cp_runtime.safeMode = (kind == "opening");
        ::coop_cp_runtime.committed = false;
        if (kind == "opening") return [state.common, {list = state.opening}];
        if (kind == "native") return [{}, {}];
        return [common, survivors];
    },
    commit = function(stamp) {
        if (::coop_cp_runtime.committed || stamp != ::rs_cp.restoreStamp) return;
        local kind = ::coop_cp_runtime.restoreKind;
        if (kind != "checkpoint" && kind != "opening") return;
        if (kind == "opening") {
            SaveTable("rs_common", {});
            SaveTable("rs_survivors", {});
            SaveTable("rs_history", {});
            if (::rs_cp.exportLocalFile) ::rs_cp.clearLocalMapData();
        }
        local state = ::coop_cp_runtime.chapter();
        state.attempts = ::coop_cp_policy.commit(state.attempts, kind, true);
        ::coop_cp_runtime.write(state);
        ::coop_cp_runtime.committed = true;
        ClientPrint(null, 3, "\x01" + ::coop_cp_policy.notice(kind, state.attempts));
    }
};
