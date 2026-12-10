// This is the stock CItemPickupPanel's source, the client-only weapon_pickup
// event from the local HudWeaponSelection. The server's item_pickup event and
// the user's normal equip/deploy never pass through this filter.
namespace PackPickup {
using Notify = void (__thiscall *)(void *, void *);
static Notify *slot;
static Notify original;
static unsigned suppressed;
// Retail Win32 2.2.4.3: vtable entry, function and DT_LocalWeaponData::m_iClip2.
static constexpr uintptr_t EntryRva=0x5d5b18, NotifyRva=0x2ce4e0, Clip2Offset=0x988;
static constexpr int PrivateClipTag=128;
static constexpr unsigned char NotifySignature[]={0x55,0x8b,0xec,0x51,0x56,0x57,0x8b,0x7d,0x08,0x89,0x4d,0xfc,0x8b,0x0d};
static constexpr unsigned char ClipSignature[]={0x6a,0x04,0x68,0x88,0x09,0x00,0x00,0x68};
static void __fastcall Filter(void *hud,void *,void *weapon){
    if(weapon && engine && engine->IsInGame() && active){
        const int client=engine->GetLocalPlayer();
        const int tag=*reinterpret_cast<const int *>(static_cast<const unsigned char *>(weapon)+Clip2Offset);
        if(client>0 && client<=64 && tag==PrivateClipTag+client){
            ++suppressed;return;
        }
    }
    if(original)original(hud,weapon);
}
static bool Hook(){
    if(slot)return true;
    auto module=reinterpret_cast<unsigned char *>(GetModuleHandleW(L"client.dll"));
    if(!module)return false;
    auto dos=reinterpret_cast<const IMAGE_DOS_HEADER *>(module);
    if(dos->e_magic!=IMAGE_DOS_SIGNATURE || dos->e_lfanew<64 || dos->e_lfanew>4096)return false;
    auto nt=reinterpret_cast<const IMAGE_NT_HEADERS32 *>(module+dos->e_lfanew);
    if(nt->Signature!=IMAGE_NT_SIGNATURE || nt->FileHeader.Machine!=IMAGE_FILE_MACHINE_I386 ||
       nt->OptionalHeader.Magic!=IMAGE_NT_OPTIONAL_HDR32_MAGIC || nt->OptionalHeader.SizeOfImage!=0x963000 ||
       memcmp(module+NotifyRva,NotifySignature,sizeof(NotifySignature)) ||
       memcmp(module+0x15a70,ClipSignature,sizeof(ClipSignature)))return false;
    auto candidate=reinterpret_cast<Notify *>(module+EntryRva);
    const auto target=reinterpret_cast<Notify>(module+NotifyRva);
    if(*candidate!=target)return false;
    DWORD mode;
    if(!VirtualProtect(candidate,sizeof(*candidate),PAGE_READWRITE,&mode))return false;
    original=target;
    *candidate=reinterpret_cast<Notify>(&Filter);
    VirtualProtect(candidate,sizeof(*candidate),mode,&mode);
    slot=candidate;return true;
}
static void Unhook(){
    if(!slot)return;
    if(GetModuleHandleW(L"client.dll") && *slot==reinterpret_cast<Notify>(&Filter)){
        DWORD mode;
        if(VirtualProtect(slot,sizeof(*slot),PAGE_READWRITE,&mode)){
            *slot=original;
            VirtualProtect(slot,sizeof(*slot),mode,&mode);
        }
    }
    slot=nullptr;original=nullptr;
}
}
