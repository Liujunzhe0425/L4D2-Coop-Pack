#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <sdkhooks>
#include <left4dhooks>

public Plugin myinfo = {
    name="Co-operative weapon frenzy", author="Local",
    description="Independent survivor and weapon-entity skill for a listen host", version="1.8"
};

#define SKILL_BUTTON (1 << 24)
#define ACTIVE_TIME 8.0
#define COOLDOWN 30.0
#define FIRE_SPEED 1.35
#define MELEE_KIND 18

enum struct Record {
    int user;
    int ref;
    int initialClip;
    float end;
    float ready;
    bool notified;
    int kind;
}

ArrayList records;
bool enabled;
int scarBurstOffset=-1;
bool pressed[MAXPLAYERS+1];
int pendingRef[MAXPLAYERS+1];
int pendingClip[MAXPLAYERS+1];
int pendingTick[MAXPLAYERS+1];
float firedTime[MAXPLAYERS+1];
bool pendingLoan[MAXPLAYERS+1];
int equippedRef[MAXPLAYERS+1];
int equippedRecord[MAXPLAYERS+1];
int countdownRef[MAXPLAYERS+1];
int countdownSeconds[MAXPLAYERS+1];
float countdownClock[MAXPLAYERS+1];
int reloadRefs[2049];
int triggerRef[MAXPLAYERS+1];
bool triggerPumpGuest[MAXPLAYERS+1];
int triggerBegin[MAXPLAYERS+1];
bool triggerDown[MAXPLAYERS+1], triggerShot[MAXPLAYERS+1], triggerFreshWeapon[MAXPLAYERS+1];
bool triggerRepeat[MAXPLAYERS+1], triggerRapid[MAXPLAYERS+1];

// A light click stays native. Do not re-arm a semi-auto until an actual shot
// has occurred and the same physical press has lasted at least 160 ms.
#define TRIGGER_HOLD 0.160
int meleeAnimationRef[MAXPLAYERS+1];
float meleeBaseRate[MAXPLAYERS+1];
float meleeBoostedRate[MAXPLAYERS+1];
float meleeAnimationEnd[MAXPLAYERS+1];
int meleeAnimator[2049];
float priorMeleeRecovery[MAXPLAYERS+1];
int meleeSwingTimer;
int meleeViewRef[MAXPLAYERS+1];
int meleeLayerSequence[MAXPLAYERS+1];
float meleeLayerStart[MAXPLAYERS+1];
static const char classes[][] = {
    "weapon_smg","weapon_smg_silenced","weapon_smg_mp5",
    "weapon_pumpshotgun","weapon_shotgun_chrome","weapon_autoshotgun","weapon_shotgun_spas",
    "weapon_rifle","weapon_rifle_ak47","weapon_rifle_desert","weapon_rifle_sg552",
    "weapon_hunting_rifle","weapon_sniper_military","weapon_sniper_scout","weapon_sniper_awp",
    "weapon_rifle_m60","weapon_pistol","weapon_pistol_magnum"
};


void ClearClient(int c) {
    HideCountdown(c);
    countdownClock[c]=0.0;
    EndMeleeAnimation(c);
    pressed[c]=false;
    pendingRef[c]=INVALID_ENT_REFERENCE;
    equippedRef[c]=INVALID_ENT_REFERENCE;
    equippedRecord[c]=-1;
    triggerRef[c]=INVALID_ENT_REFERENCE;
    triggerDown[c]=false;
    triggerShot[c]=false;
    triggerFreshWeapon[c]=false;
    triggerRepeat[c]=false;
    triggerPumpGuest[c]=false;
    triggerRapid[c]=false;
}

void NewRound() {
    records.Clear();
    enabled=FileExists("scripts/vscripts/coop_unified_frenzy.nut",true,"GAME");
    for(int c=1;c<=MaxClients;c++) ClearClient(c);
}

public APLRes AskPluginLoad2(Handle me,bool late,char[] error,int maxlength) {
    CreateNative("CoopFrenzy_IsActive", Native_IsActive);
    RegPluginLibrary("coop_frenzy");
    return APLRes_Success;
}
public any Native_IsActive(Handle plugin,int params) {
    int c=GetNativeCell(1);
    return enabled && c>=1 && c<=MaxClients && LiveSurvivor(c) && Running(c,GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon"));
}

public void OnPluginStart() {
    records=new ArrayList(sizeof(Record));
    meleeSwingTimer=FindSendPropInfo("CTerrorMeleeWeapon","m_meleeSwingTimer");
    GameData data=new GameData("coop_frenzy");
    if(data!=null) {scarBurstOffset=data.GetOffset("CRifle_Desert::BurstTimes_StartOffset");delete data;}
    HookEvent("round_start",RoundStart);
    HookEvent("weapon_fire",Fired,EventHookMode_Pre);
    NewRound();
}
public void OnMapStart() {
    for(int i=0;i<sizeof(reloadRefs);i++) reloadRefs[i]=0;
    NewRound();
}
public void OnPluginEnd() {
    for(int c=1;c<=MaxClients;c++) {
        HideCountdown(c);
        EndMeleeAnimation(c);
    }
}
public void OnEntityDestroyed(int entity) {
    if(entity>MaxClients && entity<sizeof(reloadRefs)) reloadRefs[entity]=0;
    if(entity>MaxClients && entity<sizeof(meleeAnimator)) meleeAnimator[entity]=0;
}
public void RoundStart(Event e,const char[] name,bool quiet) { NewRound(); }
public void OnClientPutInServer(int c) { ClearClient(c); }
public void OnClientDisconnect(int c) {
    countdownSeconds[c]=0;
    int user=GetClientUserId(c);
    Record r;
    if(records!=null) {
        for(int i=0;i<records.Length;i++) {
            records.GetArray(i,r);
            if(r.user==user) {r.ref=INVALID_ENT_REFERENCE;records.SetArray(i,r);}
        }
    }
    ClearClient(c);
}

int GunType(int w) {
    char cls[48];
    if(w<=MaxClients || !IsValidEntity(w) || !GetEntityClassname(w,cls,sizeof(cls))) return -1;
    for(int i=0;i<sizeof(classes);i++) if(StrEqual(cls,classes[i])) return i;
    return -1;
}
bool IsStandardMelee(int w) {
    char classname[32];
    return w>MaxClients && IsValidEntity(w) && GetEntityClassname(w,classname,sizeof(classname))
        && StrEqual(classname,"weapon_melee");
}
bool LiveSurvivor(int c) {
    return c>0 && IsClientInGame(c) && !IsFakeClient(c) && GetClientTeam(c)==2 && IsPlayerAlive(c)
        && !GetEntProp(c,Prop_Send,"m_isIncapacitated");
}
bool Reloading(int w) {
    return GetEntProp(w,Prop_Data,"m_bInReload")!=0
        || (HasEntProp(w,Prop_Send,"m_reloadState") && GetEntProp(w,Prop_Send,"m_reloadState")!=0);
}
bool Owned(int c,int w) {
    return w>MaxClients && IsValidEntity(w) && GetEntPropEnt(w,Prop_Send,"m_hOwnerEntity")==c;
}
int FindRecord(int user,int ref) {
    Record r;
    for(int i=0;i<records.Length;i++) {
        records.GetArray(i,r);
        if(r.user==user && r.ref==ref) return i;
    }
    return -1;
}
int CurrentRecord(int c,int ref) {
    if(equippedRef[c]!=ref) {
        equippedRef[c]=ref;
        equippedRecord[c]=FindRecord(GetClientUserId(c),ref);
    }
    return equippedRecord[c];
}
int Allocate(Record r) {
    Record old;
    for(int i=0;i<records.Length;i++) {
        records.GetArray(i,old);
        if(EntRefToEntIndex(old.ref)!=INVALID_ENT_REFERENCE) continue;
        records.SetArray(i,r);
        return i;
    }
    return records.PushArray(r);
}
// Events match coop_skill_notice.inc. Only numeric arguments cross the client command channel.
enum { NoticeHide, NoticeActive, NoticeCooldown, NoticeReady };
void SkillNotice(int c,int event,int detail,int seconds) {
    ClientCommand(c,"coop_skill_notice %d %d %d %d",c,event,detail,seconds);
}
void HideCountdown(int c) {
    if(countdownSeconds[c]==0) return;
    countdownSeconds[c]=0;
    if(IsClientInGame(c) && !IsFakeClient(c))
        SkillNotice(c,NoticeHide,0,0);
}
void ShowCountdown(int c,int w,Record r,int seconds) {
    if(seconds>8) seconds=8;
    if(r.ref==countdownRef[c] && seconds==countdownSeconds[c]) return;
    int detail=r.kind;
    if(r.kind==16 && GetEntProp(w,Prop_Send,"m_isDualWielding")) detail=19;
    SkillNotice(c,NoticeActive,detail,seconds);
    countdownRef[c]=r.ref;
    countdownSeconds[c]=seconds;
}
void StartSkill(int c,int w,int ref,int kind,int index,float now) {
    bool melee=kind==MELEE_KIND;
    Record r;
    if(index>=0) {
        records.GetArray(index,r);
        if(now<r.end) return;
        if(now<r.ready) {
            int remaining=RoundToCeil(r.ready-now);
            SkillNotice(c,NoticeCooldown,melee?1:0,remaining>30?30:remaining);
            return;
        }
    }
    int clip=0;
    if(!melee) {
        if(Reloading(w)) return;
        clip=GetEntProp(w,Prop_Send,"m_iClip1");
        if(clip<=0) return;
    }
    r.user=GetClientUserId(c);r.ref=ref;r.initialClip=clip;
    r.end=now+ACTIVE_TIME;r.ready=r.end+COOLDOWN;r.notified=false;r.kind=kind;
    if(index<0) {
        index=Allocate(r);
        equippedRecord[c]=index;
    } else records.SetArray(index,r);
    ShowCountdown(c,w,r,RoundToCeil(r.end-now));
    if(melee) return;
    // The same native grenade2 edge that starts the skill does not synthesize fire.
    if(w<sizeof(reloadRefs) && reloadRefs[w]!=ref) {
        SDKHook(w,SDKHook_Reload,Reload);
        reloadRefs[w]=ref;
    }
    if(kind==12 || kind==15) {
        char call[130];
        Format(call,sizeof(call),"if (\"CoopFrenzyArmTrackedGun\" in getroottable()) CoopFrenzyArmTrackedGun(%d,self)",r.user);
        SetVariantString(call);
        AcceptEntityInput(w,"RunScriptCode");
    }
}
bool Running(int c,int w) {
    if(!enabled || !LiveSurvivor(c) || !Owned(c,w) || GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon")!=w) return false;
    int index=CurrentRecord(c,EntIndexToEntRef(w));
    if(index<0) return false;
    Record r;records.GetArray(index,r);
    return r.user==GetClientUserId(c) && r.ref==EntIndexToEntRef(w) && GetGameTime()<r.end;
}
public Action Reload(int w) {
    int c=GetEntPropEnt(w,Prop_Send,"m_hOwnerEntity");
    return c>=1 && c<=MaxClients && Running(c,w) ? Plugin_Handled:Plugin_Continue;
}
void EndMeleeAnimation(int c) {
    int w=EntRefToEntIndex(meleeAnimationRef[c]);
    meleeAnimationRef[c]=INVALID_ENT_REFERENCE;
    if(w<=MaxClients || w>=sizeof(meleeAnimator) || !IsValidEntity(w) || meleeAnimator[w]!=c) return;
    meleeAnimator[w]=0;
    if(GetEntPropFloat(w,Prop_Send,"m_flPlaybackRate")==meleeBoostedRate[c])
        SetEntPropFloat(w,Prop_Send,"m_flPlaybackRate",meleeBaseRate[c]);
}
public Action L4D_OnStartMeleeSwing(int c,bool primary) {
    if(!enabled || c<1 || c>MaxClients || !IsClientInGame(c)) return Plugin_Continue;
    int w=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon");
    if(w<=MaxClients || w>=sizeof(meleeAnimator) || !Owned(c,w)) return Plugin_Continue;
    if(meleeAnimator[w]>0 && meleeAnimator[w]!=c) EndMeleeAnimation(meleeAnimator[w]);
    priorMeleeRecovery[c]=GetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack");
    return Plugin_Continue;
}
public void L4D_OnStartMeleeSwing_Post(int c,bool primary) {
    if(!primary || !enabled || !LiveSurvivor(c)) return;
    int w=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon");
    if(!Running(c,w) || !IsStandardMelee(w) || !GetEntProp(w,Prop_Send,"m_bInMeleeSwing")) return;
    float now=GetGameTime();
    float next=GetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack");
    if(next<=now || next<=priorMeleeRecovery[c] || w>=sizeof(meleeAnimator)) return;
    int ref=EntIndexToEntRef(w);
    if(meleeAnimator[w]>0 && meleeAnimator[w]!=c) EndMeleeAnimation(meleeAnimator[w]);
    if(meleeAnimationRef[c]!=INVALID_ENT_REFERENCE) EndMeleeAnimation(c);
    float rate=GetEntPropFloat(w,Prop_Send,"m_flPlaybackRate");
    // The melee weapon carries the first-person attack playback rate over the network.
    meleeAnimationRef[c]=ref;
    meleeAnimator[w]=c;
    meleeBaseRate[c]=rate;
    meleeBoostedRate[c]=(rate>0.0?rate:1.0)*FIRE_SPEED;
    float nextSwing=now+(next-now)/FIRE_SPEED;
    meleeAnimationEnd[c]=nextSwing;
    int view=GetEntPropEnt(c,Prop_Send,"m_hViewModel",0);
    meleeViewRef[c]=INVALID_ENT_REFERENCE;
    if(view>MaxClients && IsValidEntity(view)) {
        meleeViewRef[c]=EntIndexToEntRef(view);
        meleeLayerSequence[c]=GetEntProp(view,Prop_Send,"m_nLayerSequence");
        meleeLayerStart[c]=GetEntPropFloat(view,Prop_Send,"m_flLayerStartTime");
        // The native CountdownTimer's timestamp includes the visible follow-through.
        if(meleeSwingTimer>0) {
            float end=GetEntDataFloat(w,meleeSwingTimer+8);
            if(end>now && end-now<5.0) meleeAnimationEnd[c]=now+(end-now)/FIRE_SPEED;
        }
    }
    SetEntPropFloat(w,Prop_Send,"m_flPlaybackRate",meleeBoostedRate[c]);
    SetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack",nextSwing);
}
void UpdateMeleeAnimation(int c) {
    int w=EntRefToEntIndex(meleeAnimationRef[c]),view=EntRefToEntIndex(meleeViewRef[c]);
    if(!IsClientInGame(c) || !LiveSurvivor(c) || !Owned(c,w) || view<=MaxClients
        || GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon")!=w || GetEntPropEnt(c,Prop_Send,"m_hViewModel",0)!=view
        || GetGameTime()>=meleeAnimationEnd[c] || GetEntProp(view,Prop_Send,"m_nLayerSequence")!=meleeLayerSequence[c]
        || GetEntPropFloat(view,Prop_Send,"m_flLayerStartTime")!=meleeLayerStart[c]) {
        EndMeleeAnimation(c);
        return;
    }
    // The engine can reset weapon playback when the trigger is released. Keep
    // the original primary animation fast only while this exact layer survives.
    float rate=GetEntPropFloat(w,Prop_Send,"m_flPlaybackRate");
    if(rate==meleeBaseRate[c])
        SetEntPropFloat(w,Prop_Send,"m_flPlaybackRate",meleeBoostedRate[c]);
    else if(rate!=meleeBoostedRate[c])
        EndMeleeAnimation(c);
}
// Runs once per real server user command. This never adds IN_ATTACK, queues
// another command, writes ammunition, or shortens a native fire deadline.
public Action OnPlayerRunCmd(int c,int &buttons) {
    if(!enabled || IsFakeClient(c)) return Plugin_Continue;
    bool down=(buttons&IN_ATTACK)!=0, edge=down&&!triggerDown[c];
    triggerDown[c]=down;
    if(!LiveSurvivor(c)) {
        triggerRef[c]=INVALID_ENT_REFERENCE;
        triggerFreshWeapon[c]=false;
        return Plugin_Continue;
    }
    int w=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon");
    if(!Owned(c,w)) {
        triggerRef[c]=INVALID_ENT_REFERENCE;
        triggerFreshWeapon[c]=false;
        return Plugin_Continue;
    }
    int ref=EntIndexToEntRef(w);
    if(ref!=triggerRef[c]) {
        triggerRef[c]=ref;
        triggerFreshWeapon[c]=false;
        triggerShot[c]=false;
        int kind=GunType(w);
        // Keep a native burst as one burst; only gate entry into the next burst.
        triggerPumpGuest[c]=(kind==3 || kind==4) && (IsDedicatedServer() || c!=1);
        triggerRapid[c]=(kind>=0 && kind<=2) || (kind>=7 && kind<=10) || kind==15;
        triggerRepeat[c]=(kind==3 || kind==4) || (kind>=11 && kind<=14) || kind==16 || kind==17;
        if(kind<0) {
            char cls[48];GetEntityClassname(w,cls,sizeof(cls));
            triggerRepeat[c]=StrEqual(cls,"weapon_grenade_launcher");
        }
    }
    if(!down) {
        triggerShot[c]=false;
        triggerFreshWeapon[c]=false;
        return Plugin_Continue;
    }
    int tick=GetEntProp(c,Prop_Send,"m_nTickBase");
    if(edge) {
        triggerBegin[c]=tick;
        triggerShot[c]=false;
        triggerFreshWeapon[c]=true;
        return Plugin_Continue;
    }
    // All four keep physical IN_ATTACK. Pumps re-arm the native firing latch
    // only after a real shot and after their existing readiness gates expire.
    bool shortPress=(tick-triggerBegin[c])*GetTickInterval()<TRIGGER_HOLD;
    if(triggerRapid[c] && triggerFreshWeapon[c] && triggerShot[c] && shortPress) {
        buttons&=~IN_ATTACK;
        return Plugin_Changed;
    }
    if(!triggerRepeat[c] || !triggerFreshWeapon[c] || !triggerShot[c] || (buttons&(IN_RELOAD|IN_ATTACK2))
        || shortPress || Reloading(w)
        || GetEntProp(w,Prop_Send,"m_iClip1")<=0) return Plugin_Continue;
    float commandTime=(tick+1)*GetTickInterval();
    if(GetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack")>commandTime+0.0001 ||
        GetEntPropFloat(c,Prop_Send,"m_flNextAttack")>commandTime+0.0001) return Plugin_Continue;
    if(HasEntProp(w,Prop_Send,"m_isHoldingFireButton") && HasEntProp(w,Prop_Send,"m_releasedFireButton")) {
        SetEntProp(w,Prop_Send,"m_isHoldingFireButton",0);
        SetEntProp(w,Prop_Send,"m_releasedFireButton",1);
    }
    return Plugin_Continue;
}
void CheckCarriedReady(int c,float now) {
    int user=GetClientUserId(c);
    Record r;
    for(int slot=0;slot<=1;slot++) {
        int carried=GetPlayerWeaponSlot(c,slot);
        if(carried<=MaxClients || !IsValidEntity(carried)) continue;
        int idx=FindRecord(user,EntIndexToEntRef(carried));
        if(idx<0) continue;
        records.GetArray(idx,r);
        if(!r.notified && now>=r.ready) {
            SkillNotice(c,NoticeReady,slot,0);
            r.notified=true;
            records.SetArray(idx,r);
            return;
        }
    }
}
public void OnPlayerRunCmdPre(int c,int buttons,int impulse,const float vel[3],const float angles[3],int weapon,int subtype,int cmdnum,int tickcount,int seed,const int mouse[2]) {
    if(!enabled || IsFakeClient(c)) return;
    if(meleeAnimationRef[c]!=INVALID_ENT_REFERENCE &&
        (GetGameTime()>=meleeAnimationEnd[c] || (buttons&IN_ATTACK2)!=0 || !LiveSurvivor(c)
        || GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon")!=EntRefToEntIndex(meleeAnimationRef[c])))
        EndMeleeAnimation(c);
    bool down=(buttons & SKILL_BUTTON)!=0;
    bool edge=down && !pressed[c];
    pressed[c]=down;
    if(!LiveSurvivor(c)) {
        HideCountdown(c);
        return;
    }
    int w=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon");
    if(w<=MaxClients) {
        HideCountdown(c);
        equippedRef[c]=INVALID_ENT_REFERENCE;equippedRecord[c]=-1;return;
    }
    int ref=EntIndexToEntRef(w);
    int index=CurrentRecord(c,ref);
    float now=GetGameTime();
    // Remote user commands can briefly run at an earlier predicted time.
    // Display time never goes backwards, even while switching weapons.
    if(now>countdownClock[c]) countdownClock[c]=now;
    if(index>=0) {
        Record r;records.GetArray(index,r);
        if(countdownClock[c]<r.end) {
            ShowCountdown(c,w,r,RoundToCeil(r.end-countdownClock[c]));
            return;
        }
        HideCountdown(c);
    } else HideCountdown(c);
    CheckCarriedReady(c,now);
    if(edge) {
        int kind=GunType(w);
        if(kind<0 && IsStandardMelee(w)) kind=MELEE_KIND;
        if(kind>=0) StartSkill(c,w,ref,kind,index,now);
    }
}
public Action Fired(Event e,const char[] name,bool quiet) {
    if(!enabled) return Plugin_Continue;
    int c=GetClientOfUserId(e.GetInt("userid"));
    if(!LiveSurvivor(c)) return Plugin_Continue;
    int w=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon");
    if(Owned(c,w) && triggerDown[c] && triggerRef[c]==EntIndexToEntRef(w))
        triggerShot[c]=true;
    if(!Running(c,w) || IsStandardMelee(w)) return Plugin_Continue;
    int clip=GetEntProp(w,Prop_Send,"m_iClip1");
    if(clip<=0) return Plugin_Continue;
    pendingRef[c]=EntIndexToEntRef(w);
    pendingClip[c]=clip;
    pendingTick[c]=GetGameTickCount();
    firedTime[c]=GetGameTime();
    // A lock at one must not enter the native empty-magazine path. M60 can be
    // deleted there; automatics can be slowed even if the clip is then restored.
    // Lend one round only inside an already-confirmed shot.
    pendingLoan[c]=clip==1;
    if(pendingLoan[c]) SetEntProp(w,Prop_Send,"m_iClip1",2);
    return Plugin_Continue;
}
void ScaleScarBurst(int w,float first) {
    if(scarBurstOffset<0) return;
    // Vanilla uses three absolute deadlines: rounds two, three, then the next burst.
    // Validate a fresh complete triple before altering it. The engine clears slots
    // one at a time, so the second and third weapon_fire events cannot rescale it.
    float second=GetEntDataFloat(w,scarBurstOffset);
    float third=GetEntDataFloat(w,scarBurstOffset+4);
    float end=GetEntDataFloat(w,scarBurstOffset+8);
    float step=third-second, start=second-step;
    if(step<0.04 || step>0.12 || FloatAbs(start-first)>0.05 || end-third<0.09 || end-third>0.35) return;
    SetEntDataFloat(w,scarBurstOffset,start+(second-start)/FIRE_SPEED);
    SetEntDataFloat(w,scarBurstOffset+4,start+(third-start)/FIRE_SPEED);
    SetEntDataFloat(w,scarBurstOffset+8,start+(end-start)/FIRE_SPEED);
}
void AfterShot(int c) {
    int w=EntRefToEntIndex(pendingRef[c]);
    pendingRef[c]=INVALID_ENT_REFERENCE;
    if(!LiveSurvivor(c) || !Owned(c,w) || GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon")!=w) return;
    int clip=GetEntProp(w,Prop_Send,"m_iClip1");
    if(clip<pendingClip[c] || (pendingLoan[c] && clip>pendingClip[c]))
        SetEntProp(w,Prop_Send,"m_iClip1",pendingClip[c]);
    if(Reloading(w)) return;
    int kind=GunType(w);
    if(kind==9) ScaleScarBurst(w,firedTime[c]);
    float now=GetGameTime(),next=GetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack");
    if(next<=now) return;
    float scaled=now+(next-now)/FIRE_SPEED;
    SetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack",scaled);
}

// During cooldown the client has to see a released latch before predicting
// the next pump shot. Do not create attack commands, alter native deadlines,
// send duplicate effects, or touch the local listen host's native feedback.
void PublishPumpReady(int c,int buttons) {
    if(!triggerPumpGuest[c] || !triggerDown[c] || !triggerShot[c] || !triggerFreshWeapon[c] ||
        !(buttons&IN_ATTACK) || (buttons&(IN_ATTACK2|IN_RELOAD|IN_USE)) || !LiveSurvivor(c)) return;
    int w=EntRefToEntIndex(triggerRef[c]);
    if(!Owned(c,w) || GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon")!=w || Reloading(w) ||
        GetEntProp(w,Prop_Send,"m_iClip1")<=0) return;
    int tick=GetEntProp(c,Prop_Send,"m_nTickBase");
    float clock=tick*GetTickInterval();
    if((tick-triggerBegin[c])*GetTickInterval()<TRIGGER_HOLD ||
        GetEntPropFloat(c,Prop_Send,"m_flNextAttack")>clock+0.0001 ||
        GetEntPropFloat(w,Prop_Send,"m_flNextPrimaryAttack")<=clock+0.0001) return;
    if(HasEntProp(w,Prop_Send,"m_isHoldingFireButton") && HasEntProp(w,Prop_Send,"m_releasedFireButton")) {
        if(GetEntProp(w,Prop_Send,"m_isHoldingFireButton")!=0)
            SetEntProp(w,Prop_Send,"m_isHoldingFireButton",0);
        if(GetEntProp(w,Prop_Send,"m_releasedFireButton")==0)
            SetEntProp(w,Prop_Send,"m_releasedFireButton",1);
    }
}
public void OnPlayerRunCmdPost(int c,int buttons,int impulse,const float vel[3],const float angles[3],int weapon,int subtype,int cmdnum,int tickcount,int seed,const int mouse[2]) {
    if(enabled && pendingRef[c]!=INVALID_ENT_REFERENCE) AfterShot(c);
    if(enabled && triggerPumpGuest[c]) PublishPumpReady(c,buttons);
}
public void OnGameFrame() {
    if(!enabled) return;
    int tick=GetGameTickCount();
    for(int c=1;c<=MaxClients;c++) {
        if(meleeAnimationRef[c]!=INVALID_ENT_REFERENCE) UpdateMeleeAnimation(c);
        if(pendingRef[c]!=INVALID_ENT_REFERENCE && tick>pendingTick[c]) AfterShot(c);
    }
}
