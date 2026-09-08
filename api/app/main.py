from __future__ import annotations
import io, os, uuid
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

# Load .env for local development before any other imports read env vars.
# Anchor to this file's directory so the correct api/.env is found regardless
# of which directory uvicorn is launched from.
load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")

import pandas as pd
from fastapi import FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from . import store
from .auth import validate_jwt
from .engine import changed_cells, diagnose, safe, transform
from .models import BatchFixRequest, OperationRequest

app = FastAPI(title='DataMedic API', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('CORS_ORIGINS','http://localhost:3000').split(','), allow_credentials=True, allow_methods=['*'], allow_headers=['*'])
MAX_BYTES = int(os.getenv('MAX_UPLOAD_BYTES', 50 * 1024 * 1024))


def session(x_session_id: str | None = None, authorization: str | None = None) -> str:
    """Validate the Supabase JWT and return the authenticated user UUID.

    The user UUID returned by JWT validation is used as the authoritative
    owner_id for all database operations.  The X-Session-Id header is
    accepted as well (it should match the JWT sub) but is not trusted
    without a valid JWT.
    """
    user_id = validate_jwt(authorization)
    # Optionally cross-check with X-Session-Id (helps surface client bugs)
    if x_session_id:
        try:
            claimed = str(uuid.UUID(x_session_id))
            if claimed != user_id:
                raise HTTPException(401, 'X-Session-Id does not match the authenticated user.')
        except ValueError:
            raise HTTPException(401, 'Invalid X-Session-Id format.')
    return user_id


def owned(sid: str, did: str):
    try: return store.read_meta(sid, did)
    except FileNotFoundError: raise HTTPException(404, 'Dataset not found.')


@app.get('/health')
def health(): return {'status': 'ok'}


@app.post('/datasets')
async def upload_dataset(
    file: UploadFile = File(...),
    x_session_id: str | None = Header(None),
    authorization: str | None = Header(None),
):
    sid = session(x_session_id, authorization)
    if not file.filename or not file.filename.lower().endswith('.csv'): raise HTTPException(415, 'Only CSV files are supported.')
    raw = await file.read()
    if len(raw) > MAX_BYTES: raise HTTPException(413, 'CSV exceeds the 50 MB upload limit.')
    errors=[]; df=None
    for encoding in ('utf-8', 'utf-8-sig', 'latin-1'):
        try:
            df = pd.read_csv(io.BytesIO(raw), encoding=encoding, on_bad_lines='error'); break
        except Exception as exc: errors.append(f'{encoding}: {exc}')
    if df is None: raise HTTPException(422, {'message':'Could not parse this CSV.', 'details':errors})
    if len(df.columns) == 0: raise HTTPException(422, 'The CSV has no columns.')
    meta = store.create(sid, file.filename, df); diagnosis = diagnose(df)
    return summary(meta, df, diagnosis)


def summary(meta, df, diagnosis=None):
    diagnosis = diagnosis or diagnose(df)
    flat_history = []
    for step in meta['history'][:meta['cursor']]:
        flat_history.extend(step if isinstance(step, list) else [step])
    return {'id':meta['id'], 'filename':meta['filename'], 'created_at':meta['created_at'], 'row_count':len(df), 'column_count':len(df.columns), 'active_version_id':meta['active_version_id'], 'can_undo':meta['cursor']>0, 'can_redo':meta['cursor']<len(meta['versions'])-1, 'history':flat_history, **diagnosis}


def operation_preview(before, after, impact):
    changes = changed_cells(before, after)
    impact = {**impact, 'changed_cells': impact.get('exact_changed_cells', 0), 'unchanged_rows': max(0, len(before) - impact['rows_affected'])}
    return {'impact': impact, 'changes': changes, 'before_rows': [{str(k):safe(v) for k,v in r.items()} for r in before.head(5).to_dict('records')], 'after_rows': [{str(k):safe(v) for k,v in r.items()} for r in after.head(5).to_dict('records')]}


@app.get('/datasets/{dataset_id}')
def get_dataset(dataset_id: str, x_session_id: str | None = Header(None), authorization: str | None = Header(None)):
    sid=session(x_session_id, authorization); meta=owned(sid,dataset_id); df=store.frame(sid,dataset_id); return summary(meta,df)


@app.get('/datasets/{dataset_id}/preview')
def preview(dataset_id: str, offset: int=Query(0,ge=0), limit: int=Query(5,ge=1,le=100), version_id: str|None=None, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization); meta=owned(sid,dataset_id); df=store.frame(sid,dataset_id,version_id)
    rows=[{str(k):safe(v) for k,v in r.items()} for r in df.iloc[offset:offset+limit].to_dict('records')]
    return {'columns':list(map(str,df.columns)), 'rows':rows, 'total':len(df), 'version_id':version_id or meta['active_version_id']}


@app.post('/datasets/{dataset_id}/operations')
def operation(dataset_id: str, request: OperationRequest, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization); meta=owned(sid,dataset_id)
    if request.version_id != meta['active_version_id']: raise HTTPException(409, 'This preview is stale. Refresh before applying.')
    before=store.frame(sid,dataset_id); after,impact=transform(before,request.operation,request.parameters)
    preview = operation_preview(before, after, impact)
    if request.mode == 'preview': return {'mode':'preview','operation':request.operation,'base_version_id':meta['active_version_id'], **preview}
    new_meta=store.commit(sid,dataset_id,after,{'type':request.operation,'parameters':request.parameters,**impact})
    return {'mode':'applied','dataset':summary(new_meta,after),'impact':impact}


@app.post('/datasets/{dataset_id}/fixes/batch')
def batch_fixes(dataset_id: str, request: BatchFixRequest, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization); meta=owned(sid,dataset_id)
    if request.version_id != meta['active_version_id']: raise HTTPException(409, 'This preview is stale. Refresh before applying.')
    before, working, applied = store.frame(sid,dataset_id), None, []
    working = before.copy()
    for fix in request.fixes:
        action = fix.get('action')
        if action not in ('remove_duplicates', 'drop_empty_columns', 'normalize_categories'):
            raise HTTPException(422, f'{action} cannot be used in Fix All.')
        if not fix.get('selected', True): continue
        parameters = fix.get('parameters', {})
        try: next_frame, impact = transform(working, action, parameters)
        except ValueError as exc: raise HTTPException(422, str(exc))
        applied.append({'type': action, 'parameters': parameters, **impact})
        working = next_frame
    if not applied: raise HTTPException(422, 'Select at least one safe fix.')
    preview = operation_preview(before, working, {'rows_before':len(before), 'rows_after':len(working), 'columns_before':len(before.columns), 'columns_after':len(working.columns), 'rows_affected':sum(x['rows_affected'] for x in applied), 'columns_affected':sum(x['columns_affected'] for x in applied), 'modified_hint':sum(x['modified_hint'] for x in applied), 'exact_changed_cells': sum(x.get('exact_changed_cells', 0) for x in applied)})
    if request.mode == 'preview': return {'mode':'preview','operation':'batch_fix','base_version_id':meta['active_version_id'],'fixes':applied,**preview}
    new_meta=store.commit(sid,dataset_id,working,applied)
    return {'mode':'applied','dataset':summary(new_meta,working),'impact':preview['impact'],'fixes':applied}


@app.post('/datasets/{dataset_id}/undo')
def undo(dataset_id: str, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization)
    try: meta=store.move(sid,dataset_id,-1)
    except ValueError as e: raise HTTPException(409,str(e))
    return summary(meta,store.frame(sid,dataset_id))


@app.post('/datasets/{dataset_id}/redo')
def redo(dataset_id: str, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization)
    try: meta=store.move(sid,dataset_id,1)
    except ValueError as e: raise HTTPException(409,str(e))
    return summary(meta,store.frame(sid,dataset_id))


@app.get('/datasets/{dataset_id}/export/csv')
def export_csv(dataset_id: str, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization); meta=owned(sid,dataset_id); df=store.frame(sid,dataset_id)
    filename=f"cleaned_{meta['filename']}"; return StreamingResponse(io.StringIO(df.to_csv(index=False)),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="{filename}"'})


@app.get('/datasets/{dataset_id}/export/report')
def export_report(dataset_id: str, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization); meta=owned(sid,dataset_id); df=store.frame(sid,dataset_id); d=diagnose(df)
    lines=['DataMedic Cleaning Report',f'Dataset: {meta["filename"]}',f'Generated: {datetime.utcnow().isoformat()}Z',f'Final shape: {len(df)} rows × {len(df.columns)} columns',f'Health score: {d["health"]["score"]}/100 ({d["health"]["label"]})','', 'Issues:']
    lines += [f"- {i['severity'].upper()}: {i['type']} — {i['count']} ({', '.join(i['columns'])})" for i in d['issues']] or ['- No active issues detected.']
    flat_history = []
    for step in meta['history'][:meta['cursor']]:
        flat_history.extend(step if isinstance(step, list) else [step])
    lines += ['', 'Applied operations:'] + [f"- {h['timestamp']}: {h['type']} ({h.get('rows_affected', 0)} rows, {h.get('columns_affected', 0)} columns affected)" for h in flat_history]
    return StreamingResponse(io.StringIO('\n'.join(lines)),media_type='text/plain',headers={'Content-Disposition':f'attachment; filename="cleaning_report_{meta["filename"].rsplit(".",1)[0]}.txt"'})


@app.delete('/session')
def clear_session(x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization); store.delete_session(sid); return {'cleared':True}


@app.post('/maintenance/expire')
def expire(): return {'removed':store.expire()}
