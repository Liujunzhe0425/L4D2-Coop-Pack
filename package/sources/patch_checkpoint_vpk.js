const fs = require('fs');
const crypto = require('crypto');
const OLD = 'fdb5fe9c8f86e5c7ca705d2790e464c804bde893bf2d916051397f1480088f9d';
const input = fs.readFileSync(process.argv[2]);
if (crypto.createHash('sha256').update(input).digest('hex') !== OLD || input.readUInt32LE(4)!==1) throw Error('wrong pinned VPK input');
const end = 12 + input.readUInt32LE(8);
const tree = Buffer.from(input.subarray(12,end));
let pos=0;
const take = () => { const stop=tree.indexOf(0,pos); if(stop<0) throw Error('invalid tree');const s=tree.toString('ascii',pos,stop);pos=stop+1;return s; };
const records=[];
for(let e;(e=take());) for(let d;(d=take());) for(let f;(f=take());) {
  if(tree.readUInt16LE(pos+4)!==0 || tree.readUInt16LE(pos+6)!==0x7fff || tree.readUInt16LE(pos+16)!==0xffff) throw Error('unexpected VPK record');
  const offset=tree.readUInt32LE(pos+8), size=tree.readUInt32LE(pos+12);
  records.push({e,d,f,data:input.subarray(end+offset,end+offset+size)});pos+=18;
}
if(pos!==tree.length) throw Error('invalid tree size');
const d='scripts/vscripts/restore_checkpoint';
const old=records.find(r=>r.d===d && r.f==='restore_checkpoint');
const nl=old.data.includes(Buffer.from('\r\r\n')) ? '\r\r\n' : old.data.includes(Buffer.from('\r\n')) ? '\r\n' : '\n';
let src=old.data.toString('latin1').split(nl).join('\n');
function rep(a,b) { if(src.indexOf(a)<0 || src.indexOf(a)!==src.lastIndexOf(a)) throw Error('missing or ambiguous integration anchor '+a);src=src.replace(a,()=>b); }
const once = (a,b) => {if(!src.includes(a)) throw Error('missing integration anchor '+a); src=src.replace(a,()=>b);};
rep('IncludeScript("restore_checkpoint/local_export");','IncludeScript("restore_checkpoint/local_export");\nIncludeScript("restore_checkpoint/coop_checkpoint_runtime");');
rep('if(!::rs_cp.isInitiate){','::raya_timer.AddTimer(1.25, false, ::coop_cp_runtime.capture, {userid = params.userid});\n\t\tif(!::rs_cp.isInitiate){\n\t\t\t::coop_cp_runtime.begin();');
rep('function OnGameEvent_mission_lost(params){', 'function OnGameEvent_mission_lost(params){\n        SaveTable("rs_common", {});\n        SaveTable("rs_survivors", {});');
rep('function tryRestoreCheckpoint()\n\t{','function tryRestoreCheckpoint()\n\t{\n        if (::coop_cp_runtime.committed || ::rs_cp.restoreUntilTime > Time()) return;');
rep('\t\tsurv.SetOrigin(tp_pos);','\t\tif (!::coop_cp_runtime.safeMode) {\n\t\t    surv.SetOrigin(tp_pos);');
rep('NetProps.SetPropFloat(surv, "m_flLaggedMovementValue", 0.0);','NetProps.SetPropFloat(surv, "m_flLaggedMovementValue", 0.0);\n        }');
rep('::rs_cp.leftSafeAreaSeen = true;', '::coop_cp_runtime.seal();\n\t\t::rs_cp.leftSafeAreaSeen = true;');
for (const f of ['OnGameEvent_map_transition','OnGameEvent_finale_win']) rep('function '+f+'(params){','function '+f+'(params){\n\t\t::coop_cp_runtime.clear();');
rep('local applied = ::rs_cp.restoreStockData(data_common, data_surv);','local selected = ::coop_cp_runtime.choose(data_common, data_surv);\n\t\t\tlocal applied = ::rs_cp.restoreStockData(selected[0], selected[1]);');
rep('if((tp_pos - ::rs_cp.initialPos).Length() > 500){', 'if(::coop_cp_runtime.safeMode || (tp_pos - ::rs_cp.initialPos).Length() > 500){');
rep('if((tp_pos - ::rs_cp.initialPos).Length() <= 500)', 'if(!::coop_cp_runtime.safeMode && (tp_pos - ::rs_cp.initialPos).Length() <= 500)');
rep('if(::rs_cp.announce_Restore && !::rs_cp.isRestoreOFF)\n\t\t\t\t::rs_cp_print.printLang("restart_checkpoint");','// The committed restore emits the single chapter notice.');
const first=src.indexOf('\t\t\t\t\tlocal row = {};',src.indexOf('function saveSurvivorsDataTimerSet'));
const last=src.indexOf('\t\t\t\t\tlist.append(row);',first);
if(first<0 || last<0) throw Error('row anchor');
src=src.slice(0,first)+'\t\t\t\t\tlocal row = ::coop_cp_runtime.row(surv, uid);\n'+src.slice(last);
rep('local row = ::rs_cp.findRestoreRowForSurvivor(surv, scopeUID);','local row = ::coop_cp_runtime.lookup(surv, scopeUID);');
rep('::rs_cp.RestorePlayerAllInventory(surv, row.invdata);',`if ("coop_dead" in row) {
                local dead = row.coop_dead;
                local inv = dead ? {slot1 = {classname = "weapon_pistol", clip = 15, is_dual = 0}} : row.invdata;
                ::rs_cp.RestorePlayerAllInventory(surv, inv, row);
            }
            else {
                ::rs_cp.RestorePlayerAllInventory(surv, row.invdata);
            }`);
rep('if(::rs_cp.restoreHP)\n\t\t\t\t::raya_timer.AddTimer(0.2, false, ::rs_cp.setHPTimer, {surv = surv, row = row});', 'if(!("coop_dead" in row) && ::rs_cp.restoreHP)\n\t\t\t\t::raya_timer.AddTimer(0.2, false, ::rs_cp.setHPTimer, {surv = surv, row = row});');
rep('function RestorePlayerAllInventory(player, savedData)\n\t{', `function RestorePlayerAllInventory(player, savedData, coopRow = null)
    {
        local job = {player = player, savedData = savedData, coopRow = coopRow, stamp = ::rs_cp.restoreStamp};
        if (coopRow != null && !IsPlayerABot(player)) {
            SendToServerConsole(format("coop_checkpoint_freeze_bag %d", player.GetPlayerUserId()));
            ::raya_timer.AddTimer(0.075, false, ::rs_cp.CoopRemoveInventory, job);
        } else {
            ::rs_cp.CoopRemoveInventory(job);
        }
    }
    function CoopRemoveInventory(job)
    {
        local player = job.player;
        if (player == null || !player.IsValid() || !player.IsSurvivor() || player.IsDead() || job.stamp != ::rs_cp.restoreStamp) return;`);
rep('{player = player, savedData = savedData} );','job);');
rep('local savedData = params.savedData;','local savedData = params.savedData;\n        local coopRow = params.coopRow;\n        if (player == null || !player.IsValid() || !player.IsSurvivor() || player.IsDead() || params.stamp != ::rs_cp.restoreStamp) return;');
for (const field of ['giveWepapon_AtLeast','giveAmmo == 0']) {
  const prefix='if(::rs_cp.'+field;
  if(field==='giveAmmo == 0') rep(prefix+')','if(coopRow != null || ::rs_cp.giveAmmo == 0)');
  else once(prefix+' > 0){','if(coopRow == null && ::rs_cp.'+field+' > 0){');
}
for(const extra of ['giveMedkit','giveTempHealItem','giveThrowable']){
  const re=new RegExp('if\\(::rs_cp\\.'+extra+'[^\\n]*\\)','g');
  if(!re.test(src)) throw Error('extra item condition missing: '+extra);
  src=src.replace(re,m=>m.replace('if(','if(coopRow == null && '));
}
rep('\n\t}\n\t\n\tfunction getMaxAmmo(weapon, AmmoType)',`
        if (coopRow != null) {
            if (coopRow.coop_dead) {
                local hp = Convars.GetFloat("survivor_respawn_health");
                if (hp != null && hp > 0) player.SetHealth(hp.tointeger());
                player.SetHealthBuffer(0.0);
            } else {
                player.SetHealth(coopRow.HP);
                player.SetHealthBuffer(coopRow.HP_buff);
                if (coopRow.coop_incap)
                    NetProps.SetPropInt(player, "m_isIncapacitated", 1);
            }
            if (!IsPlayerABot(player))
                SendToServerConsole(format("coop_checkpoint_apply_bag %d %d", player.GetPlayerUserId(), coopRow.coop_bag == null ? 0 : coopRow.coop_bag));
        }
        ::coop_cp_runtime.commit(params.stamp);
\t}
\t
\tfunction getMaxAmmo(weapon, AmmoType)`);
old.data=Buffer.from(src.split('\n').join(nl),'latin1');
for(const f of ['coop_checkpoint_runtime','coop_checkpoint_policy']) records.push({e:'nut',d,f,data:fs.readFileSync('package/sources/'+f+'.nut')});
function crc(b){let crc=-1;for(const x of b){crc^=x;for(let i=0;i<8;i++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);}return (crc^-1)>>>0;}
const groups=new Map(), chunks=[], dataChunks=[]; let offset=0;
for (const r of records){if(!groups.has(r.e))groups.set(r.e,new Map());const dirs=groups.get(r.e);if(!dirs.has(r.d))dirs.set(r.d,[]);dirs.get(r.d).push(r);}
const add=s=>chunks.push(Buffer.from(s+'\0','ascii'));
for(const [e,dirs] of groups){add(e);for(const [d,rs] of dirs){add(d);for(const r of rs){const idx=Buffer.alloc(18);idx.writeUInt32LE(crc(r.data),0);idx.writeUInt16LE(0x7fff,6);idx.writeUInt32LE(offset,8);idx.writeUInt32LE(r.data.length,12);idx.writeUInt16LE(0xffff,16);add(r.f);chunks.push(idx);dataChunks.push(r.data);offset+=r.data.length;}add('');}add('');}add('');
const header=Buffer.from(input.subarray(0,12));header.writeUInt32LE(chunks.reduce((sum,b)=>sum+b.length,0),8);
fs.writeFileSync(process.argv[3],Buffer.concat([header,...chunks,...dataChunks]));
if(process.argv[4]) fs.writeFileSync(process.argv[4],old.data);
