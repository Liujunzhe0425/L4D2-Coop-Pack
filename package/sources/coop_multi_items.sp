#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <sdktools>
#include <sdkhooks>
#include <left4dhooks>


public Plugin myinfo = {name="Co-op multi items",author="Local",description="Nine independent supplies per survivor",version="1.0"};
static const int PRIVATE_CLIP_TAG=128;
static const char items[][]={
    "weapon_pipe_bomb","weapon_molotov","weapon_vomitjar","weapon_first_aid_kit","weapon_defibrillator",
    "weapon_upgradepack_explosive","weapon_upgradepack_incendiary","weapon_adrenaline","weapon_pain_pills"
};
int g_BagMask[MAXPLAYERS+1],g_ActiveItemBit[MAXPLAYERS+1],physical[MAXPLAYERS+1][3],physicalRef[MAXPLAYERS+1][3];
int lastMask[MAXPLAYERS+1],lastActive[MAXPLAYERS+1],oldButtons[MAXPLAYERS+1];
bool changing[MAXPLAYERS+1],preparing[MAXPLAYERS+1][3],transition;
int spent[MAXPLAYERS+1][9], lastCommitTick[MAXPLAYERS+1][9], committedProjectile[2049];
float useUntil[MAXPLAYERS+1][9];
StringMap travelers, incoming;
float readyAfter[MAXPLAYERS+1];
char expectedMap[PLATFORM_MAX_PATH];
bool checkedRoute;
void BagKeys(int c,char[] uid,int uidLen,char[] steam,int steamLen){
    FormatEx(uid,uidLen,"session:%d",GetClientUserId(c));steam[0]=0;
    char a[32];if(GetClientAuthId(c,AuthId_Steam2,a,sizeof(a)))FormatEx(steam,steamLen,"account:%s",a);
}
void CacheBag(int c,int mask){
    char u[40],a[48];BagKeys(c,u,sizeof(u),a,sizeof(a));travelers.SetValue(u,mask);
    if(a[0])travelers.SetValue(a,mask);
    if(!checkedRoute){
        checkedRoute=true;int e=FindEntityByClassname(-1,"info_changelevel");
        if(e>MaxClients && HasEntProp(e,Prop_Data,"m_mapName"))GetEntPropString(e,Prop_Data,"m_mapName",expectedMap,sizeof(expectedMap));
    }
}
void RestoreBag(int c){
    if(incoming.Size==0 || GetGameTime()<readyAfter[c])return;
    char u[40],a[48];BagKeys(c,u,sizeof(u),a,sizeof(a));int mask;
    if((a[0] && incoming.GetValue(a,mask)) || incoming.GetValue(u,mask)){
        g_BagMask[c]|=mask;incoming.Remove(u);if(a[0])incoming.Remove(a);
    }
}
Handle switchWeapon;
void SelectWeapon(int c,int w){SDKCall(switchWeapon,c,w,0);}

int Group(int bit){return bit<3?0:bit<7?1:2;}
int GroupMask(int group){return group==0?7:group==1?120:384;}
bool Survivor(int c){return c>0 && c<=MaxClients && IsClientInGame(c) && GetClientTeam(c)==2;}
int ItemBit(int w){
    if(w<=MaxClients || !IsValidEntity(w)) return -1;
    char cls[64];
    GetEntityClassname(w,cls,sizeof(cls));
    ReplaceString(cls,sizeof(cls),"_spawn","");
    for(int b=0;b<sizeof(items);b++) if(StrEqual(cls,items[b])) return b;
    return -1;
}
int FirstBit(int mask){for(int b=0;b<9;b++) if(mask & (1<<b)) return b; return -1;}
void Reset(int c){
    g_BagMask[c]=0;g_ActiveItemBit[c]=-1;lastMask[c]=-1;lastActive[c]=-2;oldButtons[c]=0;changing[c]=false;
    for(int b=0;b<9;b++){spent[c][b]=lastCommitTick[c][b]=0;useUntil[c][b]=0.0;}
    for(int i=0;i<3;i++){physical[c][i]=-1;physicalRef[c][i]=INVALID_ENT_REFERENCE;preparing[c][i]=false;}
}
#include "coop_checkpoint_bag.inc"
void Push(int c){
    g_ActiveItemBit[c]=ItemBit(GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon"));
    if(lastMask[c]!=g_BagMask[c] || EntRefToEntIndex(checkpointBagMirror[c])<=MaxClients) CheckpointBagPublish(c);
    if(lastMask[c]==g_BagMask[c] && lastActive[c]==g_ActiveItemBit[c]) return;
    if(!transition)CacheBag(c,g_BagMask[c]);
    ClientCommand(c,"coop_multi_hud %d %d %d",c,g_BagMask[c],g_ActiveItemBit[c]);
    lastMask[c]=g_BagMask[c]; lastActive[c]=g_ActiveItemBit[c];
}
public APLRes AskPluginLoad2(Handle me,bool late,char[] error,int length){
    MarkNativeAsOptional("CoopCheckpointIdentityReady");RegPluginLibrary("coop_multi_items");CreateNative("CoopMultiItems_GetMask",GetMask);return APLRes_Success;
}
public any GetMask(Handle plugin,int params){
    int c=GetNativeCell(1);return c>0 && c<=MaxClients?g_BagMask[c]:0;
}
public void OnPluginStart(){
    GameData data=new GameData("sdkhooks.games");
    StartPrepSDKCall(SDKCall_Player);
    PrepSDKCall_SetFromConf(data,SDKConf_Virtual,"Weapon_Switch");
    PrepSDKCall_AddParameter(SDKType_CBaseEntity,SDKPass_Pointer);
    PrepSDKCall_AddParameter(SDKType_PlainOldData,SDKPass_Plain);
    PrepSDKCall_SetReturnInfo(SDKType_Bool,SDKPass_Plain);
    switchWeapon=EndPrepSDKCall();
    delete data;
    if(switchWeapon==null) SetFailState("Missing SDKHooks Weapon_Switch");
    travelers=new StringMap();incoming=new StringMap();
    RegConsoleCmd("coop_inv_cmd",Cycle);
    RegServerCmd("coop_checkpoint_apply_bag",CheckpointBagRestore);
    RegServerCmd("coop_checkpoint_freeze_bag",CheckpointBagFreeze);
    HookEvent("player_spawn",Spawned);
    HookEvent("player_transitioned",CheckpointBagTransitioned);
    HookEvent("pills_used",SupplyUsed,EventHookMode_Pre);
    HookEvent("adrenaline_used",SupplyUsed,EventHookMode_Pre);
    HookEvent("player_death",Died,EventHookMode_Pre);
    HookEvent("player_bot_replace",Replaced);
    HookEvent("bot_player_replace",Replaced);
    HookEvent("map_transition",Transition,EventHookMode_PostNoCopy);
    for(int c=1;c<=MaxClients;c++) if(IsClientInGame(c)) OnClientPutInServer(c);
}
public void OnMapStart(){
    CheckpointBagMapReset();
    char map[PLATFORM_MAX_PATH];GetCurrentMap(map,sizeof(map));
    StringMap spare=incoming;incoming=travelers;travelers=spare;travelers.Clear();
    if(!transition && (!expectedMap[0] || !StrEqual(expectedMap,map,false)))incoming.Clear();
    expectedMap[0]=0;checkedRoute=false;
    transition=false;
    for(int e=0;e<sizeof(committedProjectile);e++) committedProjectile[e]=0;
    for(int c=1;c<=MaxClients;c++) Reset(c);
}
public void OnClientPutInServer(int c){
    Reset(c);readyAfter[c]=GetGameTime()+1.0;SDKHook(c,SDKHook_WeaponSwitch,GuardDownedSwitch);SDKHook(c,SDKHook_WeaponCanUse,CanUse);SDKHook(c,SDKHook_WeaponDropPost,ClearPrivatePickupAfterDrop);
}
public void OnClientDisconnect(int c){CheckpointBagDispose(c);Reset(c);}
public void Transition(Event e,const char[] n,bool quiet){
    transition=true; // Retain the last live snapshot; native entities may already be detached.
}
public void Spawned(Event e,const char[] n,bool quiet){RequestFrame(SpawnFrame,e.GetInt("userid"));}
public void SpawnFrame(int uid){
    int c=GetClientOfUserId(uid);
    if(Survivor(c)) checkpointSpawnUid[c]=uid;
    if(!Survivor(c) || IsFakeClient(c)) return;
    readyAfter[c]=GetGameTime()+1.0;
    lastMask[c]=-1;Sync(c);
}
public void Replaced(Event e,const char[] n,bool quiet){
    int human=GetClientOfUserId(e.GetInt("player")),bot=GetClientOfUserId(e.GetInt("bot"));
    if(!human || !bot) return;
    bool idle=StrEqual(n,"player_bot_replace");
    int from=idle?human:bot,to=idle?bot:human;
    int mask=g_BagMask[from];
    if(!idle) for(int k=0;k<3;k++) {
        int old=physical[from][k],cur=ItemBit(GetPlayerWeaponSlot(to,k+2));
        if(old>=0 && old!=cur) mask &= ~(1<<old);
    }
    Reset(from);Reset(to);g_BagMask[to]=mask;
    for(int k=0;k<3;k++){
        int w=GetPlayerWeaponSlot(to,k+2);
        physical[to][k]=ItemBit(w);physicalRef[to][k]=physical[to][k]>=0?EntIndexToEntRef(w):INVALID_ENT_REFERENCE;
    }
    if(!idle) RequestFrame(SpawnFrame,GetClientUserId(to));
}
bool Spent(int c,int w,int bit){return bit>=0 && spent[c][bit]==EntIndexToEntRef(w);}
void RetireSpent(any uid){
    int c=GetClientOfUserId(uid);
    if(!Survivor(c)||!IsPlayerAlive(c)||transition)return;
    for(int k=0;k<3;k++){
        int w=GetPlayerWeaponSlot(c,k+2),bit=ItemBit(w);
        if(Spent(c,w,bit)){changing[c]=true;DiscardSlot(c,w);changing[c]=false;}
    }
    Sync(c);
}
void Commit(int c,int bit,int projectile=0){
    if(!Survivor(c)||IsFakeClient(c)||changing[c]||transition || !(g_BagMask[c]&(1<<bit)))return;
    int w=GetPlayerWeaponSlot(c,Group(bit)+2);
    bool matching=ItemBit(w)==bit && !Spent(c,w,bit);
    if(!matching && useUntil[c][bit]<GetGameTime())return; // no matching outgoing use
    int tick=GetGameTickCount();
    if(lastCommitTick[c][bit]==tick)return;
    if(projectile>MaxClients && projectile<sizeof(committedProjectile)){
        int ref=EntIndexToEntRef(projectile);
        if(committedProjectile[projectile]==ref)return;
        committedProjectile[projectile]=ref;
    }
    lastCommitTick[c][bit]=tick;useUntil[c][bit]=0.0;
    g_BagMask[c]&=~(1<<bit);
    // A native detach may follow the callback. A same-tick switch may also
    // have equipped a replacement representing the same already-spent bit.
    // Suppress that exact entity ref, never a subsequent ground pickup.
    spent[c][bit]=matching?EntIndexToEntRef(w):0;
    Push(c);RequestFrame(RetireSpent,GetClientUserId(c));
}
public void L4D_PipeBombProjectile_Post(int c,int ent,const float pos[3],const float ang[3],const float vel[3],const float rot[3]){
    if(ent>MaxClients)Commit(c,0,ent);
}
public void L4D_MolotovProjectile_Post(int c,int ent,const float pos[3],const float ang[3],const float vel[3],const float rot[3]){
    if(ent>MaxClients)Commit(c,1,ent);
}
public void L4D2_VomitJarProjectile_Post(int c,int ent,const float pos[3],const float ang[3],const float vel[3],const float rot[3]){
    if(ent>MaxClients)Commit(c,2,ent);
}
public void SupplyUsed(Event e,const char[] name,bool quiet){
    int c=GetClientOfUserId(e.GetInt("userid")),bit=StrEqual(name,"pills_used")?8:7;
    if(!Survivor(c)||useUntil[c][bit]<GetGameTime())return;
    Commit(c,bit);
}
int PrivateClipOffset(int w){
    char cls[64];
    if(!GetEntityNetClass(w,cls,sizeof(cls)))return -1;
    return FindSendPropInfo(cls,"m_iClip2");
}
void MarkPrivatePickup(int c,int w){
    // This is local-owner networked; the tag arrives with the very snapshot
    // that would generate the client-only weapon_pickup cue. None of these
    // supply classes has a secondary clip; leave any other value untouched.
    // The send prop packs a 32-bit value into eight bits. Write the full
    // field rather than leaving the high bytes of the ordinary -1 sentinel.
    int offset=PrivateClipOffset(w);
    if(c>0 && c<=64 && offset>0 && GetEntData(w,offset,4)==-1)
        SetEntData(w,offset,PRIVATE_CLIP_TAG+c,4,true);
}
void ClearPrivatePickup(int w){
    if(ItemBit(w)<0)return;
    int offset=PrivateClipOffset(w);
    if(offset<=0)return;
    int tag=GetEntData(w,offset,4);
    if(tag>PRIVATE_CLIP_TAG && tag<=PRIVATE_CLIP_TAG+64) SetEntData(w,offset,-1,4,true);
}
public void ClearPrivatePickupAfterDrop(int c,int w){ClearPrivatePickup(w);}
bool DownedHuman(int c){
    return Survivor(c) && !IsFakeClient(c) && IsPlayerAlive(c) && GetEntProp(c,Prop_Send,"m_isIncapacitated")!=0;
}
bool BlockPrimary(int c,int w){
    return w>MaxClients && DownedHuman(c) && w==GetPlayerWeaponSlot(c,0);
}
// Native auto-selection during detach is not a coop_inv_cmd. Reject it BEFORE
// Weapon_Switch can expose a temporary primary in the stock equipment row.
public Action GuardDownedSwitch(int c,int w){
    return BlockPrimary(c,w) ? Plugin_Handled : Plugin_Continue;
}
void DiscardSlot(int c,int w){
    // Avoid leaving a selected throwable dangling while the slot is replaced.
    // Do not touch the bag, force a deploy, or override a throw in progress.
    if(DownedHuman(c) && GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon")==w && GetPlayerWeaponSlot(c,2)==w){
        int sidearm=GetPlayerWeaponSlot(c,1);
        if(sidearm>MaxClients) SelectWeapon(c,sidearm);
    }
    if(RemovePlayerItem(c,w)) RemoveEntity(w);
}
int Materialize(int c,int bit,bool select){
    int group=Group(bit),w=GetPlayerWeaponSlot(c,group+2);
    changing[c]=true;
    if(ItemBit(w)!=bit){
        if(w>MaxClients) DiscardSlot(c,w);
        // GivePlayerItem goes through the world pickup path and emits HUD/sound.
        // Equip the private replacement without taking anything from the floor.
        w=CreateEntityByName(items[bit]);
        if(w>MaxClients){
            DispatchSpawn(w);EquipPlayerWeapon(c,w);
            if(GetPlayerWeaponSlot(c,group+2)!=w){
                if(IsValidEntity(w))RemoveEntity(w);w=-1;
            }else MarkPrivatePickup(c,w);
        }
    }
    if(w>MaxClients){
        physical[c][group]=bit;physicalRef[c][group]=EntIndexToEntRef(w);
        if(select) SelectWeapon(c,w);
    }
    changing[c]=false;
    return w;
}
void Sync(int c){
    if(!Survivor(c) || IsFakeClient(c) || !IsPlayerAlive(c) || changing[c] || transition || CheckpointBagFrozen(c)) return;
    for(int k=0;k<3;k++){
        int w=GetPlayerWeaponSlot(c,k+2),cur=ItemBit(w),old=physical[c][k];
        if(Spent(c,w,cur))continue;
        if(old>=0 && old!=cur && !preparing[c][k]) g_BagMask[c] &= ~(1<<old);
        preparing[c][k]=false;
        if(cur>=0) g_BagMask[c] |= 1<<cur;
        physical[c][k]=cur;physicalRef[c][k]=cur>=0?EntIndexToEntRef(w):INVALID_ENT_REFERENCE;
        int next=FirstBit(g_BagMask[c]&GroupMask(k));
        if(cur<0 && next>=0) Materialize(c,next,false);
    }
    RestoreBag(c);Push(c);
}
public void OnPlayerRunCmdPost(int c,int buttons,int impulse,const float vel[3],const float angles[3],int weapon,int subtype,int cmdnum,int tickcount,int seed,const int mouse[2]){Sync(c);}
bool PreparePickup(int c,int bit) {
    int slot=Group(bit);
    if(g_BagMask[c]&(1<<bit)) return false;
    int w=GetPlayerWeaponSlot(c,slot+2),old=ItemBit(w);
    if(old>=0 && old!=bit) {
        g_BagMask[c]|=1<<old; preparing[c][slot]=true; physical[c][slot]=-1;physicalRef[c][slot]=INVALID_ENT_REFERENCE;
        DiscardSlot(c,w);
    }
    return true;
}
public Action CanUse(int c,int w){
    if(!Survivor(c) || IsFakeClient(c) || !IsPlayerAlive(c) || changing[c]) return Plugin_Continue;
    int bit=ItemBit(w);
    if(bit<0 || GetPlayerWeaponSlot(c,Group(bit)+2)==w) return Plugin_Continue;
    if(!PreparePickup(c,bit))return Plugin_Handled;
    ClearPrivatePickup(w); // ground item or hand-off, even if it once came out of a bag
    return Plugin_Continue;
}
public Action OnPlayerRunCmd(int c,int &buttons,int &impulse,float vel[3],float angles[3],int &weapon,int &subtype){
    // Ignore any queued stock primary request crossing the incap boundary.
    // Still process normal input, checkpoint and consumption logic this tick.
    bool filtered=BlockPrimary(c,weapon);
    if(filtered){weapon=0;subtype=0;}
    Action result=ProcessBagInput(c,buttons);
    return filtered && result==Plugin_Continue ? Plugin_Changed : result;
}
Action ProcessBagInput(int c,int &buttons){
    CheckpointBeforeCmd(c,buttons);
    if(!Survivor(c) || IsFakeClient(c) || !IsPlayerAlive(c)) return Plugin_Continue;
    if(buttons&IN_ATTACK){
        int w=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon"),bit=ItemBit(w);
        if(Spent(c,w,bit)){buttons&=~IN_ATTACK;return Plugin_Changed;}
        if((bit>=0 && bit<3)||bit>=7)useUntil[c][bit]=GetGameTime()+1.75;
    }
    int pressed=buttons & ~oldButtons[c];oldButtons[c]=buttons;
    if(!(buttons&(IN_USE|IN_ATTACK2))) return Plugin_Continue;
    int target=GetClientAimTarget(c,false);
    if(target<=0) return Plugin_Continue;
    float eye[3],pos[3];GetClientEyePosition(c,eye);
    GetEntPropVector(target,Prop_Send,"m_vecOrigin",pos);
    if(GetVectorDistance(eye,pos)>112.0) return Plugin_Continue;
    if(target<=MaxClients){
        int bit=ItemBit(GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon"));
        if((buttons&IN_ATTACK2) && bit>=7 && Survivor(target) && !IsFakeClient(target) && (g_BagMask[target]&(1<<bit))){
            buttons &= ~IN_ATTACK2;return Plugin_Changed;
        }
    }else if(buttons & IN_USE){
        int bit=ItemBit(target);
        if(bit>=0 && (g_BagMask[c]&(1<<bit))){buttons &= ~IN_USE;return Plugin_Changed;}
        if(bit>=0 && (pressed & IN_USE)) PreparePickup(c,bit);
    }
    return Plugin_Continue;
}
public Action Cycle(int c,int args){
    if(!Survivor(c) || IsFakeClient(c) || !IsPlayerAlive(c) || args!=1) return Plugin_Handled;
    char cmd[12];GetCmdArg(1,cmd,sizeof(cmd));
    int lo=0,hi=10,step=1;
    if(StrEqual(cmd,"slot3")){lo=2;hi=4;}
    else if(StrEqual(cmd,"slot4")){lo=5;hi=8;}
    else if(StrEqual(cmd,"slot5")){lo=9;hi=10;}
    else if(StrEqual(cmd,"prev")) step=-1;
    else if(!StrEqual(cmd,"next")) return Plugin_Handled;
    bool down=GetEntProp(c,Prop_Send,"m_isIncapacitated")!=0;
    if(down){
        if(StrEqual(cmd,"next") || StrEqual(cmd,"prev")){lo=1;hi=4;}
        else if(!StrEqual(cmd,"slot3"))return Plugin_Handled;
    }
    CheckpointBeforeCmd(c,IN_USE);
    int active=GetEntPropEnt(c,Prop_Send,"m_hActiveWeapon");
    int bit=ItemBit(active),at=(bit>=0)?bit+2:(active==GetPlayerWeaponSlot(c,0)?0:1);
    int span=hi-lo+1, start=at>=lo && at<=hi?at:(step>0?hi:lo);
    for(int i=1;i<=span;i++){
        int next=lo+((start-lo+step*i+span)%span);
        if(next<2){
            int weapon=GetPlayerWeaponSlot(c,next);
            if(weapon<=MaxClients) continue;
            if(next!=at) SelectWeapon(c,weapon);
        } else{
            if(!(g_BagMask[c]&(1<<(next-2)))) continue;
            if(next!=at) Materialize(c,next-2,true);
        }
        Push(c);break;
    }
    return Plugin_Handled;
}
void DropNear(const float origin[3],int bit,float pos[3]){
    pos[0]=origin[0]+13.0*Cosine(float(bit)*0.698132);pos[1]=origin[1]+13.0*Sine(float(bit)*0.698132);pos[2]=origin[2]+8.0;
}
public Action SettleDeathPile(Handle timer,DataPack pack){
    pack.Reset();float origin[3],place[3],rest[3]={0.0,0.0,0.0};
    for(int i=0;i<3;i++)origin[i]=pack.ReadFloat();
    for(int bit=0;bit<9;bit++){
        int w=EntRefToEntIndex(pack.ReadCell());
        if(w<=MaxClients || ItemBit(w)!=bit || GetEntPropEnt(w,Prop_Send,"m_hOwnerEntity")>0)continue;
        // Native death throws stocks away from the body. Keep the exact
        // engine objects and cancel only their brief initial launch velocity.
        ClearPrivatePickup(w);DropNear(origin,bit,place);TeleportEntity(w,place,NULL_VECTOR,rest);
    }
    return Plugin_Stop;
}
public void Died(Event e,const char[] n,bool quiet){
    int c=GetClientOfUserId(e.GetInt("userid"));
    if(!Survivor(c) || !g_BagMask[c]) return;
    float origin[3],pos[3];GetClientAbsOrigin(c,origin);
    int refs[9];
    for(int b=0;b<9;b++){
        refs[b]=INVALID_ENT_REFERENCE;
        if(!(g_BagMask[c]&(1<<b)))continue;
        int slot=Group(b),w=GetPlayerWeaponSlot(c,slot+2);
        // The three physical items still belong to the original death flow:
        // their inventory slots may already be detached in this event.
        if(physical[c][slot]==b || ItemBit(w)==b){
            refs[b]=ItemBit(w)==b?EntIndexToEntRef(w):physicalRef[c][slot];continue;
        }
        w=CreateEntityByName(items[b]);if(w<=MaxClients)continue;
        DropNear(origin,b,pos);TeleportEntity(w,pos,NULL_VECTOR,NULL_VECTOR);
        DispatchSpawn(w);
        SetEntProp(w,Prop_Send,"m_fEffects",GetEntProp(w,Prop_Send,"m_fEffects") & ~32);
        float rest[3]={0.0,0.0,0.0};TeleportEntity(w,pos,NULL_VECTOR,rest);refs[b]=EntIndexToEntRef(w);
    }
    DataPack pack;CreateDataTimer(0.07,SettleDeathPile,pack,TIMER_FLAG_NO_MAPCHANGE);
    for(int j=0;j<3;j++)pack.WriteFloat(origin[j]);
    for(int b=0;b<9;b++)pack.WriteCell(refs[b]);
    if(!transition && !IsFakeClient(c))CacheBag(c,0);
    Reset(c);
}
