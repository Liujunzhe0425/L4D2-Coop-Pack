// Opt in only with the server-side co-op plugin. Holding the decision server
// side avoids a local reload prediction on the exact tick a skill starts.
namespace ReloadInput {
static bool active;
static double lease;
static ConCommand *original[2];
static const char* const names[]={"+reload","-reload"};
static void Key(const CCommand &a){
    const int i=a[0][0]=='-'?1:0;
    if(active && engine && engine->IsInGame()){
        engine->ServerCmd(i?"coop_reload_input 0":"coop_reload_input 1",true);
    }
}
static ConCommand start("+reload",Key,"Co-op reload route",FCVAR_UNREGISTERED);
static ConCommand stop("-reload",Key,"Co-op reload route",FCVAR_UNREGISTERED);
static ConCommand *const proxies[]={&start,&stop};
static bool Enable(bool on){
    if(!g_pCVar || active==on)return active;
    if(on){
        for(auto name:names)if(!g_pCVar->FindCommand(name))return false;
        for(int i=0;i<2;i++){
            original[i]=g_pCVar->FindCommand(names[i]);
            g_pCVar->UnregisterConCommand(original[i]);g_pCVar->RegisterConCommand(proxies[i]);
        }
    }else{
        for(int i=0;i<2;i++)if(original[i]){
            g_pCVar->UnregisterConCommand(proxies[i]);g_pCVar->RegisterConCommand(original[i]);original[i]=nullptr;
        }
    }
    active=on;return active;
}
static void Receive(const CCommand &a){
    int client,on=0;
    if(!engine || !engine->IsInGame() || a.ArgC()!=3)return;
    const char *p=a[1];
    if(!ReadInt(p,1,64,0,client)||client!=engine->GetLocalPlayer())return;
    p=a[2];if(!ReadInt(p,0,1,0,on))return;
    bool was=active;
    if(Enable(on!=0)){
        lease=Plat_FloatTime()+6.0;
        if(!was)engine->ServerCmd("coop_reload_input ready",true);
    }
}
static ConCommand route("coop_reload_route",Receive,"Receive co-op reload input capability.",FCVAR_SERVER_CAN_EXECUTE);
static void Check(){
    if(active && (!engine || !engine->IsInGame() || Plat_FloatTime()>=lease))Enable(false);
}
}
