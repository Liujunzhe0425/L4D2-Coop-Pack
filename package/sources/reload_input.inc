// Do not replace native reload commands during normal play. Remote weapon
// prediction must see the same reload press as the authoritative server.
namespace ReloadInput {
static bool active;
static double lease;
static ConCommand *original[2];
static const char* const names[]={"+reload","-reload"};
static void Ignore(const CCommand &) {}
static ConCommand start("+reload",Ignore,"Co-op frenzy reload lock",FCVAR_UNREGISTERED);
static ConCommand stop("-reload",Ignore,"Co-op frenzy reload lock",FCVAR_UNREGISTERED);
static ConCommand *const proxies[]={&start,&stop};

static bool Enable(bool on){
    if(!g_pCVar || active==on)return active;
    if(on){
        for(auto name:names)if(!g_pCVar->FindCommand(name))return false;
        for(int i=0;i<2;i++)original[i]=g_pCVar->FindCommand(names[i]);
        // Release a stock held reload (any bound key) before suppressing new presses.
        CCommand release;
        if(release.Tokenize("-reload"))original[1]->Dispatch(release);
        for(int i=0;i<2;i++){
            g_pCVar->UnregisterConCommand(original[i]);
            g_pCVar->RegisterConCommand(proxies[i]);
        }
    }else{
        for(int i=0;i<2;i++)if(original[i]){
            g_pCVar->UnregisterConCommand(proxies[i]);
            g_pCVar->RegisterConCommand(original[i]);
            original[i]=nullptr;
        }
    }
    active=on;
    return active;
}

static void Receive(const CCommand &a){
    int client,on=0;
    if(!engine || !engine->IsInGame() || a.ArgC()!=3)return;
    const char* field=a[1];
    if(!ReadInt(field,1,64,0,client)||client!=engine->GetLocalPlayer())return;
    field=a[2];
    if(!ReadInt(field,0,1,0,on))return;
    if(Enable(on!=0))lease=Plat_FloatTime()+6.0;
}
static ConCommand route("coop_reload_state",Receive,"Receive the server's co-op frenzy reload lock.",FCVAR_SERVER_CAN_EXECUTE);

static void Check(){
    if(active && (!engine || !engine->IsInGame() || Plat_FloatTime()>=lease))Enable(false);
}
}