"""Pinned 3712601191: retain grounded mantle scans; add guarded air candidate and camera lifecycle."""
from __future__ import annotations

SOURCE = "scripts/vscripts/climb_walls_lol.nut"
MARK = "// COOP_MANTLE_INPUT_V1"

STATE_AND_SCAN = r'''
    function Grounded(ply)
    {
        return NetProps.GetPropInt(ply, "m_hGroundEntity") != -1;
    },

    function Eligible(ply)
    {
        if (!ply || !ply.IsValid() || !ply.IsSurvivor() || ply.IsDead() ||
            ply.IsDying() || ply.IsIncapacitated() || ply.IsHangingFromLedge() ||
            ply.IsDominatedBySpecialInfected() || IsPlayerABot(ply)) return false;
        if (NetProps.HasProp(ply, "m_MoveType") && NetProps.GetPropInt(ply, "m_MoveType") != 2) return false;
        if (NetProps.HasProp(ply, "m_nWaterLevel") && NetProps.GetPropInt(ply, "m_nWaterLevel") >= 2) return false;
        return true;
    },

    function CanStart(ply, air)
    {
        if (!this.Eligible(ply)) return false;
        local idx = ply.GetEntityIndex();
        if (idx in this.PlayerMantleState) return false;
        if (air && (this.Grounded(ply) || (idx in this.AirUsed && this.AirUsed[idx] == ply.GetPlayerUserId()))) return false;
        if (this.ENABLE_HP_RESTRICTION && this.HP_MODE == 1)
        {
            local maxHP = ply.GetMaxHealth();
            local hp = 100.0 * (ply.GetHealth() + ply.GetHealthBuffer()) / (maxHP > 0 ? maxHP : 100);
            if (hp < this.HP_THRESHOLD_MIN || hp > this.HP_THRESHOLD_MAX) return false;
        }
        return true;
    },

    function FindLedge(ply, air)
    {
        if (!this.CanStart(ply, air)) return null;
        local origin = ply.GetOrigin(), eye = ply.EyePosition();
        local facing = air ? ply.EyeAngles().Forward() : ply.GetForwardVector();
        local fwd = Vector(facing.x, facing.y, 0); fwd.Norm();
        local offset = fwd * 25.0;
        local chest = Vector(origin.x, origin.y, origin.z + 59.0) + offset;
        local wall = {start=chest, end=chest+fwd*this.MANTLE_DIST, mask=TRACE_MASK_PLAYER_SOLID, ignore=ply};
        if (!TraceLine(wall) || !wall.hit) return null;
        local above = Vector(eye.x, eye.y, eye.z + 50.0) + offset;
        local head = {start=above, end=above+fwd*this.MANTLE_DIST, mask=TRACE_MASK_PLAYER_SOLID, ignore=ply};
        if (TraceLine(head) && head.hit) return null;
        local sample = Vector(wall.pos.x + fwd.x*15.0, wall.pos.y + fwd.y*15.0, eye.z + 70.0);
        local top = {start=sample, end=Vector(sample.x,sample.y,origin.z), mask=TRACE_MASK_PLAYER_SOLID, ignore=ply};
        if (!TraceLine(top) || !top.hit) return null;
        local height = top.pos.z - origin.z;
        if (air && (this.AirLift(height)<0.0 || top.pos.z > eye.z + 50.0 ||
            ("startsolid" in wall && wall.startsolid) || ("startsolid" in top && top.startsolid))) return null;
        return {dir=fwd, height=height, landing=Vector(wall.pos.x+fwd.x*24.0,wall.pos.y+fwd.y*24.0,top.pos.z+2.0)};
    },

    function AirLift(height)
    {
        if (height < 59.0 || height > 90.0) return -1.0;
        local gravity=Convars.GetFloat("sv_gravity");
        if (gravity<=0.0) return -1.0;
        // Climbing must actually raise the feet past the accepted lip.
        // Leave 12 units for crossing before descent; keep a bounded impulse.
        local force=sqrt(2.0*gravity*0.7*(height+12.0));
        return force<=350.0?force:-1.0;
    },

    function AirCandidate(uid)
    {
        local p = GetPlayerFromUserID(uid), t = this.FindLedge(p,true);
        if (t == null) return "";
        return t.dir.x+" "+t.dir.y+" "+t.height+" "+t.landing.x+" "+t.landing.y+" "+t.landing.z;
    },

    function CommitAir(uid, x, y, height)
    {
        return this.BeginMantle(GetPlayerFromUserID(uid),Vector(x,y,0),height,true);
    },

    function ExecuteMantle(ply)
    {
        local t = this.FindLedge(ply,false);
        if (t != null) this.BeginMantle(ply,t.dir,t.height,false);
    },

    function Camera(uid, active)
    {
        if (uid > 0) SendToServerConsole("coop_climb_evt "+uid+" "+(active?1:0));
    },

    function BeginMantle(ply, fwd, height, air)
    {
        if (!this.CanStart(ply,air)) return false;
        local ratio = height / 100.0;
        local fuerzaZ = 490.0 * (ratio * ratio);
        if (this.ENABLE_HP_RESTRICTION && this.HP_MODE == 2)
        {
            local maxHP = ply.GetMaxHealth();
            local factor = (ply.GetHealth() + ply.GetHealthBuffer()) * 1.0 / (maxHP > 0 ? maxHP : 100);
            if (factor < 0.3) factor = 0.3;
            fuerzaZ *= factor;
        }
        if (fuerzaZ > 290.0) fuerzaZ = 290.0;
        if (fuerzaZ < 115.0) fuerzaZ = 115.0;
        if (this.ENABLE_ADRENALINE_BUFF && ply.IsAdrenalineActive())
        {
            fuerzaZ *= this.ADRENALINE_MULTIPLIER;
            if (fuerzaZ > 350.0) fuerzaZ = 350.0;
        }
        if (air)
        {
            local lift=this.AirLift(height);
            if (lift<0.0) return false;
            if (fuerzaZ<lift) fuerzaZ=lift;
        }
        local idx = ply.GetEntityIndex(), uid = ply.GetPlayerUserId();
        local st = {player=ply, user=uid, fuerza=fuerzaZ, dir=fwd, pulses=2,
                    until=Time()+1.6, gravity=NetProps.GetPropFloat(ply,"m_flGravity"), gravityOwned=false,
                    seq=-1, started=Time(), rate=NetProps.GetPropFloat(ply,"m_flPlaybackRate")};
        this.PlayerMantleState[idx] <- st;
        this.AirUsed[idx] <- uid;
        this.ApplyMantlePhysics(ply,st);
        this.Camera(uid,true);
        return true;
    },

    function EndMantle(idx, boost)
    {
        if (!(idx in this.PlayerMantleState)) return;
        local st=this.PlayerMantleState[idx], p=st.player;
        delete this.PlayerMantleState[idx];
        this.Camera(st.user,false);
        if (!p || !p.IsValid() || p.GetPlayerUserId()!=st.user) return;
        local currentGravity=NetProps.GetPropFloat(p,"m_flGravity");
        if (st.gravityOwned && currentGravity>0.699 && currentGravity<0.701)
            NetProps.SetPropFloat(p,"m_flGravity",st.gravity);
        if (st.seq>=0 && NetProps.GetPropIntArray(p,"m_NetGestureSequence",5)==st.seq)
        {
            local started=NetProps.GetPropFloatArray(p,"m_NetGestureStartTime",5);
            if (started>st.started-0.001 && started<st.started+0.001)
            {
                NetProps.SetPropIntArray(p,"m_NetGestureSequence",-1,5);
                NetProps.SetPropIntArray(p,"m_NetGestureActivity",-1,5);
                NetProps.SetPropFloatArray(p,"m_NetGestureStartTime",0.0,5);
                if (NetProps.GetPropFloat(p,"m_flPlaybackRate")==1.5)
                    NetProps.SetPropFloat(p,"m_flPlaybackRate",st.rate);
            }
        }
        if (boost && this.Eligible(p) && !this.Grounded(p))
        {
            local f=p.GetForwardVector(), d=Vector(f.x,f.y,0); d.Norm();
            local v=p.GetVelocity();
            p.SetVelocity(Vector(d.x*this.MANTLE_FWD*0.6+v.x*0.3,d.y*this.MANTLE_FWD*0.6+v.y*0.3,15.0));
        }
    },

    function UpdateMantlePhysics()
    {
        local ended=[];
        foreach (idx, st in this.PlayerMantleState)
        {
            local p=st.player;
            if (!this.Eligible(p) || p.GetPlayerUserId()!=st.user || Time()>=st.until)
            {
                ended.append([idx,false]);
                continue;
            }
            if (st.pulses>0)
            {
                NetProps.SetPropFloat(p,"m_flGravity",0.7);
                st.gravityOwned=true;
                NetProps.SetPropInt(p,"m_hGroundEntity",-1);
                local v=p.GetVelocity();
                p.SetVelocity(Vector(st.dir.x*this.MANTLE_FWD*0.4+v.x*0.4,st.dir.y*this.MANTLE_FWD*0.4+v.y*0.4,st.fuerza));
                st.pulses--;
            }
            else if (this.Grounded(p)) ended.append([idx,false]);
            else if (p.GetVelocity().z<=0.0) ended.append([idx,true]);
        }
        foreach (e in ended) this.EndMantle(e[0],e[1]);

        local landed=[];
        foreach (idx, uid in this.AirUsed)
        {
            local p=GetPlayerFromUserID(uid);
            // Do not grant another airborne mantle by momentarily entering a
            // ladder, water or a pinned state; only landing/new life clears it.
            if (!p || !p.IsValid() || p.IsDead() || p.IsDying() || p.GetEntityIndex()!=idx ||
                (!(idx in this.PlayerMantleState) && this.Grounded(p))) landed.append(idx);
        }
        foreach (idx in landed) delete this.AirUsed[idx];
    },
'''

EVENTS = r'''
    function OnGameEvent_player_jump_apex(params)
    {
        local p=GetPlayerFromUserID(params.userid);
        if (!this.Eligible(p)) return;
        local idx=p.GetEntityIndex();
        if (!(idx in this.PlayerMantleState)) return;
        local st=this.PlayerMantleState[idx];
        // Ignore the older ordinary jump's apex if the new mantle is still rising.
        if (st.user==params.userid && st.pulses==0 && p.GetVelocity().z<=0.0) this.EndMantle(idx,true);
    },

    function OnGameEvent_player_death(params)
    {
        foreach (idx, st in this.PlayerMantleState)
            if (st.user==params.userid) { this.EndMantle(idx,false); break; }
    },

    function ResetMantles()
    {
        local ids=[];
        foreach (idx, st in this.PlayerMantleState) ids.append(idx);
        foreach (idx in ids) this.EndMantle(idx,false);
        this.AirUsed={};
    },

    function OnGameEvent_round_end(params)
    {
        this.ResetMantles();
    },
'''

def mantle_script(data: bytes) -> bytes:
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    text = data.decode("utf8").replace("\r\n", "\n")
    if MARK in text:
        return data
    def once(old, new):
        nonlocal text
        if text.count(old) != 1:
            raise ValueError(f"unexpected 3712601191 transform site: {old[:80]!r}")
        text=text.replace(old,new)
    def replace_region(start,end,body):
        nonlocal text
        i=text.index(start); j=text.index(end,i+len(start))
        text=text[:i]+body.lstrip("\n")+text[j:]
    once("MANTLE_SYSTEM <-",MARK+"\nMANTLE_SYSTEM <-")
    once("    PlayerMantleState = {},","    PlayerMantleState = {},\n    AirUsed = {},")
    replace_region("    function ExecuteMantle(ply)","    function ApplyMantlePhysics(",STATE_AND_SCAN)
    once("    function ApplyMantlePhysics(ply, fwd, zForce)","    function ApplyMantlePhysics(ply, st)")
    once("            local slot = 5; ","            local slot = 5;\n            st.seq = seqId;")
    once('NetProps.SetPropFloatArray(ply, "m_NetGestureStartTime", Time(), slot);','NetProps.SetPropFloatArray(ply, "m_NetGestureStartTime", st.started, slot);')
    replace_region("    function ClearAnimState(ply)","    function OnGameEvent_player_jump(params)",EVENTS)
    once("        this.PlayerMantleState = {};","        this.ResetMantles();")
    return text.encode("utf8").replace(b"\n",nl)