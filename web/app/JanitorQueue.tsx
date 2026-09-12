'use client';
import { useMemo, useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, Eye, ShieldCheck, Trash2, WandSparkles } from 'lucide-react';
import { createClient } from '@supabase/supabase-js';

const API=process.env.NEXT_PUBLIC_API_URL||'http://localhost:8000';
const supabase=createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!,process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!);
async function getAuth(){const{data:{session}}=await supabase.auth.getSession();if(session)return{sessionId:session.user.id,jwt:session.access_token};const{data,error}=await supabase.auth.signInAnonymously();if(error||!data.session)throw new Error(error?.message||'Anonymous sign-in failed.');return{sessionId:data.session.user.id,jwt:data.session.access_token};}
async function request(path:string, options:RequestInit={}) { const{sessionId,jwt}=await getAuth(); const r=await fetch(API+path,{...options,headers:{'X-Session-Id':sessionId,'Authorization':`Bearer ${jwt}`,...(options.headers||{})}}); if(!r.ok){const x=await r.json().catch(()=>({}));throw new Error(typeof x.detail==='string'?x.detail:x.detail?.message||'Request failed.')} return r.json() }
const pretty=(x:string)=>x.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());

export default function JanitorQueue({d,refresh,say,dismissed,setGlobalBusy}:{d:any;refresh:()=>Promise<void>;say:(x:string)=>void;dismissed:Set<string>;setGlobalBusy:(msg:string|null)=>void}) {
 const [clusters,setClusters]=useState<Record<string,any>>(()=>Object.fromEntries(d.issues.filter((i:any)=>i.type==='inconsistent_categories').flatMap((i:any)=>i.evidence).map((c:any)=>[c.id,{...c,selected:true,open:false,variants:c.variants.map((v:any)=>({...v,enabled:true}))}])));
 const [preview,setPreview]=useState<any>(null); const [busy,setBusy]=useState(false);
 const [dismissConfirm,setDismissConfirm]=useState<any>(null);
 const safeFixes=useMemo(()=>{const basics=d.issues.filter((i:any)=>i.fix_plan?.auto_applicable&&i.type!=='inconsistent_categories').map((i:any)=>({issue:i.id,action:i.fix_plan.action,selected:true,parameters:{}})); const category=Object.values(clusters).filter((c:any)=>c.selected).map((c:any)=>({issue:c.id,action:'normalize_categories',selected:true,parameters:{column:c.column,mappings:c.variants.filter((v:any)=>v.enabled).map((v:any)=>({variant:v.value,canonical:c.canonical,enabled:true}))}})).filter((x:any)=>x.parameters.mappings.length);return [...basics,...category]},[d.issues,clusters]);
 const batch=async(mode:'preview'|'apply')=>{setBusy(true);if(mode==='apply')setGlobalBusy('Applying fixes…');try{const result=await request(`/datasets/${d.id}/fixes/batch`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:d.active_version_id,fixes:safeFixes,mode})}); if(mode==='preview'){setPreview(result);say('Review the Fix All preview before confirming.')}else{setPreview(null);await refresh();say('Selected safe fixes applied as a reversible version.')}}catch(e:any){say(e.message)}finally{setBusy(false);if(mode==='apply')setGlobalBusy(null)}};
 const single=async(issue:any, action:string, parameters:any)=>{setBusy(true);setGlobalBusy('Generating preview…');try{const result=await request(`/datasets/${d.id}/operations`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:d.active_version_id,operation:action,parameters,mode:'preview'})});setPreview({...result,single:{issue,action,parameters,base_version_id:result.base_version_id??d.active_version_id}})}catch(e:any){say(e.message)}finally{setBusy(false);setGlobalBusy(null)}};
 const repreview=async(newParams:any)=>{if(!preview?.single)return;setBusy(true);try{const{issue,action,base_version_id}=preview.single;const result=await request(`/datasets/${d.id}/operations`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:base_version_id??d.active_version_id,operation:action,parameters:newParams,mode:'preview'})});setPreview((prev:any)=>({...prev,...result,single:{...prev.single,parameters:newParams,base_version_id:result.base_version_id??base_version_id}}))}catch(e:any){say(e.message)}finally{setBusy(false)}};
 const applySingle=async()=>{if(!preview?.single)return;setBusy(true);setGlobalBusy('Applying fix…');try{const{action,parameters,base_version_id}=preview.single;await request(`/datasets/${d.id}/operations`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:base_version_id??d.active_version_id,operation:action,parameters,mode:'apply'})});setPreview(null);await refresh();say('Fix applied and recorded in history.')}catch(e:any){say(e.message)}finally{setBusy(false);setGlobalBusy(null)}};
 const updateCluster=(id:string, patch:any)=>setClusters(s=>({...s,[id]:{...s[id],...patch}}));
  return <div className="fixqueue"><div className="pagehead"><div><h2>Doctor findings to fix</h2><p className="muted">Every current finding is shown below. Preview changes before they are applied.</p></div><button className="button" disabled={!safeFixes.length||busy} onClick={()=>batch('preview')}><WandSparkles size={15}/> Fix All Automatically ({safeFixes.length})</button></div><div className="notice"><ShieldCheck size={16}/> Fix All includes only duplicate removal, empty-column removal, and the category mappings you selected. Missing values and type changes require review.</div>{['critical','warning','suggestion'].map(level=>{const issues=d.issues.filter((i:any)=>i.severity===level&&!dismissed.has(i.id));return issues.length?<section key={level}><h3 className={`queue-title ${level}`}>{pretty(level)} · {issues.length}</h3>{issues.map((issue:any)=><FixCard key={issue.id} issue={issue} clusters={clusters} updateCluster={updateCluster} single={single} busy={busy} onDismiss={(i:any)=>setDismissConfirm(i)}/>)}</section>:null})}{preview&&<DiffModal preview={preview} busy={busy} close={()=>setPreview(null)} apply={preview.single?applySingle:()=>batch('apply')} repreview={repreview}/>}{dismissConfirm&&<DismissModal issue={dismissConfirm} close={()=>setDismissConfirm(null)} confirm={async ()=>{setBusy(true);setGlobalBusy('Dismissing…');try{await request(`/datasets/${d.id}/operations`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:d.active_version_id,operation:'dismiss_issue',parameters:{issue_id:dismissConfirm.id},mode:'apply'})});setDismissConfirm(null);await refresh();say('Outlier warning dismissed. No data was modified.')}catch(e:any){say(e.message)}finally{setBusy(false);setGlobalBusy(null)}}}/>}</div>
}function FixCard({issue,clusters,updateCluster,single,busy,onDismiss}:any){
  const plan=issue.fix_plan;
  const [column,setColumn]=useState(issue.columns[0]||'');

  // ── Inconsistent Categories ──────────────────────────────────────────────
  if(issue.type==='inconsistent_categories'){
    const selectedMappings=issue.evidence
      .map((raw:any)=>clusters[raw.id])
      .filter((c:any)=>c&&c.selected)
      .flatMap((c:any)=>c.variants.filter((v:any)=>v.enabled).map((v:any)=>({column:c.column,variant:v.value,canonical:c.canonical,enabled:true})));
    return <div className="card fix-card">
      <div className="fix-head">
        <div><span className={`badge ${issue.severity}`}>{pretty(issue.severity)}</span><h2>{pretty(issue.type)}{issue.columns?.length ? <> in <b>{issue.columns.join(', ')}</b></> : null}</h2>
          <p className="muted">{issue.count} rows can be standardized. Select clusters, edit targets, or keep individual variants untouched.</p>
        </div>
      </div>
      {issue.evidence.map((raw:any)=>{const c=clusters[raw.id];if(!c)return null;return <div className="cluster" key={c.id}>
        <label className="cluster-check"><input type="checkbox" checked={c.selected} onChange={e=>updateCluster(c.id,{selected:e.target.checked})}/><b>{c.column}</b><span className="muted">Fixing this updates {c.rows_affected} rows</span></label>
        <div className="canonical">Canonical target <input value={c.canonical} disabled={!c.selected} onChange={e=>updateCluster(c.id,{canonical:e.target.value})}/>
          <button className="icon-button" onClick={()=>updateCluster(c.id,{open:!c.open})}>{c.open?<ChevronDown/>:<ChevronRight/>}</button>
        </div>
        {c.open&&<div className="variants">{c.variants.map((v:any,index:number)=><label key={v.value}><input type="checkbox" checked={v.enabled} disabled={!c.selected} onChange={e=>updateCluster(c.id,{variants:c.variants.map((x:any,i:number)=>i===index?{...x,enabled:e.target.checked}:x)})}/><span>{v.value}</span><small>{v.count} rows</small></label>)}</div>}
      </div>})}
      <button className="button ghost" disabled={busy||!selectedMappings.length} onClick={()=>single(issue,'normalize_categories',{mappings:selectedMappings})}><Eye size={15}/> Fix</button>
    </div>;
  }

  // ── All other issues ─────────────────────────────────────────────────────
  const action=plan.action;
  const manual=plan.requires_input;
  const isOutlier=action==='remove_outliers';
  const noChange=action==='retain_constant_column';

  return <div className="card fix-card">
    <div className="fix-head">
      <div><span className={`badge ${issue.severity}`}>{pretty(issue.severity)}</span><h2>{pretty(issue.type)}{issue.columns?.length ? <> in <b>{issue.columns.join(', ')}</b></> : null}</h2>
        <p className="muted">{issue.explanation}</p>
      </div>
      <b>{issue.count}</b>
    </div>
    <p className="notice">{plan.description}</p>
    {noChange
      ? <p className="muted">No cleaning change is offered for this finding; it remains visible in Doctor and the export report.</p>
      : isOutlier
        ? <div style={{display:'flex',gap:8}}><button className="button ghost" disabled={busy} onClick={()=>onDismiss(issue)}>Dismiss</button><button className="button ghost" disabled={busy} onClick={()=>single(issue,'remove_outliers',{column:issue.columns[0]})}><Trash2 size={15}/> Remove Outliers</button></div>
        : <div className="fix-config">
            {manual && <label>Column <input value={column} onChange={e=>setColumn(e.target.value)}/></label>}
            <button className="button ghost" style={{alignSelf:'flex-end'}} disabled={busy} onClick={()=>single(issue,action,action==='fill_missing'?{column,strategy:'mode'}:action==='convert_type'?{column,target:'numeric'}:{})}><Eye size={15}/> Fix</button>
          </div>
    }
  </div>
}
function DiffModal({preview,busy,close,apply,repreview}:any){
  const impact=preview.impact;
  const action=preview.single?.action;
  const isConfigurable=action==='fill_missing'||action==='convert_type';
  const initChoice=action==='fill_missing'?(preview.single?.parameters?.strategy||'mode'):(preview.single?.parameters?.target||'numeric');
  const [choice,setChoice]=useState(initChoice);
  const [custom,setCustom]=useState(preview.single?.parameters?.value||'');
  const column=preview.single?.parameters?.column;
  const handleChoice=(val:string)=>{
    setChoice(val);
    if(!repreview)return;
    const newParams=action==='fill_missing'?{column,strategy:val,value:custom}:{column,target:val};
    repreview(newParams);
  };
  const handleCustom=(val:string)=>{
    setCustom(val);
    if(!repreview)return;
    repreview({column,strategy:choice,value:val});
  };
  return <div className="modal-backdrop" role="dialog" aria-modal="true"><div className="diff-modal"><div className="pagehead"><div><h2>Preview changes</h2><p className="muted">Rows {impact.rows_before} → {impact.rows_after} · Columns {impact.columns_before} → {impact.columns_after} · {impact.changed_cells} changed cells</p></div><button className="button ghost" onClick={close}>Close</button></div>
  {isConfigurable&&<div className="diff-method-bar">{action==='fill_missing'?<><label className="diff-method-label">Method<select value={choice} onChange={e=>handleChoice(e.target.value)}><option value="mode">Most frequent</option><option value="mean">Mean</option><option value="median">Median</option><option value="value">Custom value</option></select></label>{choice==='value'&&<label className="diff-method-label">Value<input placeholder="Custom value" value={custom} onChange={e=>handleCustom(e.target.value)}/></label>}</>:<label className="diff-method-label">Target type<select value={choice} onChange={e=>handleChoice(e.target.value)}><option value="numeric">Numeric</option><option value="date/time">Date/time</option><option value="text">Text</option></select></label>}{busy&&<span className="muted" style={{fontSize:12}}>Updating…</span>}</div>}
  <div className="diff-grid"><DiffTable title="Before" rows={preview.before_rows} columns={preview.columns}/><DiffTable title="After" rows={preview.after_rows} columns={preview.columns}/></div>{preview.changes?.length>0&&<div className="change-list"><b>Changed cells</b>{preview.changes.map((x:any,i:number)=><div key={i}><code>Row {x.row}, {x.column}</code> <span>{String(x.before??'—')}</span> → <strong>{String(x.after??'—')}</strong></div>)}</div>}<div style={{display:'flex',justifyContent:'flex-end',gap:8,marginTop:16}}><button className="button ghost" onClick={close}>Cancel</button><button className="button" disabled={busy} onClick={apply}>Confirm and apply</button></div></div></div>
}
function DiffTable({title,rows,columns}:{title:string;rows:any[];columns?:string[]}){const cols=columns||Object.keys(rows?.[0]||{});return <div className="difftable-wrap"><h3 className="difftable-title">{title}</h3><div className="tablewrap"><table><thead><tr>{cols.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{(rows||[]).length===0?<tr><td colSpan={Math.max(1,cols.length)} style={{textAlign:'center',padding:'24px',color:'#64748b',fontStyle:'italic',background:'#f8fafc'}}>Rows removed</td></tr>:(rows||[]).map((r:any,i:number)=><tr key={i}>{cols.map(c=><td key={c} style={{opacity:Object.keys(r).length===0?0.3:1}}>{String(r[c]??'—')}</td>)}</tr>)}</tbody></table></div></div>}
function DismissModal({issue,close,confirm}:any){return <div className="modal-backdrop" role="dialog" aria-modal="true"><div className="diff-modal" style={{maxWidth:520}}><div style={{display:'flex',gap:12,alignItems:'flex-start',marginBottom:16}}><AlertTriangle size={22} color="#f97316" style={{flexShrink:0,marginTop:2}}/><div><h2 style={{margin:'0 0 8px',fontSize:16}}>Dismiss outlier warning?</h2><p className="muted" style={{margin:0}}>{issue.explanation}</p></div></div><div className="notice" style={{marginBottom:16}}><b>No changes will be made to your dataset.</b> This warning will be hidden from the Janitor queue for this session. The outliers will remain in your data and will reappear if you refresh the diagnosis.</div><div style={{display:'flex',justifyContent:'flex-end',gap:8}}><button className="button ghost" onClick={close}>Cancel</button><button className="button" style={{background:'#ef4444'}} onClick={confirm}>Dismiss Warning</button></div></div></div>}
