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
        // KeyValues interned "map" as "Map" on the actual Windows server.
        // Never depend on that common key surviving serialization verbatim.
        local owner = ("coop_cp_level_v2" in state) ? state.coop_cp_level_v2 :
            ("map" in state ? state.map : ("Map" in state ? state.Map : ""));
        if (owner != map)
            return {coop_cp_level_v2 = map, attempts = 0, opening = [], common = {}, sealed = false, invalid = false};
        // L4D2 RestoreTable consumes its entry, including on lookup-only calls.
        // Re-publish before any caller can return without writing (choose/commit).
        if (!("opening" in state)) state.opening <- [];
        if (typeof state.opening == "table") {
            local rows = [];
            foreach (row in state.opening) if (typeof row == "table" && "uid" in row) rows.append(row);
            state.opening = rows;
        }
        if (!("common" in state)) state.common <- {};
        if (!("sealed" in state)) state.sealed <- 0;
        if (!("invalid" in state)) state.invalid <- 1;
        if (!("attempts" in state)) state.attempts <- 0;
        ::coop_cp_runtime.write(state);
        return state;
    },
    write = function(state) {
        // SaveTable support for bool/empty fields differs across game builds.
        local raw = clone state;
        raw.coop_cp_level_v2 <- Director.GetMapName();
        if ("map" in raw) delete raw.map;
        if ("Map" in raw) delete raw.Map;
        raw.sealed = state.sealed ? 1 : 0;
        raw.invalid = state.invalid ? 1 : 0;
        SaveTable(::coop_cp_runtime.key, raw);
    },
    // Only the real mission_lost -> first spawn handoff advances the round.
    // A chapter can have several checkpoints. The ledger is independent of
    // opening roster readiness, clock, active checkpoint and personal gear.
    spawned = {},
    entryBackup = {},
    // Backup captured before the first action, never sampled at death or at
    // the checkpoint. The transition-confirmed snapshot takes precedence.
    early = function(p, mask = -1) {
        local rt = ::coop_cp_runtime;
        if (rt.handoff || rt.lost || ::rs_cp.leftSafeAreaSeen || !::rs_cp.isInitiate ||
            p == null || !p.IsValid() || !p.IsSurvivor() || p.IsDead() || p.IsDying() ||
            ::rs_cp.isTemporaryL4LSurvivorClient(p)) return;
        local uid = ::rs_cp.EnsureSurvivorUID(p);
        if (uid == null) return;
        if (uid in rt.entryBackup && (mask < 0 || rt.entryBackup[uid].input)) return;
        local row = rt.row(p,uid);
        if (mask >= 0) row.coop_bag = mask;
        rt.entryBackup[uid] <- {row=row,input=mask >= 0};
    },
    // A survivor entity is enumerable even before its own player_spawn.
    // Never consume an inventory row in that window.
    ready = function(p) {
        if (p.IsDead() || p.IsDying()) return false;
        local user = p.GetPlayerUserId();
        if (user <= 0) return false;
        if (user in ::coop_cp_runtime.spawned) return true;
        return !::coop_cp_runtime.handoff;
    },
    settle = function(arg) {
        if (arg.stamp != ::rs_cp.restoreStamp || ::coop_cp_runtime.lost ||
            ::rs_cp.restoreUntilTime <= Time()) return;
        for(local p; p = Entities.FindByClassname(p, "player"); ) {
            if (!p.IsValid() || !p.IsSurvivor() || p.IsDead() || p.IsDying() ||
                ::rs_cp.isTemporaryL4LSurvivorClient(p)) continue;
            // Handles actors already alive when callbacks were registered.
            ::coop_cp_runtime.spawned[p.GetPlayerUserId()] <- true;
            ::rs_cp.restoreSingleSurvivor(p);
        }
    },
    retries = 0,
    handoff = false,
    lost = false,
    session = false,
    begin = function() {
        local rt = ::coop_cp_runtime;
        local gt = {};
        RestoreTable("rs_table", gt);
        local same = ("coop_pending_map" in gt && gt.coop_pending_map == Director.GetMapName());
        SaveTable("rs_table",gt);
        rt.session = true;
        rt.lost = false;
        rt.handoff = same;
        rt.retries = 0;
        rt.restoreKind = null;
        rt.committed = false;
        rt.safeMode = false;
        if (!same) {
            SaveTable(rt.key, {});
            return false;
        }
        local saved = rt.chapter();
        local n = ("coop_retries" in gt) ? gt.coop_retries.tointeger() : saved.attempts;
        if (n >= 0 && n <= ::coop_cp_policy.limit) rt.retries = n;
        saved.attempts = rt.retries;
        rt.write(saved);
        return true;
    },
    storeLoss = function(gt) {
        local rt = ::coop_cp_runtime;
        rt.lost = true;
        gt.coop_pending_map <- Director.GetMapName();
        gt.coop_retries <- rt.session ? rt.retries : rt.chapter().attempts;
        printl(format("[CoopCP] wipe: attempts=%d", gt.coop_retries));
    },
    applyVitals = function(player,row) {
        local scope = player.GetScriptScope();
        if (scope != null && "coop_cp_changed" in scope && scope.coop_cp_changed == ::rs_cp.restoreStamp) return;
        if (row.coop_dead) {
            local hp = Convars.GetFloat("z_survivor_respawn_health");
            player.SetHealth(hp != null && hp > 0 ? hp.tointeger() : 50);
            player.SetHealthBuffer(0.0);
        } else {
            player.SetHealth(row.HP.tointeger());
            player.SetHealthBuffer(row.HP_buff.tofloat());
            if (row.coop_incap) NetProps.SetPropInt(player,"m_isIncapacitated",1);
        }
    },
    checkVitals = function(job) {
        local rt = ::coop_cp_runtime;
        if (rt.lost || job.stamp != ::rs_cp.restoreStamp) return;
        local player = job.player;
        if (player == null || !player.IsValid() || !player.IsSurvivor() ||
            player.IsDead() || player.IsDying() || player.GetPlayerUserId() != job.userid) return;
        local scope = player.GetScriptScope();
        if (scope == null || !("rs_cp_restoreStamp" in scope) || scope.rs_cp_restoreStamp != job.stamp ||
            ("coop_cp_changed" in scope && scope.coop_cp_changed == job.stamp)) return;
        local row = job.coopRow;
        local hp = player.GetHealth();
        // Only undo the full-health spawn reset. Never rewrite ordinary damage,
        // healing, pill use or an incapacitation that happened after spawning.
        if (hp == player.GetMaxHealth() && !player.IsIncapacitated() &&
            (row.coop_dead || row.coop_incap || hp != row.HP ||
              (row.HP_buff > 0 && player.GetHealthBuffer() <= 0))) {
            rt.applyVitals(player,row);
            printl("[CoopCP] Full spawn health reset corrected.");
        }
    },
    changed = function(uid) {
        local player = GetPlayerFromUserID(uid);
        if (player == null || !player.IsValid()) return;
        local scope = player.GetScriptScope();
        if (scope != null && ("rs_cp_restoreStamp" in scope || ::rs_cp.restoreUntilTime > Time()))
            scope.coop_cp_changed <- ::rs_cp.restoreStamp;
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
    // Rescue is fresh gear, never an inventory snapshot or an old ammo count.
    // Store a starter class only. Unrecognised items cannot issue an item.
    starterClass = function(name) {
        switch (name) {
            case "weapon_smg": case "weapon_smg_silenced": case "weapon_smg_mp5":
            case "weapon_pumpshotgun": case "weapon_shotgun_chrome": return name;
            case "weapon_rifle": case "weapon_rifle_ak47": case "weapon_rifle_desert":
            case "weapon_rifle_sg552": case "weapon_hunting_rifle": case "weapon_sniper_awp":
            case "weapon_sniper_military": case "weapon_sniper_scout": return "weapon_smg";
            case "weapon_grenade_launcher": case "weapon_autoshotgun":
            case "weapon_shotgun_spas": return "weapon_pumpshotgun";
        }
        return "";
    },
    remember = function(p) {
        if (p == null || !p.IsValid() || !p.IsSurvivor() || p.IsDead() || p.IsDying()) return;
        p.ValidateScriptScope();
        local s = p.GetScriptScope(), inv = {};
        if (s == null) return;
        GetInvTable(p,inv);
        s.coop_cp_starter <- ("slot0" in inv && inv.slot0 != null) ?
            ::coop_cp_runtime.starterClass(inv.slot0.GetClassname()) : "";
    },
    afterEquip = function(event) {
        if (!("userid" in event)) return;
        local p = GetPlayerFromUserID(event.userid);
        if (p == null || !p.IsValid() || !p.IsSurvivor()) return;
        ::coop_cp_runtime.remember(p);
        if ("item" in event && typeof event.item == "string" && p.GetScriptScope() != null && !p.IsDead() && !p.IsDying()) {
            local name = event.item.find("weapon_") == 0 ? event.item : "weapon_" + event.item;
            local group = ::coop_cp_runtime.starterClass(name);
            if (group != "") p.GetScriptScope().coop_cp_starter <- group;
        }
        ::raya_timer.AddTimer(0.05,false,::coop_cp_runtime.captureLate,{user=event.userid});
    },
    captureLate = function(arg) {
        ::coop_cp_runtime.remember(GetPlayerFromUserID(arg.user));
    },
    starter = function(row) {
        local data = {slot1 = {classname="weapon_pistol",clip=15,is_dual=0}};
        if (!("coop_starter" in row) || typeof row.coop_starter != "string" ||
            Convars.GetFloat("survivor_respawn_with_guns") == 0) return data;
        local name = ::coop_cp_runtime.starterClass(row.coop_starter);
        if (name != "") data.slot0 <- {classname=name};
        return data;
    },
    row = function(surv, uid) {
        local dead = surv.IsDead() || surv.IsDying();
        local incap = surv.IsIncapacitated() || surv.IsHangingFromLedge();
        local user = surv.GetPlayerUserId();
        // Null is not a serializable SaveTable value. Bots have no bag mirror.
        local mask = dead ? 0 : ::coop_cp_runtime.bag(user);
        local scope = surv.GetScriptScope();
        if (!dead && scope != null) ::coop_cp_runtime.remember(surv);
        local starter = (dead && scope != null && "coop_cp_starter" in scope) ? scope.coop_cp_starter : "";
        return {
            uid = uid,
            coop_user = user,
            coop_bot = IsPlayerABot(surv) ? 1 : 0,
            character = ::rs_cp.getSurvivorCharacter(surv),
            networkid = ::rs_cp.getSurvivorNetworkID(surv),
            HP = surv.GetHealth(),
            HP_buff = surv.GetHealthBuffer(),
            is_active = (!dead && !incap) ? 1 : 0,
            coop_dead = dead ? 1 : 0,
            coop_starter = starter,
            coop_incap = incap ? 1 : 0,
            coop_bag = mask == null ? 0 : mask,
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
        if (account == "" && IsPlayerABot(surv)) {
            local user = surv.GetPlayerUserId();
            foreach (i, row in list) {
                if (!("coop_user" in row) || !("coop_bot" in row) || !row.coop_bot ||
                    row.coop_user != user || ::rs_cp.isRestoreRowUsed(i)) continue;
                ::rs_cp.markRestoreRowUsed(i);
                return row;
            }
        }
        foreach (i, row in list) {
            if (::rs_cp.isRestoreRowUsed(i) || !("uid" in row) || row.uid != scopeUID) continue;
            if ("coop_dead" in row && "networkid" in row && row.networkid != "" && account != "" && row.networkid != account)
                continue;
            ::rs_cp.markRestoreRowUsed(i);
            return row;
        }
        // Entity script scopes can be fresh on a wipe. Match bots only to
        // a unique saved bot of that actor; never guess among duplicates.
        if (account == "" && IsPlayerABot(surv)) {
            local actor = ::rs_cp.getSurvivorCharacter(surv);
            local match = -1;
            foreach (i, row in list) {
                if (actor < 0 || !("character" in row) || row.character != actor ||
                    (("coop_bot" in row) ? !row.coop_bot : (!("networkid" in row) || row.networkid != ""))) continue;
                if (match != -1) return null;
                match = i;
            }
            if (match != -1 && !::rs_cp.isRestoreRowUsed(match)) {
                ::rs_cp.markRestoreRowUsed(match);
                return list[match];
            }
        }
        // Do not give an ordinary client another account's saved goods, even on fallback.
        return null;
    },
    // Called synchronously by SourceMod before the first automatic/player command
    // that could mutate equipment, only after spawn/transition + roster/HP readiness.
    openingInput = function(userid, ready, stockAcknowledged, mask, previouslyMutated) {
        if (::coop_cp_runtime.handoff || ::rs_cp.leftSafeAreaSeen) return 1;
        if (!::rs_cp.isInitiate) return 0;
        local p = GetPlayerFromUserID(userid);
        if (p == null || !p.IsValid() || !p.IsSurvivor() || p.IsDead() || p.IsDying() || ::rs_cp.isTemporaryL4LSurvivorClient(p)) return 0;
        local state = ::coop_cp_runtime.chapter();
        if (state.sealed) return 1;
        if (!previouslyMutated) ::coop_cp_runtime.early(p,mask);
        if (previouslyMutated) {
            // Do not poison the rest of the roster or sample post-pickup items.
            if (!(::rs_cp.EnsureSurvivorUID(p) in ::coop_cp_runtime.entryBackup)) state.invalid = true;
            ::coop_cp_runtime.write(state);
            return 1;
        }
        if (!ready || (!Director.IsSessionStartMap() && !stockAcknowledged && ready != 2)) return 0;
        local uid = ::rs_cp.EnsureSurvivorUID(p);
        if (uid == null) return 0;
        foreach (row in state.opening) if (row.uid == uid) return 1;
        local row = ::coop_cp_runtime.row(p, uid);
        row.coop_bag = mask;
        state.opening.append(row);
        local pos = ::rs_cp.initialPos;
        state.common = {origin_x = pos.x, origin_y = pos.y, origin_z = pos.z, flow = 0, distance = 0.0};
        ::coop_cp_runtime.write(state);
        return 1;
    },
    seal = function() {
        if (::coop_cp_runtime.handoff) return;
        local state = ::coop_cp_runtime.chapter();
        if (state.sealed) return;
        local pos = ::rs_cp.initialPos;
        state.common = {origin_x=pos.x, origin_y=pos.y, origin_z=pos.z, flow=0, distance=0.0};
        local missed = 0;
        for (local p; p = Entities.FindByClassname(p, "player"); ) {
            if (!p.IsValid() || !p.IsSurvivor() || ::rs_cp.isTemporaryL4LSurvivorClient(p)) continue;
            local uid = ::rs_cp.EnsureSurvivorUID(p);
            local found = false;
            foreach (row in state.opening) if (row.uid == uid) { found = true; break; }
            if (!found && uid in ::coop_cp_runtime.entryBackup) {
                local row = ::coop_cp_runtime.entryBackup[uid].row;
                if (row.coop_user == p.GetPlayerUserId() || row.coop_bot) {
                    state.opening.append(row);
                    found = true;
                }
            }
            if (!found) missed++;
        }
        state.invalid = state.opening.len() == 0;
        printl(format("[CoopCP] opening rows=%d unmatched=%d",state.opening.len(),missed));
        state.sealed = true;
        ::coop_cp_runtime.write(state);
    },
    choose = function(common, survivors) {
        local state = ::coop_cp_runtime.chapter();
        if (::coop_cp_runtime.session) state.attempts = ::coop_cp_runtime.retries;
        local available = common.len() > 0 && "list" in survivors && survivors.list.len() > 0;
        local complete = state.sealed && !state.invalid && state.opening.len() > 0 && state.common.len() > 0;
        local kind = ::coop_cp_policy.target(state.attempts, available, complete);
        if (kind == "native" && !available && complete && ::coop_cp_runtime.handoff)
            kind = "entry";
        // The fourth wipe already spawned in the native safe room. If initial
        // capture was incomplete, never apply a partial or later inventory.
        if (kind == "native" && state.attempts >= ::coop_cp_policy.limit) {
            ::coop_cp_runtime.restoreKind = "opening";
            ::coop_cp_runtime.safeMode = true;
            ::coop_cp_runtime.committed = false;
            ::coop_cp_runtime.commit(::rs_cp.restoreStamp);
            printl("[CoopCP] Native opening: incomplete initial capture; checkpoint cycle reset.");
            return [{}, {}];
        }
        ::coop_cp_runtime.restoreKind = kind;
        ::coop_cp_runtime.safeMode = (kind == "opening" || kind == "entry");
        ::coop_cp_runtime.committed = false;
        if (kind == "opening" || kind == "entry") return [state.common, {list = state.opening}];
        if (kind == "native") return [{}, {}];
        return [common, survivors];
    },
    commit = function(stamp) {
        if (::coop_cp_runtime.lost || ::coop_cp_runtime.committed || stamp != ::rs_cp.restoreStamp) return;
        local kind = ::coop_cp_runtime.restoreKind;
        if (kind != "checkpoint" && kind != "opening" && kind != "entry") return;
        if (kind == "opening" || kind == "entry") {
            ::rs_cp.commonList = [];
            ::rs_cp.survivorsList = [];
            ::rs_cp.trulySaveFlow = 0;
            ::rs_cp.lastFlow = 0;
            ::rs_cp.trulySaveDistance = 0.0;
            ::rs_cp.lastRestoreLibraryBucket = -1;
            SaveTable("rs_history", {});
        }
        if (kind == "opening") {
            SaveTable("rs_common", {});
            SaveTable("rs_survivors", {});
            SaveTable("rs_history", {});
            if (::rs_cp.exportLocalFile) ::rs_cp.clearLocalMapData();
        }
        local state = ::coop_cp_runtime.chapter();
        local rt = ::coop_cp_runtime;
        state.attempts = ::coop_cp_policy.commit(rt.session ? rt.retries : state.attempts, kind, true);
        rt.retries = state.attempts;
        printl(format("[CoopCP] applied=%s attempts=%d", kind, rt.retries));
        ::coop_cp_runtime.write(state);
        ::coop_cp_runtime.committed = true;
        if (kind != "entry") ClientPrint(null, 3, "\x01" + ::coop_cp_policy.notice(kind, state.attempts));
    }
};
