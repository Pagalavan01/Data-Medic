'use client';
import { ChangeEvent, useEffect, useMemo, useState } from 'react';
import { BarChart3, ClipboardList, Download, FileText, HeartPulse, History, Icon, LayoutDashboard, Menu, Settings, Sparkles, Trash2, Upload, Wrench } from 'lucide-react';
import { createClient } from '@supabase/supabase-js';
import JanitorQueue from './JanitorQueue';

type Issue={id:string;type:string;severity:string;columns:string[];count:number;explanation:string;recommendation:string;evidence:any[]};
type Dataset={id:string;filename:string;row_count:number;column_count:number;active_version_id:string;original_version_id?:string;health:{score:number;label:string;breakdown:Record<string,number>;method:string};issues:Issue[];profiles:{name:string;inferred_type:string;null_count:number;unique_count:number}[];history:any[];redo_history:any[];can_undo:boolean;can_redo:boolean};
const API=process.env.NEXT_PUBLIC_API_URL||'http://localhost:8000';

// Supabase anonymous auth — signs in once and caches the JWT in localStorage.
// The JWT (Authorization header) is validated server-side; X-Session-Id is
// the matching user UUID and used for quick routing.
const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL!,
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
);
// Cache auth for 55 min to avoid a Supabase round-trip on every button click.
let _authCache: {sessionId:string;jwt:string;exp:number}|null = null;
async function getAuth(): Promise<{sessionId: string; jwt: string}> {
  if (_authCache && Date.now() < _authCache.exp) return _authCache;
  const { data: { session } } = await supabase.auth.getSession();
  if (session) {
    _authCache = { sessionId: session.user.id, jwt: session.access_token, exp: Date.now() + 55*60*1000 };
    return _authCache;
  }
  // No session — sign in anonymously
  const { data, error } = await supabase.auth.signInAnonymously();
  if (error || !data.session) throw new Error(error?.message || 'Anonymous sign-in failed.');
  _authCache = { sessionId: data.session.user.id, jwt: data.session.access_token, exp: Date.now() + 55*60*1000 };
  return _authCache;
}
async function api(path:string, options:RequestInit={}){
  const { sessionId, jwt } = await getAuth();
  const r=await fetch(API+path,{...options,headers:{'X-Session-Id':sessionId,'Authorization':`Bearer ${jwt}`,...(options.headers||{})}});
  if(!r.ok){const x=await r.json().catch(()=>({}));throw new Error(typeof x.detail==='string'?x.detail:x.detail?.message||'Request failed.')}
  return r
}
const label=(x:string)=>x.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());

export default function Home(){
 const [page,setPage]=useState('Dashboard'),[data,setData]=useState<Dataset|null>(null),[rows,setRows]=useState<any[]>([]),[columns,setColumns]=useState<string[]>([]),[loading,setLoading]=useState(false),[message,setMessage]=useState('');
 const [globalBusy,setGlobalBusy]=useState<string|null>(null);
 const dismissed=new Set<string>((data?.history||[]).filter((h:any)=>h.type==='dismiss_issue').map((h:any)=>h.parameters.issue_id));
 const [seenIssues,setSeenIssues]=useState<Map<string,Issue>>(new Map());
 const refresh=async(id=data?.id)=>{
    if(!id)return;
    // Fetch dataset summary and preview in parallel for speed
    const [d, pResult] = await Promise.allSettled([
      api(`/datasets/${id}`).then(r=>r.json()),
      api(`/datasets/${id}/preview?limit=5`).then(r=>r.json()),
    ]);
    if(d.status==='fulfilled'){
      setData(d.value);
      setSeenIssues(prev=>{
        let base = prev;
        if (base.size === 0) {
          try {
            const cached = localStorage.getItem(`datamedic-seen-${id}`);
            if (cached) {
              const arr = JSON.parse(cached);
              base = new Map(arr.map((i: Issue) => [i.id, i]));
            }
          } catch {}
        }
        const next=new Map(base);
        for(const i of d.value.issues){next.set(i.id,i);}
        try {
          localStorage.setItem(`datamedic-seen-${id}`, JSON.stringify(Array.from(next.values())));
        } catch {}
        return next;
      });
    }
    if(pResult.status==='fulfilled'){setRows(pResult.value.rows);setColumns(pResult.value.columns);}
    else{setRows([]);setColumns([]);}
 };
 useEffect(()=>{const id=localStorage.getItem('datamedic-dataset');if(id)refresh(id).catch(()=>localStorage.removeItem('datamedic-dataset'))},[]);
 const upload=async(e:ChangeEvent<HTMLInputElement>)=>{const file=e.target.files?.[0];if(!file)return;setLoading(true);setGlobalBusy('Diagnosing dataset…');try{const f=new FormData();f.append('file',file);const d=await (await api('/datasets',{method:'POST',body:f})).json();setData(d);setSeenIssues(new Map(d.issues.map((i:Issue)=>[i.id,i])));try{localStorage.setItem(`datamedic-seen-${d.id}`,JSON.stringify(d.issues));}catch{}localStorage.setItem('datamedic-dataset',d.id);await refresh(d.id);setMessage('Dataset diagnosed successfully.')}catch(err:any){setMessage(err.message)}finally{setLoading(false);setGlobalBusy(null);e.target.value=''}};
 const action=async(kind:'undo'|'redo')=>{if(!data)return;setGlobalBusy(kind==='undo'?'Undoing…':'Redoing…');try{await api(`/datasets/${data.id}/${kind}`,{method:'POST'});await refresh();setMessage(`${label(kind)} complete.`)}catch(e:any){setMessage(e.message)}finally{setGlobalBusy(null)}};
 const goto=async(versionId:string)=>{if(!data)return;setGlobalBusy('Reverting…');try{await api(`/datasets/${data.id}/goto`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version_id:versionId})});await refresh();setMessage('Jumped to version.')}catch(e:any){setMessage(e.message)}finally{setGlobalBusy(null)}};
 const exportFile=async(kind:'csv'|'report')=>{if(!data)return;setGlobalBusy('Preparing export…');try{const r=await api(`/datasets/${data.id}/export/${kind}`);const b=await r.blob();const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download=kind==='csv'?`cleaned_${data.filename}`:`cleaning_report_${data.filename}.txt`;a.click();URL.revokeObjectURL(a.href);}catch(e:any){setMessage(e?.message||'Export failed.')}finally{setGlobalBusy(null)}};
 const clear=async()=>{try{await api('/session',{method:'DELETE'});}catch{}if(data?.id)try{localStorage.removeItem(`datamedic-seen-${data.id}`);}catch{}localStorage.removeItem('datamedic-dataset');localStorage.removeItem('datamedic-session');_authCache=null;setData(null);setRows([]);setSeenIssues(new Map());setPage('Dashboard');setMessage('Guest session data cleared.')};
 return <div className="shell"><Sidebar page={page} setPage={setPage}/><main className="main"><header className="top"><div style={{display:'flex',gap:18,alignItems:'center'}}><Menu size={20}/><h1>{page}</h1></div><div className="muted">Guest workspace · data expires in 24 hours</div></header><section className="content">
 {!data?<Empty upload={upload} loading={loading}/>: page==='Dashboard'?<Dashboard d={data} rows={rows} columns={columns} upload={upload} loading={loading} setPage={setPage} exportFile={exportFile} dismissed={dismissed} seenIssues={seenIssues}/>:page==='Doctor'?<Doctor d={data}/>:page==='Janitor'?<JanitorQueue key={data.active_version_id} d={data} refresh={refresh} say={setMessage} dismissed={dismissed} setGlobalBusy={setGlobalBusy}/>:page==='History'?<HistoryPage d={data} goto={goto} issues={data.issues} undo={()=>action('undo')} redo={()=>action('redo')}/>:page==='Datasets'?<Datasets d={data} upload={upload} loading={loading} clear={clear}/>:page==='Reports'?<Reports d={data} exportFile={exportFile}/>:<SettingsPage clear={clear}/>} 
 </section></main>{message&&<div className="toast" onClick={()=>setMessage('')}>{message}</div>}{globalBusy&&<div className="global-overlay"><div className="global-spinner"><div className="spinner-ring"/><span>{globalBusy}</span></div></div>}</div>
}
function Sidebar({page,setPage}:{page:string;setPage:(p:string)=>void}){const items:[string,any][]=[['Dashboard',LayoutDashboard],['Doctor',HeartPulse],['Janitor',Wrench],['History',History],['Datasets',ClipboardList],['Reports',FileText],['Settings',Settings]];return <aside className="side"><div className="brand"><span className="mark">✚</span><span>DataMedic<div className="tag">Diagnose. Clean. Trust your data.</div></span></div><nav style={{position:'sticky',left:0,top:0}} className="nav">{items.map(([name,Icon])=><button className={page===name?'active':''} key={name} onClick={()=>setPage(name)}><Icon size={19}/>{name}</button>)}</nav></aside>}
function Empty({upload,loading}:{upload:any;loading:boolean}){return <div className="card empty"><Sparkles size={44} color="#149c68"/><h2>Make messy data feel fixable.</h2><p>Upload a CSV to profile its quality, review safe recommendations, and clean a working copy.</p><label className="button" style={{display:'inline-block',marginTop:12}}><Upload size={15} style={{display:'inline',verticalAlign:'middle',marginRight:7}}/>{loading?'Diagnosing…':'Upload CSV'}<input type="file" accept=".csv,text/csv" hidden onChange={upload}/></label><p className="muted">CSV only · maximum 50 MB · guest data expires in 24 hours</p></div>}
function Dashboard({d,rows,columns,upload,loading,setPage,exportFile,dismissed,seenIssues}:any){
  const activePenalty=(sev:string,isDismissed:boolean)=>isDismissed?0:sev==='critical'?12:sev==='warning'?6:sev==='suggestion'?2:0;
  const adjustedScore=Math.max(0,Math.min(100,100-d.issues.reduce((acc:number,i:Issue)=>acc+activePenalty(i.severity,dismissed.has(i.id)),0)));
  const adjustedBreakdown=d.issues.reduce((acc:any,i:Issue)=>{if(!dismissed.has(i.id))acc[i.severity]=(acc[i.severity]||0)+1;return acc},{});
  const adjustedLabel=adjustedScore>=85?'Excellent':adjustedScore>=70?'Good':adjustedScore>=50?'Fair':'Needs attention';
  // seenIssues preserves the original order; issues no longer in d.issues are marked Fixed
  const activeIds=new Set(d.issues.map((i:Issue)=>i.id));
  const issueList=(seenIssues&&seenIssues.size>0)?Array.from((seenIssues as Map<string,Issue>).values()):(d.issues||[]);
  const allIssues=issueList;
  const getTag=(i:Issue)=>{
    if(!activeIds.has(i.id))return <span className="badge resolved">Fixed</span>;
    if(dismissed.has(i.id))return <span className="badge dismissed">Dismissed</span>;
    return <span className={`badge ${i.severity}`}>{label(i.severity)}</span>;
  };
  return <><div className="grid welcome"><div className="card hero"><h2>Welcome to DataMedic 👋</h2><p className="muted">Diagnose issues, preview safe changes, and keep every decision reversible.</p></div><div className="card dataset"><span className="file">📄</span><div><b>{d.filename}</b><div className="muted">{d.row_count.toLocaleString()} rows · {d.column_count} columns · guest session</div></div><label className="upload">{loading?'Working…':'Upload new dataset'}<input type="file" hidden accept=".csv" onChange={upload}/></label></div></div><div className="grid metrics"><div className="card"><h2>Dataset Health</h2><div className="health"><div className="ring" style={{'--score':adjustedScore} as any}><div>{adjustedScore}<small>/100</small></div></div><div className="legend"><div className="critical">Critical issues <span>{adjustedBreakdown.critical||0}</span></div><div className="warning">Warnings <span>{adjustedBreakdown.warning||0}</span></div><div className="suggestion">Suggestions <span>{adjustedBreakdown.suggestion||0}</span></div><div className="pass">Heuristic score <span>{adjustedLabel}</span></div></div></div></div><div className="card issues"><div className="pagehead"><h2>Issue Summary</h2><button className="button ghost" onClick={()=>setPage('Doctor')}>View full report</button></div><div className="issuelist">{allIssues.map((i:Issue)=><div className="issue" key={i.id}>{getTag(i)}<div style={{flex:1,minWidth:0}}><strong>{label(i.type)}</strong><div className="muted">{(i.columns||[]).join(', ')} · {i.explanation}</div></div><span className="count">{i.count}</span></div>)}{!allIssues.length&&<p className="muted">No issues detected.</p>}</div></div></div><div className="grid actions"><div className="card action doctor"><h2>🩺 Doctor: Diagnose Your Dataset</h2><p className="muted">Review evidence, severity, and recommended actions.</p><button className="button" onClick={()=>setPage('Doctor')}>Open Doctor</button></div><div className="card action janitor"><h2>🧹 Janitor: Clean Your Dataset</h2><p className="muted">Preview controlled transformations before applying them.</p><button className="button blue" onClick={()=>setPage('Janitor')}>Open Janitor</button></div></div><div className="grid bottom-two"><div className="card"><h2>Column Types</h2>{d.profiles.map((p:any)=><div className="muted" style={{display:'flex',justifyContent:'space-between',padding:'6px 0'}} key={p.name}><span>{p.name}</span><b>{p.inferred_type}</b></div>)}</div><PreviewCard columns={columns} rows={rows} exportFile={exportFile}/></div></>
}
function PreviewCard({columns,rows,exportFile}:any){return <div className="card"><div className="pagehead"><h2>Preview (First 5 Rows)</h2><button className="button ghost" style={{whiteSpace:'nowrap'}} disabled={!rows.length} onClick={()=>exportFile('csv')}><Download size={14}/> Export</button></div>{rows.length>0?<div className="tablewrap"><table><thead><tr>{columns.map((c:string)=><th key={c}>{c}</th>)}</tr></thead><tbody>{rows.map((r:any,i:number)=><tr key={i}>{columns.map((c:string)=><td key={c}>{String(r[c]??'—')}</td>)}</tr>)}</tbody></table></div>:<div className="muted" style={{padding:'24px',textAlign:'center'}}>Preview data is currently unavailable.</div>}</div>}
function Doctor({d}:{d:Dataset}){const [severity,setSeverity]=useState('all');const issues=d.issues.filter(i=>severity==='all'||i.severity===severity);return <><div className="pagehead"><div><h2>Doctor report</h2><p className="muted">Health is a reproducible heuristic, not a guarantee of dataset fitness.</p></div><div className="notice">Score {d.health.score}/100 · {d.health.method}</div></div><div style={{display:'flex',gap:8,marginBottom:16}}>{['all','critical','warning','suggestion'].map(x=><button className={`button ${severity===x?'':'ghost'}`} onClick={()=>setSeverity(x)} key={x}>{label(x)}</button>)}</div><div className="grid" style={{gridTemplateColumns:'1fr'}}>{issues.map(i=><div className="card detail" key={i.id}><div className="pagehead"><h2><span className={i.severity}>{label(i.severity)} · </span>{label(i.type)}{i.columns?.length ? <> in <b>{i.columns.join(', ')}</b></> : null}</h2><b>{i.count}</b></div><p>{i.explanation}</p><p className="notice"><b>Recommendation:</b> {i.recommendation}</p>{i.evidence.length>0&&<pre className="muted" style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(i.evidence,null,2)}</pre>}</div>)}{!issues.length&&<div className="card empty">No issues in this category.</div>}</div></>}

function HistoryPage({d,goto,issues,undo,redo}:{d:Dataset;goto:(v:string)=>void;issues:any[];undo:()=>void;redo:()=>void}){
  // Build per-item undo targets: undoing item at index i means jumping to versions[i] (the version just before it)
  // d.history[i].version_id is the version created by that operation
  // To undo that op, jump to the version before it: d.versions[cursor_of_op - 1]
  // Since history is flat and ordered, index i in history corresponds to version index i+1 in versions (v0 = upload)
  // So target for "undo item i" = the version_id at history[i-1].version_id, or the original if i===0
  const undoTarget=(idx:number)=>idx===0?(d as any).original_version_id:d.history[idx-1]?.version_id;
  const redoTarget=(idx:number)=>d.redo_history[idx]?.version_id;
  return <><div className="pagehead"><div><h2>Cleaning history</h2><p className="muted">DataMedic uses a linear history. Reverting to an older step will also undo all changes made after it.</p></div><div style={{display:'flex',gap:8}}><button className="button ghost" disabled={!d.can_undo} onClick={undo}>↩ Undo Last Action</button><button className="button ghost" disabled={!d.can_redo} onClick={redo}>↪ Redo Action</button></div></div>
  <div className="history-split">
    <div className="history-panel">
      <div className="history-panel-head"><h3>Applied <span className="muted">({d.history.length})</span></h3></div>
      {d.history.length?d.history.map((h:any,idx:number)=><div className="card history-item" key={h.id||idx}>
        <div className="history-item-info"><b>{label(h.type)}</b><p className="muted">{new Date(h.timestamp).toLocaleString()} · {h.rows_affected} rows · {h.columns_affected} cols</p><code className="muted">{JSON.stringify(h.parameters)}</code></div>
        <button className="button ghost history-btn" title="Revert this and all subsequent steps" onClick={()=>undoTarget(idx)&&goto(undoTarget(idx))}>↩ Revert to before this</button>
      </div>):<div className="card empty">No cleaning changes applied yet.</div>}
    </div>
    <div className="history-panel">
      <div className="history-panel-head"><h3>Undone <span className="muted">({d.redo_history.length})</span></h3></div>
      {d.redo_history.length?d.redo_history.map((h:any,idx:number)=><div className="card history-item" key={h.id||idx}>
        <div className="history-item-info"><b>{label(h.type)}</b><p className="muted">{new Date(h.timestamp).toLocaleString()} · {h.rows_affected} rows · {h.columns_affected} cols</p><code className="muted">{JSON.stringify(h.parameters)}</code></div>
        <button className="button ghost history-btn" title="Restore this step" onClick={()=>redoTarget(idx)&&goto(redoTarget(idx))}>↪ Restore to this</button>
      </div>):<div className="card empty">Nothing to redo.</div>}
    </div>
  </div>
</>}
function Datasets({d,upload,loading,clear}:any){return <><div className="pagehead"><div><h2>Current dataset</h2><p className="muted">Guest datasets are removed after 24 hours.</p></div><label className="button">{loading?'Uploading…':'Upload replacement'}<input hidden type="file" accept=".csv" onChange={upload}/></label></div><div className="card"><h2>{d.filename}</h2><p className="muted">{d.row_count} rows · {d.column_count} columns · active working version</p><button className="danger" onClick={clear}><Trash2 size={14} style={{display:'inline',verticalAlign:'middle'}}/> Clear guest data</button></div></>}
function Reports({d,exportFile}:{d:Dataset;exportFile:(x:'csv'|'report')=>void}){return <div className="card"><h2>Export your work</h2><p className="muted">Exports are generated from the current working version of {d.filename}.</p><div style={{display:'flex',gap:10}}><button className="button" onClick={()=>exportFile('csv')}>Download cleaned CSV</button><button className="button ghost" onClick={()=>exportFile('report')}>Download cleaning report</button></div></div>}
function SettingsPage({clear}:{clear:()=>void}){return <div className="card"><h2>Privacy & session settings</h2><p className="muted">DataMedic uses an anonymous guest session. Uploaded data and working copies expire automatically after 24 hours. No data is sent to an AI service.</p><button className="danger" onClick={clear}>Clear current guest session</button></div>}
