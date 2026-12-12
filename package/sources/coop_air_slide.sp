#pragma semicolon 1
#pragma newdecls required
#include <sourcemod>
#include <left4dhooks>

public Plugin myinfo = {name="Co-op air slide",author="Local",description="Airborne direction with stock ground slide, charges, kick and camera",version="1.1"};
Handle installTimer, chargeTimer;
int lastCharge[MAXPLAYERS+1], lastDenied[MAXPLAYERS+1];
float nextSync[MAXPLAYERS+1];

// Compile just the three named functions from the mounted slide script. The rest of
// the author's drag/kick state machine stays byte-for-byte the current mounted version.
void AppendLine(const char[] text) {
    char quoted[900], code[1000];
    strcopy(quoted,sizeof(quoted),text);
    ReplaceString(quoted,sizeof(quoted),"\"","\"\"");
    FormatEx(code,sizeof(code),"::Slide._airPatch.src+=@\"%s\"+\"\\n\";",quoted);
    L4D2_ExecVScriptCode(code);
}
bool CompileFunctions() {
    File file=OpenFile("scripts/vscripts/slide.nut","r",true,"GAME");
    if(file==null) return false;
    char line[700], name[16], code[180];
    int matched, completed;
    while(file.ReadLine(line,sizeof(line))) {
        bool header=name[0]==0;
        if(header) {
            if(StrContains(line,"    function useSlide(")==0) strcopy(name,sizeof(name),"useSlide");
            else if(StrContains(line,"    function perform(")==0) strcopy(name,sizeof(name),"perform");
            else if(StrContains(line,"    function dragLoop(")==0) strcopy(name,sizeof(name),"dragLoop");
            else continue;
            FormatEx(code,sizeof(code),"function %s(",name);
            ReplaceString(line,sizeof(line),code,"return function(");
            strcopy(code,sizeof(code),"::Slide._airPatch.src=\"\";");
            L4D2_ExecVScriptCode(code);
        }
        bool end=StrContains(line,"    }")==0;
        if (StrEqual(name,"useSlide")) {
            if (end) {
                L4D2_ExecVScriptCode("::Slide._airPatch.useSlide<-compilestring(::Slide._airPatch.src)();");
                completed|=1; name[0]=0;
            } else if (header) {
                AppendLine("return function(player, now, held) {");
                AppendLine("local id=player.GetPlayerUserId();");
                AppendLine("if(!(id in fatigue)||!(\"charges\" in fatigue[id])) fatigue[id]<-{charges=3,next=0.0,down=false,needRelease=false,denied=0};");
                AppendLine("local s=fatigue[id],pressed=held&&!s.down; s.down=held;");
                AppendLine("while(s.charges<3&&now>=s.next){s.charges++;s.next=s.charges<3?s.next+6.0:0.0;}");
                AppendLine("if(!held){s.needRelease=false;return;}");
                AppendLine("if(!isOk(player)||NetProps.GetPropInt(player,\"movetype\")==9) return;");
                AppendLine("if(s.charges==0){s.needRelease=true;if(pressed)s.denied++;return;}");
                AppendLine("if(s.needRelease||(player in statesCooldown&&now<statesCooldown[player])) return;");
                AppendLine("if((NetProps.GetPropInt(player,\"m_fFlags\")&1)&&player.GetVelocity().LengthSqr()<cfg.speedActivateSqr)return;");
                AppendLine("statesCooldown[player]<-now+cfg.cooldown+cfg.duration;");
                AppendLine("perform(player);if(s.charges==3)s.next=now+6.0;s.charges--;}");
            } else {
                // Verify the two stock guards in the body being replaced, never the rewritten header.
                TrimString(line);
                if(StrEqual(line,"if (player.GetVelocity().LengthSqr() < cfg.speedActivateSqr || !isOk(player)) return;")) matched|=1;
                if(StrEqual(line,"if (!(NetProps.GetPropInt(player, \"m_fFlags\") & 1)) return;")) matched|=2;
            }
            continue;
        }
        TrimString(line);
        if(StrEqual(name,"perform") && StrContains(line,"local vel = player.GetVelocity(); vel.z = 0")==0) {
            AppendLine("local vel=player.GetVelocity(),ground=(NetProps.GetPropInt(player,\"m_fFlags\")&1)!=0;");
            matched|=4;continue;
        }
        if(StrEqual(name,"perform") && StrContains(line,"player.SetVelocity(vel * 100)")==0) {
            AppendLine("if(ground){vel.z=0;player.SetVelocity(vel*100);}else{");
            AppendLine("local yaw=player.EyeAngles().y*0.01745329252,f=Vector(cos(yaw),sin(yaw),0),r=Vector(f.y,-f.x,0);");
            AppendLine("local b=player.GetButtonMask(), dir=f*(((b&8)?1:0)-((b&16)?1:0))+r*(((b&1024)?1:0)-((b&512)?1:0));");
            AppendLine("local horizontal=Vector(vel.x,vel.y,0), speed=horizontal.Length();");
            AppendLine("if(dir.LengthSqr()<0.01) dir=(speed>0.1)?horizontal:f;dir.Norm();");
            AppendLine("local target=220.0*cfg.speedScale;if(speed>target)target=speed;player.SetVelocity(Vector(dir.x*target,dir.y*target,vel.z));}");
            matched|=8;continue;
        }
        if(StrEqual(name,"dragLoop") && StrContains(line,"local particle = SpawnEntityFromTable(")==0){AppendLine("if (isGround) {");matched|=16;}
        AppendLine(line);
        if(StrEqual(name,"dragLoop") && StrContains(line,"DoEntFire(\"!self\", \"Kill\", \"\", 1, null, particle)")==0){AppendLine("}");matched|=32;}
        if(end) {
            FormatEx(code,sizeof(code),"::Slide._airPatch.%s<-compilestring(::Slide._airPatch.src)();",name);
            completed|=StrEqual(name,"perform")?2:4;
            L4D2_ExecVScriptCode(code); name[0]=0;
        }
    }
    delete file;
    return !name[0] && completed==7 && matched==63;
}
int attempts;
void Schedule() {
    attempts=0;
    if(installTimer==null) installTimer=CreateTimer(0.4,Install,_,TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
}
public void OnMapEnd(){installTimer=null;chargeTimer=null;}
public void OnPluginStart() {
    HookEvent("round_start",Round,EventHookMode_PostNoCopy);
    HookEvent("round_start_post_nav",Round,EventHookMode_PostNoCopy);
    Schedule();
}
public void Round(Event event,const char[] name,bool quiet){Schedule();}
public void OnClientPutInServer(int c){lastCharge[c]=-1;lastDenied[c]=0;nextSync[c]=0.0;}
public Action SendCharges(Handle timer) {
    char state[1024], pairs[MAXPLAYERS][16], fields[2][8];
    char read[]="<RETURN>(function(){local a=\"\";if(!(\"Slide\" in getroottable())||!(\"Wabisuke\" in getroottable())||!(\"survivorsHuman\" in ::Wabisuke))return a;foreach(p in ::Wabisuke.survivorsHuman){if(!p||!p.IsValid())continue;local id=p.GetPlayerUserId(),s=(id in ::Slide.fatigue)?::Slide.fatigue[id]:null;a+=id+\":\"+((s&&(\"charges\" in s))?s.charges+4*s.denied:3)+\" \";}return a;})()</RETURN>;";
    if(!L4D2_GetVScriptOutput(read,state,sizeof(state))) return Plugin_Continue;
    int n=ExplodeString(state," ",pairs,sizeof(pairs),sizeof(pairs[]));
    for(int i=0;i<n;i++){
        if(ExplodeString(pairs[i],":",fields,2,sizeof(fields[]))!=2) continue;
        int c=GetClientOfUserId(StringToInt(fields[0])),packed=StringToInt(fields[1]);
        if(!c||!IsClientInGame(c)||IsFakeClient(c)) continue;
        int charges=packed%4,denied=packed/4;
        float now=GetGameTime();
        if(lastCharge[c]!=charges||now>=nextSync[c]){
            ClientCommand(c,"coop_slide_charge %d %d",c,charges);
            lastCharge[c]=charges;nextSync[c]=now+1.0;
        }
        if(denied>lastDenied[c]) ClientCommand(c,"coop_skill_notice %d 7 0 0",c);
        lastDenied[c]=denied;
    }
    return Plugin_Continue;
}
int PatchState() {
    char check[]="<RETURN>(function(){if(!(\"Slide\" in getroottable())||!(\"_coopCamHook\" in ::Slide)||!(\"_coopOrigPerform\" in ::Slide))return 0;if(!(\"_airPatch\" in ::Slide))return 1;local a=::Slide._airPatch;return ((\"ready\" in a)&&a.ready&&::Slide.useSlide==a.useSlide&&::Slide.dragLoop==a.dragLoop&&::Slide._coopOrigPerform==a.perform)?2:1;})()</RETURN>;", state[8];
    return L4D2_GetVScriptOutput(check,state,sizeof(state))?StringToInt(state):0;
}
void RestorePatch() {
    char restore[]="if(\"Slide\" in getroottable() && \"_airPatch\" in ::Slide){local a=::Slide._airPatch;::Slide.useSlide=a.oldUse;::Slide.dragLoop=a.oldDrag;::Slide._coopOrigPerform=a.oldPerform;delete ::Slide._airPatch;}";
    L4D2_ExecVScriptCode(restore);
}
public Action Install(Handle timer) {
    int state=PatchState();
    if(!state) return Plugin_Continue;
    if(state!=2) {
        RestorePatch();
        char begin[]="::Slide._airPatch<-{src=\"\",oldUse=::Slide.useSlide,oldDrag=::Slide.dragLoop,oldPerform=::Slide._coopOrigPerform};";
        char apply[]="local a=::Slide._airPatch;if((\"useSlide\" in a)&&(\"dragLoop\" in a)&&(\"perform\" in a)){::Slide.useSlide=a.useSlide;::Slide.dragLoop=a.dragLoop;::Slide._coopOrigPerform=a.perform;delete a.src;a.ready<-true;}";
        if(!L4D2_ExecVScriptCode(begin)||!CompileFunctions()||!L4D2_ExecVScriptCode(apply)||PatchState()!=2) {
            RestorePatch();
            if(++attempts<3) return Plugin_Continue;
            installTimer=null;
            LogError("Slide patch failed validation after 3 attempts; restored original functions.");
            return Plugin_Stop;
        }
        LogMessage("Slide charge patch active: all six guards and three functions verified.");
    }
    installTimer=null;
    if(chargeTimer==null) {
        for(int c=1;c<=MaxClients;c++){lastCharge[c]=-1;lastDenied[c]=0;nextSync[c]=0.0;}
        chargeTimer=CreateTimer(0.125,SendCharges,_,TIMER_REPEAT|TIMER_FLAG_NO_MAPCHANGE);
    }
    return Plugin_Stop;
}
public void OnPluginEnd() {
    if(IsServerProcessing()) RestorePatch();
}
