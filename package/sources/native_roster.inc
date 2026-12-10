static constexpr int CardCount=7, PartCount=36, PartStride=42, NativeZ=21000;
struct Parts {
    VPANEL slots[CardCount][PartCount]={};
    int found=0;
    bool suppressDuplicates=false, b4b=false;
    static const char* CardName(const char* name,bool b4b){
        const char* prefix=b4b?"CoopB4BCard":"CoopNative";
        size_t len=strlen(prefix);
        return name && !strncmp(name,prefix,len)?name+len:nullptr;
    }
    static bool B4BActive(VPANEL root){
        return FindNamed(FindNamed(root,"CHudVote",5),"CoopB4BStyle",1)!=0;
    }
    void Scan(VPANEL panel,int depth=0){
        if(!panel || depth>12)return;
        const char* name=panels->GetName(panel);
        if(const char* p=CardName(name,b4b)){
            if(*p>='0' && *p<='6' && !strncmp(p+1,"Part",4)){
                const int card=*p-'0';p+=5;int part;
                if(ReadInt(p,0,PartCount-1,0,part)){
                    auto& out=slots[card][part];
                    if(!out){out=panel;found++;}
                    else if(out!=panel && suppressDuplicates)panels->SetVisible(panel,false);
                }
            }
            return;
        }
        for(int i=0;i<panels->GetChildCount(panel);i++)Scan(panels->GetChild(panel,i),depth+1);
    }
    void Collect(VPANEL viewport,VPANEL root){
        if(!viewport)return;
        b4b=B4BActive(root);
        // First locate the actual mounted controls. A second split viewport
        // has its own idle copy of the vote resource with identical names.
        for(int n=0;n<panels->GetChildCount(viewport);n++){
            VPANEL p=panels->GetChild(viewport,n);const char* name=panels->GetName(p);
            if(CardName(name,b4b))Scan(p);
        }
        // Vote HUD can belong to a sibling viewport in the retail client.
        // Keep all mounted matches authoritative while locating unused donors.
        if(found<CardCount*PartCount)Scan(root);
    }
    static void HideEveryCopy(VPANEL panel,int depth=0){
        if(!panel || depth>12)return;
        const char* name=panels->GetName(panel);
        if(CardName(name,false) || CardName(name,true)){panels->SetVisible(panel,false);return;}
        for(int i=0;i<panels->GetChildCount(panel);i++)HideEveryCopy(panels->GetChild(panel,i),depth+1);
    }
    static void VisibleLabels(VPANEL panel,int (&counts)[CardCount],int depth=0){
        if(!panel || depth>12)return;
        const char* name=panels->GetName(panel);
        const char* card=CardName(name,false);if(!card)card=CardName(name,true);
        if(card && card[0]>='0' && card[0]<='6' && !strcmp(card+1,"Part9")){
            if(panels->IsVisible(panel))counts[card[0]-'0']++;
            return;
        }
        for(int i=0;i<panels->GetChildCount(panel);i++)VisibleLabels(panels->GetChild(panel,i),counts,depth+1);
    }
};
struct Box {int x,y,w,h;};
static Box Bounds(VPANEL panel){
    Box box={};if(panel){panels->GetPos(panel,box.x,box.y);panels->GetSize(panel,box.w,box.h);}return box;
}
static std::wstring TextOf(VPANEL p){
    if(!p)return {};
    KeyValues* kv=new KeyValues("GetText");
    std::wstring text;if(panels->RequestInfo(p,kv))text=kv->GetWString("text",L"");
    kv->deleteThis();return text;
}
static std::wstring NameOf(const player_info_t& info){
    wchar_t out[128]={};
    MultiByteToWideChar(CP_UTF8,0,info.name,-1,out,128);
    return out;
}

class NativeRoster {
    bool mounted=false,b4bLayout=false;
    VPANEL numberHandles[7]={};
    int numberValues[7]={};
    std::wstring localized[8],labelText[7];
    VPANEL labelHandles[7]={};
    int cardIds[7]={},nativeIds[4]={},lastLookup[4]={};
    static constexpr int Offscreen=-24000;
    struct Original {
        VPANEL slot=0;
        int x=0,y=0,appliedX=0,appliedY=0;
    } original[4];
    static bool EqualText(const std::wstring& a,const std::wstring& b){ return !a.empty() && !_wcsicmp(a.c_str(),b.c_str()); }
    void LocalizeNames(VPANEL label){
        if(!localized[0].empty())return;
        const char* keys[]={"Gambler","Producer","Coach","Mechanic","NamVet","TeenGirl","Biker","Manager"};
        for(int i=0;i<8;i++){
            char token[48];sprintf_s(token,"#L4D360UI_%s",keys[i]);
            auto* kv=new KeyValues("SetText","text",token);
            panels->SendMessage(label,kv,0);kv->deleteThis();
            localized[i]=TextOf(label);
        }
    }
    static void Restore(Original& o,VPANEL slot){
        if(o.slot==slot && slot){
            int x,y;panels->GetPos(slot,x,y);
            if(x==o.appliedX && y==o.appliedY)panels->SetPos(slot,o.x,o.y);
        }
        o={};
    }
    static VPANEL StockSeat(VPANEL stock,int i){
        char field[20];sprintf_s(field,"TeamPlayer%d",i+1);return FindNamed(stock,field,1);
    }
    Box BaseSeat(int idx,VPANEL slot){
        auto& o=original[idx];Box b=Bounds(slot);
        if(o.slot==slot && slot && b.x==o.appliedX && b.y==o.appliedY){b.x=o.x;b.y=o.y;}
        else o={};
        return b;
    }
    void Position(int idx,VPANEL slot,Box base,int x,int y){
        if(!slot)return;
        Box current=Bounds(slot);if(current.x==x && current.y==y)return;
        original[idx]={slot,base.x,base.y,x,y};
        panels->SetPos(slot,x,y);
    }
    void NameLabel(VPANEL label,int card,const std::wstring& value){
        if(labelHandles[card]==label && labelText[card]==value)return;
        auto* kv=new KeyValues("SetText");kv->SetWString("text",value.c_str());
        panels->SendMessage(label,kv,0);kv->deleteThis();
        labelHandles[card]=label;labelText[card]=value;
    }
    static void Place(VPANEL p,VPANEL parent,Box b,int x,int y){
        if(panels->GetParent(p)!=parent)panels->SetParent(p,parent);
        panels->SetPos(p,x+b.x,y+b.y);panels->SetSize(p,b.w,b.h);panels->SetVisible(p,b.w>0 && b.h>0);
    }
    static Box Scaled(Box b,int height){
        auto scale=[height](int x){return MulDiv(x,height,480);};
        return {scale(b.x),scale(b.y),scale(b.w),scale(b.h)};
    }
    static Box Shape(VPANEL tmpl,const char* name,Box fallback,int h){
        VPANEL p=FindNamed(tmpl,name,1);
        return p?Bounds(p):Scaled(fallback,h);
    }
    void Draw(Parts& parts,VPANEL parent,VPANEL normal,VPANEL incap,int i,const Member& m,
        const std::wstring& name,int x,int y,int h){
        auto* p=parts.slots[i]; bool shown[PartCount]={};
        auto put=[&](int k,Box box){
            int layer=(k==0 || (k>=18 && k<=25))?0:k==10?1:(k==17?4:k==9?3:2);
            int order=NativeZ+layer*512+i*PartStride+k;
            if(panels->GetZPos(p[k])!=order)panels->SetZPos(p[k],order);
            shown[k]=true;Place(p[k],parent,box,x,y);
        };
        const bool down=m.state==1;
        const int maxhp=down?300:100;
        Box bg=down?Shape(incap,"BackgroundImage",{-2,2,160,80},h):Shape(normal,"BackgroundImage",{-3,9,143,70},h);
        Box bar=down?Shape(incap,"Health",{11,42,121,12},h):Shape(normal,"Health",{40,40,94,12},h);
        Box label=down?Shape(incap,"Name",{11,56,122,12},h):Shape(normal,"Name",{13,55,120,12},h);
        if(down)put(18+m.character,bg);
        else{put(0,bg);put(1+m.character,Shape(normal,"Head",{3,16,35,35},h));}
        NameLabel(p[9],i,name);put(9,label);
        put(10,bar);
        if(m.state!=2){
            Box solid=bar;solid.w=bar.w*(std::min)(m.health,maxhp)/maxhp;
            int total=(std::min)(100,m.health+m.temp);
            int color=total>=40?0:total>=25?1:2;
            if(solid.w)put(down?35:11+color,solid);
            if(!down && m.temp){Box temporary=bar;temporary.x+=solid.w;temporary.w=bar.w*total/maxhp-solid.w;if(temporary.w>0)put(14+color,temporary);}
            if(!down){
                static constexpr int itemPart[]={0,26,27,28,29,30,
#ifdef COOP_MULTI_HUD
                    32,31,34,33
#else
                    31,32,33,34
#endif
                };
                if(m.throwable)put(itemPart[m.throwable],Shape(normal,"IconForSlot_Grenade",{84,23,14,14},h));
                if(m.medical)put(itemPart[m.medical],Shape(normal,"IconForSlot_First_Aid",{98,23,14,14},h));
                if(m.pills)put(itemPart[m.pills],Shape(normal,"IconForSlot_Pills",{112,23,14,14},h));
            }
        } else put(17,Shape(normal,"Dead",{0,16,256,128},h));
        for(int k=0;k<PartCount;k++)if(!shown[k])panels->SetVisible(p[k],false);
    }
    void DrawB4B(Parts& parts,VPANEL parent,int card,const Member& m,const std::wstring& name,int x,int y,int height){
        auto* p=parts.slots[card];
        bool shown[PartCount]={};
        auto place=[&](int part,int layer,Box box){
            int order=NativeZ+layer*512+card*PartStride+part;
            if(panels->GetZPos(p[part])!=order)panels->SetZPos(p[part],order);
            shown[part]=true;
            Place(p[part],parent,Scaled(box,height),x,y);
        };
        bool down=m.state==1;
        place(down?18:0,0,{0,24,251,54});
        if(m.state==2){
            place(17,4,{58,25,80,40});
        }else{
            place(1+m.character,1,down?Box{11,28,29,29}:Box{12,30,29,29});
            if(down)place(19,3,{11,28,29,29});
            int maximum=down?300:100;
            int total=down?m.health:m.health+m.temp;
            int solid=(std::min)(maximum,m.health)*89/maximum;
            int filled=(std::min)(maximum,total)*89/maximum;
            int color=total>=40?0:total>=25?1:2;
            place(down?25:10,1,{45,49,89,5});
            if(solid>0)place(down?35:11+color,2,{45,44,solid,15});
            if(!down && filled>solid)place(14+color,2,{45+solid,44,filled-solid,15});
            place(down?23:22,3,{45,46,89,12});
            if(numberHandles[card]!=p[20] || numberValues[card]!=total){
                wchar_t value[12];_snwprintf_s(value,_countof(value),_TRUNCATE,L"%d",total);
                auto* kv=new KeyValues("SetText");kv->SetWString("text",value);
                panels->SendMessage(p[20],kv,0);kv->deleteThis();
                numberHandles[card]=p[20];numberValues[card]=total;
            }
            place(20,4,{down?111:110,25,20,10});
            int kitX=102;
#ifdef COOP_MULTI_HUD
            if(m.mask>=0) kitX=126-(total>=100?3:total>=10?2:1)*6-9;
#endif
            place(21,3,{kitX,25,12,12});
            if(down)place(24,3,{45,25,55,12});
            else if(m.mask<0){
                if(m.throwable)place(25+m.throwable,3,{45,25,10,10});
                if(m.medical)place(25+m.medical,3,{56,25,10,10});
                if(m.pills)place(25+m.pills,3,{67,25,10,10});
            }
        }
#ifdef COOP_MULTI_HUD
        if(m.mask>=0){
            int count=0;
            for(int b=0;b<9;b++)if(m.mask&(1<<b)){
                place(26+b,3,{12+(27*count+1)/2,62,11,11});count++;
            }
            Multi::CardRow(card,parent,x,y,height,count);
        }
#endif
        NameLabel(p[9],card,name);
        // Native B4B's dead graphic covers the usual name area.
        if(m.state!=2)place(9,3,{45,35,96,12});
        for(int i=0;i<PartCount;i++)if(!shown[i])panels->SetVisible(p[i],false);
    }

public:
    bool HasLayout()const{return mounted;}
    void Hide(){
        AnchorPersonal(false);
        if(!mounted || !view || !panels)return;
        auto root=view->GetPanel(PANEL_CLIENTDLL);if(!root)return;
        auto stock=FindStock(root,0);for(int i=0;i<4;i++)Restore(original[i],StockSeat(stock,i));
        Parts::HideEveryCopy(root);
        mounted=false;memset(numberHandles,0,sizeof(numberHandles));memset(labelHandles,0,sizeof(labelHandles));memset(cardIds,0,sizeof(cardIds));
        memset(nativeIds,0,sizeof(nativeIds));
        memset(lastLookup,0,sizeof(lastLookup));
    }
    void Refresh(){
        if(!engine->IsInGame()||used<2||local!=engine->GetLocalPlayer()||Plat_FloatTime()>=expires){Hide();return;}
        auto root=view->GetPanel(PANEL_CLIENTDLL);auto stock=FindStock(root,0);
        if(!stock)return;
        auto parent=panels->GetParent(stock);if(!parent)return;
        Parts parts;parts.suppressDuplicates=true;parts.Collect(parent,root);if(parts.found!=PartCount*CardCount)return;
        if(mounted && parts.b4b!=b4bLayout)Hide();
        mounted=true;b4bLayout=parts.b4b;AnchorPersonal(used>4 && !b4bLayout);LocalizeNames(parts.slots[6][9]);
        int w,h;panels->GetSize(parent,w,h);
        bool draw=panels->IsVisible(stock) && (!drawHud||drawHud->GetBool()) && (!hideHud||!(hideHud->GetInt()&12));
        VPANEL slots[4]={},normal=0,incap=0;
        auto origin=Bounds(stock);Box seats[4]={},base[4]={};
        for(int j=0;j<4;j++){
            slots[j]=StockSeat(stock,j);seats[j]=base[j]=BaseSeat(j,slots[j]);
            if(!slots[j] && b4bLayout){
                const int y[]={158,121,83,45};
                seats[j]=Scaled({0,y[j],145,180},h);
            }
            if(slots[j]){
                if(FindNamed(slots[j],"Head",1))normal=slots[j];else incap=slots[j];
            }
        }
        // A personal HUD may supply four naturally vertical TeammatePanels.
        // Give the same original widgets a horizontal row while expanded and
        // restore their actual per-HUD positions as soon as the group shrinks.
        bool vertical=!b4bLayout && used>4 && abs(base[1].y-base[0].y)>abs(base[1].x-base[0].x);
        if(vertical){
            int edge=(std::max)(4,h/80),pitch=MulDiv(138,h,480);
            int bottom=h-MulDiv(75,h,480);
            for(int j=0;j<4;j++){seats[j].x=edge+j*pitch-origin.x;seats[j].y=bottom-origin.y;}
        }
        player_info_t info[8]={};std::wstring names[8];
        for(int i=0;i<used;i++){
            engine->GetPlayerInfo(roster[i].entity,&info[i]);info[i].name[sizeof(info[i].name)-1]=0;
            names[i]=NameOf(info[i]);
        }
        int match[4]={-1,-1,-1,-1};bool represented[8]={};
        for(int j=0;j<4;j++){
            if(!slots[j] || !panels->IsVisible(slots[j]))continue;
            auto text=TextOf(FindNamed(slots[j],"Name",1));int best=-1,score=0;
            for(int i=0;i<used;i++){
                if(roster[i].entity==local || represented[i])continue;
                auto& m=roster[i];
                int s=EqualText(text,names[i])?100:info[i].fakeplayer&&EqualText(text,localized[m.character])?95:0;
                if(s && lastLookup[j]==m.entity)++s;
                if(s>score){best=i;score=s;}
            }
            if(best>=0){match[j]=best;represented[best]=true;lastLookup[j]=roster[best].entity;}
        }
        bool multiLayout=false;
#ifdef COOP_MULTI_HUD
        multiLayout=b4bLayout && roster[0].mask>=0;
#endif
        if(multiLayout && match[3]>=0){represented[match[3]]=false;match[3]=-1;}
        if(match[3]>=0){
            represented[match[3]]=false;
            int first=0;while(first<used && (represented[first] || roster[first].entity==local))++first;
            if(first==match[3])represented[first]=true;
            else match[3]=-1;
        }
        for(int j=0;j<7;j++){cardIds[j]=0;if(j<4)nativeIds[j]=0;}
        int backfill=0;
        auto bg=Shape(vertical?0:normal,"BackgroundImage",{-3,9,143,70},h);
        for(int j=0;j<7;j++){
            int idx=(j<4)?match[j]:-1;
            if(!multiLayout && j<4 && idx>=0 && !(l4d1Map && roster[idx].character<4)){
                if(vertical)Position(j,slots[j],base[j],seats[j].x,seats[j].y);
                else Restore(original[j],slots[j]);
                cardIds[j]=nativeIds[j]=roster[idx].entity;
            }
            else{
                if(idx<0){
                    while(backfill<used && (represented[backfill] || roster[backfill].entity==local))backfill++;
                    if(backfill<used){idx=backfill++;represented[idx]=true;}
                }
                if(idx>=0)cardIds[j]=roster[idx].entity;
                if(j<4 && slots[j] && panels->IsVisible(slots[j]) && draw)Position(j,slots[j],base[j],Offscreen,seats[j].y);
            }
            if(idx<0 || !draw || (j<4 && nativeIds[j])){
#ifdef COOP_MULTI_HUD
                if(multiLayout)Multi::CardRow(j,parent,0,0,h,0);
#endif
                for(auto p:parts.slots[j])panels->SetVisible(p,false);
                continue;
            }
            int col=j%4;
            int x=origin.x+seats[col].x, y=origin.y+seats[col].y;
            if(b4bLayout){
                if(multiLayout){
                    const int rows[]={324,276,228,180,324,276,228};
                    x=origin.x+base[0].x+(j>=4?MulDiv(147,h,480):0);
                    y=MulDiv(rows[j],h,480);
                }else if(j>=4)x+=seats[col].w;
                DrawB4B(parts,parent,j,roster[idx],names[idx],x,y,h);
                continue;
            }
            y-=(j/4)*(bg.h+(std::max)(2,h/140));
            Draw(parts,parent,vertical?0:normal,vertical?0:incap,j,roster[idx],names[idx],x,y,h);
        }
        ++rendered;
    }
    void Stats(){
        auto root=view->GetPanel(PANEL_CLIENTDLL);auto stock=FindStock(root,0);Parts parts;
        if(stock)parts.Collect(panels->GetParent(stock),root);
        Msg("[coop_native] controls=%d native=%d,%d,%d,%d seats=%d,%d,%d,%d|%d,%d,%d stock=%d active=%d\n",parts.found,
            nativeIds[0],nativeIds[1],nativeIds[2],nativeIds[3],cardIds[0],cardIds[1],cardIds[2],cardIds[3],
            cardIds[4],cardIds[5],cardIds[6],stock?int(panels->IsVisible(stock)):0,int(mounted));
        if(stock){
            auto self=Bounds(VisibleLocal(root,5));
            Msg("[coop_native] style=%s selfXY=%d,%d\n",parts.b4b?"b4b":"stock",self.x,self.y);
        }
        int labels[CardCount]={};Parts::VisibleLabels(root,labels);
        Msg("[coop_native] visible extra name controls=%d,%d,%d,%d|%d,%d,%d\n",labels[0],labels[1],labels[2],labels[3],labels[4],labels[5],labels[6]);
    }
};
