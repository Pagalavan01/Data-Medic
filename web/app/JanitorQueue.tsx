'use client';
import { useMemo, useState } from 'react';
import { AlertTriangle, ChevronDown, ChevronRight, Eye, ShieldCheck, Trash2, WandSparkles, Wrench } from 'lucide-react';
import { createClient } from '@supabase/supabase-js';

const API=process.env.NEXT_PUBLIC_API_URL||'http://localhost:8000';
const supabase=createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!,process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!);
async function getAuth(){const{data:{session}}=await supabase.auth.getSession();if(session)return{sessionId:session.user.id,jwt:session.access_token};const{data,error}=await supabase.auth.signInAnonymously();if(error||!data.session)throw new Error(error?.message||'Anonymous sign-in failed.');return{sessionId:data.session.user.id,jwt:data.session.access_token};}
async function request(path:string, options:RequestInit={}) { const{sessionId,jwt}=await getAuth(); const r=await fetch(API+path,{...options,headers:{'X-Session-Id':sessionId,'Authorization':`Bearer ${jwt}`,...(options.headers||{})}}); if(!r.ok){const x=await r.json().catch(()=>({}));throw new Error(typeof x.detail==='string'?x.detail:x.detail?.message||'Request failed.')} return r.json() }
const pretty=(x:string)=>x.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());

export default function JanitorQueue({d,refresh,say}:{d:any;refresh:()=>Promise<void>;say:(x:string)=>void}) {
 const [clusters,setClusters]=useState<Record<string,any>>(()=>Object.fromEntries(d.issues.filter((i:any)=>i.type==='inconsistent_categories').flatMap((i:any)=>i.evidence).map((c:any)=>[c.id,{...c,selected:true,open:false,variants:c.variants.map((v:any)=>({...v,enabled:true}))}])));
 const [preview,setPreview]=useState<any>(null); const [busy,setBusy]=useState(false);
 const [dismissed,setDismissed]=useState<Set<string>>(new Set()); const [dismissConfirm,setDismissConfirm]=useState<any>(null);
 const safeFixes=useMemo(()=>{const basics=d.issues.filter((i:any)=>i.fix_plan?.auto_applicable&&i.type!=='inconsistent_categories').map((i:any)=>({issue:i.id,action:i.fix_plan.action,selected:true,parameters:{}})); const category=Object.values(clusters).filter((c:any)=>c.selected).map((c:any)=>({issue:c.id,action:'normalize_categories',selected:true,parameters:{column:c.column,mappings:c.variants.filter((v:any)=>v.enabled).map((v:any)=>({variant:v.value,canonical:c.canonical,enabled:true}))}})).filter((x:any)=>x.parameters.mappings.length);return [...basics,...category]},[d.issues,clusters]);
 const batch=async(mode:'preview'|'apply')=>{setBusy(true);try{const result=await request(`/datasets/${d.id}/fixes/batch`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:d.active_version_id,fixes:safeFixes,mode})}); if(mode==='preview'){setPreview(result);say('Review the Fix All preview before confirming.')}else{setPreview(null);await refresh();say('Selected safe fixes applied as a reversible version.')}}catch(e:any){say(e.message)}finally{setBusy(false)}};
 const single=async(issue:any, action:string, parameters:any)=>{setBusy(true);try{const result=await request(`/datasets/${d.id}/operations`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:d.active_version_id,operation:action,parameters,mode:'preview'})});setPreview({...result,single:{issue,action,parameters}})}catch(e:any){say(e.message)}finally{setBusy(false)}};
 const applySingle=async()=>{if(!preview?.single)return;setBusy(true);try{await request(`/datasets/${d.id}/operations`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:d.active_version_id,operation:preview.single.action,parameters:preview.single.parameters,mode:'apply'})});setPreview(null);await refresh();say('Fix applied and recorded in history.')}catch(e:any){say(e.message)}finally{setBusy(false)}};
 const updateCluster=(id:string, patch:any)=>setClusters(s=>({...s,[id]:{...s[id],...patch}}));
 return <div className="fixqueue"><div className="pagehead"><div><h2>Doctor findings to fix</h2><p className="muted">Every current finding is shown below. Preview changes before they are applied.</p></div><button className="button" disabled={!safeFixes.length||busy} onClick={()=>batch('preview')}><WandSparkles size={15}/> Fix All Automatically ({safeFixes.length})</button></div><div className="notice"><ShieldCheck size={16}/> Fix All includes only duplicate removal, empty-column removal, and the category mappings you selected. Missing values and type changes require review.</div>{['critical','warning','suggestion'].map(level=>{const issues=d.issues.filter((i:any)=>i.severity===level&&!dismissed.has(i.id));return issues.length?<section key={level}><h3 className={`queue-title ${level}`}>{pretty(level)} · {issues.length}</h3>{issues.map((issue:any)=><FixCard key={issue.id} issue={issue} clusters={clusters} updateCluster={updateCluster} single={single} busy={busy} onDismiss={(i:any)=>setDismissConfirm(i)}/>)}</section>:null})}{preview&&<DiffModal preview={preview} busy={busy} close={()=>setPreview(null)} apply={preview.single?applySingle:()=>batch('apply')}/>}{dismissConfirm&&<DismissModal issue={dismissConfirm} close={()=>setDismissConfirm(null)} confirm={()=>{setDismissed(s=>{const n=new Set(s);n.add(dismissConfirm.id);return n});setDismissConfirm(null);say('Outlier warning dismissed. No changes were made to the dataset.')}}/>}</div>
}function FixCard({issue,clusters,updateCluster,single,busy,onDismiss}:any){
  const plan=issue.fix_plan;
  const [column,setColumn]=useState(issue.columns[0]||'');
  const [choice,setChoice]=useState(plan.action==='fill_missing'?'mode':'numeric');
  const [custom,setCustom]=useState('');

  // ── Inconsistent Categories ──────────────────────────────────────────────
  if(issue.type==='inconsistent_categories'){
    const selectedMappings=Object.values(clusters)
      .filter((c:any)=>c.selected)
      .flatMap((c:any)=>c.variants.filter((v:any)=>v.enabled).map((v:any)=>({column:c.column,variant:v.value,canonical:c.canonical,enabled:true})));
    return <div className="card fix-card">
      <div className="fix-head">
        <div><span className={`badge ${issue.severity}`}>{pretty(issue.severity)}</span><h2>{pretty(issue.type)}</h2>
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
      <div><span className={`badge ${issue.severity}`}>{pretty(issue.severity)}</span><h2>{pretty(issue.type)}</h2>
        <p className="muted">{issue.explanation}</p>
      </div>
      <b>{issue.count}</b>
    </div>
    <p className="notice">{plan.description}</p>
    {noChange
      ? <p className="muted">No cleaning change is offered for this finding; it remains visible in Doctor and the export report.</p>
      : isOutlier
        ? <div style={{display:'flex',gap:8}}><button className="button ghost" disabled={busy} onClick={()=>onDismiss(issue)}><Trash2 size={15}/> Remove</button><button className="button ghost" disabled={busy} onClick={()=>single(issue,'remove_outliers',{column:issue.columns[0]})}><Wrench size={15}/> Fix</button></div>
        : <div className="fix-config">
            {manual && <>
              <label>Column <input value={column} onChange={e=>setColumn(e.target.value)}/></label>
              {action==='fill_missing'
                ? <label>Method <select value={choice} onChange={e=>setChoice(e.target.value)}><option value="mode">Most frequent</option><option value="mean">Mean</option><option value="median">Median</option><option value="value">Custom value</option></select>{choice==='value'&&<input placeholder="Value" value={custom} onChange={e=>setCustom(e.target.value)}/>}</label>
                : <label>Target type <select value={choice} onChange={e=>setChoice(e.target.value)}><option value="numeric">Numeric</option><option value="date/time">Date/time</option><option value="text">Text</option></select></label>}
            </>}
            <button className="button ghost" style={{alignSelf:'flex-end'}} disabled={busy} onClick={()=>single(issue,action,action==='fill_missing'?{column,strategy:choice,value:custom}:action==='convert_type'?{column,target:choice}:{})}><Eye size={15}/> Fix</button>
          </div>
    }
  </div>
}
function DiffModal({preview,busy,close,apply}:any){const impact=preview.impact;return <div className="modal-backdrop" role="dialog" aria-modal="true"><div className="diff-modal"><div className="pagehead"><div><h2>Preview changes</h2><p className="muted">Rows {impact.rows_before} → {impact.rows_after} · Columns {impact.columns_before} → {impact.columns_after} · {impact.changed_cells} changed cells</p></div><button className="button ghost" onClick={close}>Close</button></div><div className="diff-grid"><DiffTable title="Before" rows={preview.before_rows}/><DiffTable title="After" rows={preview.after_rows}/></div>{preview.changes?.length>0&&<div className="change-list"><b>Changed cells</b>{preview.changes.map((x:any,i:number)=><div key={i}><code>Row {x.row}, {x.column}</code> <span>{String(x.before??'—')}</span> → <strong>{String(x.after??'—')}</strong></div>)}</div>}<div style={{display:'flex',justifyContent:'flex-end',gap:8,marginTop:16}}><button className="button ghost" onClick={close}>Cancel</button><button className="button" disabled={busy} onClick={apply}>Confirm and apply</button></div></div></div>}
function DiffTable({title,rows}:{title:string;rows:any[]}){const cols=Object.keys(rows?.[0]||{});return <div className="tablewrap"><h3>{title}</h3><table><thead><tr>{cols.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{rows?.map((r:any,i:number)=><tr key={i}>{cols.map(c=><td key={c}>{String(r[c]??'—')}</td>)}</tr>)}</tbody></table></div>}
function DismissModal({issue,close,confirm}:any){return <div className="modal-backdrop" role="dialog" aria-modal="true"><div className="diff-modal" style={{maxWidth:520}}><div style={{display:'flex',gap:12,alignItems:'flex-start',marginBottom:16}}><AlertTriangle size={22} color="#f97316" style={{flexShrink:0,marginTop:2}}/><div><h2 style={{margin:'0 0 8px',fontSize:16}}>Dismiss outlier warning?</h2><p className="muted" style={{margin:0}}>{issue.explanation}</p></div></div><div className="notice" style={{marginBottom:16}}><b>No changes will be made to your dataset.</b> This warning will be hidden from the Janitor queue for this session. The outliers will remain in your data and will reappear if you refresh the diagnosis.</div><div style={{display:'flex',justifyContent:'flex-end',gap:8}}><button className="button ghost" onClick={close}>Cancel</button><button className="button" style={{background:'#ef4444'}} onClick={confirm}>Dismiss Warning</button></div></div></div>}
