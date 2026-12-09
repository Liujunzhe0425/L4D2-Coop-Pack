#include <sourcemod>
#include <sdktools_sound>
public Plugin myinfo = {
 name = "Private co-op hit sounds", author = "Local",
 description = "Delivers each damage cue only to its survivor", version = "1.0"
};
bool available[4];
static const char samples[4][] = {
 "ads_hitmarker/hit.wav", "ads_hitmarker/hit_head.wav",
 "ads_hitmarker/kill.wav", "ads_hitmarker/headshot.wav"
};
public void OnPluginStart() {
    CreateConVar("coop_hit_sound_service","1","Localized hit sound support",FCVAR_DONTRECORD);
    RegServerCmd("coop_play_hit_sfx",PlayHit);
}
public void OnMapStart() {
    for(int i=0;i<sizeof(samples);i++) {
        char path[128];Format(path,sizeof(path),"sound/%s",samples[i]);
        available[i]=FileExists(path,true) && PrecacheSound(samples[i],true);
    }
}
public Action PlayHit(int argc) {
    if(argc!=2) return Plugin_Handled;
    char arg[12];
    GetCmdArg(1,arg,sizeof(arg));int client=GetClientOfUserId(StringToInt(arg));
    GetCmdArg(2,arg,sizeof(arg));int cue=StringToInt(arg)-1;
    if(client>0 && IsClientInGame(client) && GetClientTeam(client)==2 &&
       cue>=0 && cue<sizeof(samples) && available[cue])
        EmitSoundToClient(client,samples[cue],SOUND_FROM_PLAYER,SNDCHAN_AUTO,SNDLEVEL_NONE);
    return Plugin_Handled;
}
