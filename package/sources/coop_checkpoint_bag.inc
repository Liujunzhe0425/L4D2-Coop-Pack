/* SourceMod side of snapshot exchange. The mirror is server-only and unnetworked. */
int checkpointBagMirror[MAXPLAYERS+1];
int checkpointBagFrozenUid[MAXPLAYERS+1];
float checkpointBagFrozenUntil[MAXPLAYERS+1];
void CheckpointBagPublish(int c){
    int ent=EntRefToEntIndex(checkpointBagMirror[c]);
    if(ent<=MaxClients || !IsValidEntity(ent)){
        ent=CreateEntityByName("info_target");
        if(ent<=MaxClients) return;
        DispatchSpawn(ent);
        checkpointBagMirror[c]=EntIndexToEntRef(ent);
    }
    char name[64];
    FormatEx(name,sizeof(name),"coop_cp_bag_%d_%03d",GetClientUserId(c),g_BagMask[c]);
    DispatchKeyValue(ent,"targetname",name);
}
void CheckpointBagDispose(int c){
    int ent=EntRefToEntIndex(checkpointBagMirror[c]);
    if(ent>MaxClients && IsValidEntity(ent)) RemoveEntity(ent);
    checkpointBagMirror[c]=INVALID_ENT_REFERENCE;
}
bool CheckpointBagFrozen(int c){
    return checkpointBagFrozenUid[c]==GetClientUserId(c) && GetGameTime()<checkpointBagFrozenUntil[c];
}
public Action CheckpointBagFreeze(int argc){
    if(argc!=1) return Plugin_Handled;
    char text[16]; GetCmdArg(1,text,sizeof(text));
    int uid;
    if(StringToIntEx(text,uid)!=strlen(text) || uid<=0) return Plugin_Handled;
    int c=GetClientOfUserId(uid);
    if(!Survivor(c) || IsFakeClient(c) || !IsPlayerAlive(c) || transition) return Plugin_Handled;
    checkpointBagFrozenUid[c]=uid;
    checkpointBagFrozenUntil[c]=GetGameTime()+0.8;
    return Plugin_Handled;
}
public Action CheckpointBagRestore(int argc){
    if(argc!=2) return Plugin_Handled;
    char uidText[16],maskText[8];
    GetCmdArg(1,uidText,sizeof(uidText));
    GetCmdArg(2,maskText,sizeof(maskText));
    int uid,mask;
    if(StringToIntEx(uidText,uid)!=strlen(uidText) || StringToIntEx(maskText,mask)!=strlen(maskText)
        || uid<=0 || mask<0 || mask>511 || transition) return Plugin_Handled;
    int c=GetClientOfUserId(uid);
    if(!Survivor(c) || IsFakeClient(c) || !IsPlayerAlive(c) || !CheckpointBagFrozen(c)) return Plugin_Handled;
    checkpointBagFrozenUid[c]=0;
    Reset(c);
    char u[40],a[48];BagKeys(c,u,sizeof(u),a,sizeof(a));
    incoming.Remove(u); if(a[0]) incoming.Remove(a);
    g_BagMask[c]=mask;
    Sync(c);
    return Plugin_Handled;
}

native int CoopCheckpointIdentityReady(int client);
int checkpointStockUid[MAXPLAYERS+1], checkpointSpawnUid[MAXPLAYERS+1], checkpointOpeningDoneUid[MAXPLAYERS+1], checkpointDirtyUid[MAXPLAYERS+1];
public void CheckpointBagTransitioned(Event e,const char[] n,bool quiet){
    int uid=e.GetInt("userid"),c=GetClientOfUserId(uid);
    if(Survivor(c)) checkpointStockUid[c]=uid;
}
void CheckpointBagMapReset(){
    for(int c=1;c<=MaxClients;c++){
        checkpointStockUid[c]=0;checkpointSpawnUid[c]=0;checkpointOpeningDoneUid[c]=0;checkpointDirtyUid[c]=0;
    }
}
void CheckpointBeforeCmd(int c,int buttons){
    if(!Survivor(c) || !IsPlayerAlive(c) || transition) return;
    int uid=GetClientUserId(c);
    if(checkpointOpeningDoneUid[c]==uid) return;
    if(GetFeatureStatus(FeatureType_Native,"CoopCheckpointIdentityReady")!=FeatureStatus_Available
        || GetFeatureStatus(FeatureType_Native,"L4D2_GetVScriptOutput")!=FeatureStatus_Available) return;
    int ready=CoopCheckpointIdentityReady(c);
    char expr[260],out[8];
    int mask=g_BagMask[c],extra;
    if(!IsFakeClient(c)){
        char session[40],account[48];BagKeys(c,session,sizeof(session),account,sizeof(account));
        if((account[0] && incoming.GetValue(account,extra)) || incoming.GetValue(session,extra)) mask |= extra;
    }
    for(int k=0;k<3;k++){
        int bit=ItemBit(GetPlayerWeaponSlot(c,k+2));
        if(bit>=0) mask |= 1<<bit;
    }
    FormatEx(expr,sizeof(expr),"(\"coop_cp_runtime\" in getroottable()) ? ::coop_cp_runtime.openingInput(%d,%d,%d,%d,%d) : 0",
        uid, checkpointSpawnUid[c]==uid ? ready : 0, checkpointStockUid[c]==uid ? 1 : 0, mask, checkpointDirtyUid[c]==uid ? 1 : 0);
    if(L4D2_GetVScriptOutput(expr,out,sizeof(out)) && StringToInt(out)>0){
        checkpointOpeningDoneUid[c]=uid;
    } else if(buttons & (IN_ATTACK|IN_ATTACK2|IN_USE)){
        checkpointDirtyUid[c]=uid;
    }
}