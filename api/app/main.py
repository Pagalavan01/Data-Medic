from __future__ import annotations
import io, logging, os, traceback, uuid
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
from .models import BatchFixRequest, GotoRequest, OperationRequest

log = logging.getLogger('datamedic')
app = FastAPI(title='DataMedic API', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('CORS_ORIGINS','http://localhost:3000').split(','), allow_credentials=True, allow_methods=['*'], allow_headers=['*'])
MAX_BYTES = int(os.getenv('MAX_UPLOAD_BYTES', 50 * 1024 * 1024))

from fastapi import Request as _Request
from fastapi.responses import JSONResponse as _JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_TRACE_PATH = Path(__file__).resolve().parent.parent / 'trace.txt'

class _TraceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: _Request, call_next):
        import traceback as _tb, time
        t0 = time.time()
        try:
            response = await call_next(request)
        except Exception as exc:
            elapsed = round((time.time()-t0)*1000)
            with open(_TRACE_PATH,'a') as f:
                f.write(f'[CRASH {elapsed}ms] {request.method} {request.url.path} → EXCEPTION: {exc}\n{_tb.format_exc()}\n')
            raise
        elapsed = round((time.time()-t0)*1000)
        with open(_TRACE_PATH,'a') as f:
            f.write(f'[{response.status_code} {elapsed}ms] {request.method} {request.url.path}\n')
        return response

app.add_middleware(_TraceMiddleware)

@app.exception_handler(Exception)
async def _unhandled(req: _Request, exc: Exception):
    log.error('Unhandled exception: %s\n%s', exc, traceback.format_exc())
    return _JSONResponse(status_code=500, content={'detail': str(exc) or 'Internal server error.'})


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
    flat_redo = []
    for step in meta['history'][meta['cursor']:]:
        flat_redo.extend(step if isinstance(step, list) else [step])
    return {'id':meta['id'], 'filename':meta['filename'], 'created_at':meta['created_at'], 'row_count':len(df), 'column_count':len(df.columns), 'active_version_id':meta['active_version_id'], 'original_version_id':meta.get('original_version_id'), 'can_undo':meta['cursor']>0, 'can_redo':meta['cursor']<len(meta['versions'])-1, 'history':flat_history, 'redo_history':flat_redo, **diagnosis}


def operation_preview(before, after, impact):
    changes = changed_cells(before, after)
    impact = {**impact, 'changed_cells': impact.get('exact_changed_cells', 0), 'unchanged_rows': max(0, len(before) - impact['rows_affected'])}
    # Show only the rows that are actually affected, not an arbitrary head(5).
    # For operations that modify cell values: find rows where any cell changed.
    # For operations that remove rows (remove_duplicates, remove_outliers, remove_missing_rows):
    # show the rows that were dropped from before.
    common_idx = before.index.intersection(after.index)
    common_cols = before.columns.intersection(after.columns)
    if len(common_idx) > 0 and len(common_cols) > 0:
        b_sub = before.loc[common_idx, common_cols]
        r_sub = after.loc[common_idx, common_cols]
        changed_mask = (b_sub != r_sub) & ~(b_sub.isna() & r_sub.isna())
        changed_row_idx = changed_mask.any(axis=1)
        changed_before = before.loc[common_idx][changed_row_idx.values]
        changed_after = after.loc[common_idx][changed_row_idx.values]
    else:
        changed_before = before.iloc[:0]  # empty
        changed_after = after.iloc[:0]
    # Rows removed from before (not present in after)
    removed_idx = before.index.difference(after.index)
    removed_before = before.loc[removed_idx]
    # Rows added in after (not present in before)
    added_idx = after.index.difference(before.index)
    added_after = after.loc[added_idx]
    # Combine: show cell-changed rows first, then removed/added rows
    import pandas as pd
    display_before = pd.concat([changed_before, removed_before]).head(200)
    display_after = pd.concat([changed_after, added_after]).head(200)
    # Pad shorter side with empty dicts so lengths match
    before_rows = [{str(k): safe(v) for k, v in r.items()} for r in display_before.to_dict('records')]
    after_rows = [{str(k): safe(v) for k, v in r.items()} for r in display_after.to_dict('records')]
    return {'impact': impact, 'changes': changes, 'columns': [str(c) for c in before.columns], 'before_rows': before_rows, 'after_rows': after_rows}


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
    try:
        sid=session(x_session_id, authorization); meta=owned(sid,dataset_id)
        if request.version_id != meta['active_version_id']: raise HTTPException(409, 'This preview is stale. Refresh before applying.')
        before=store.frame(sid,dataset_id); after,impact=transform(before,request.operation,request.parameters)
        preview = operation_preview(before, after, impact)
        if request.mode == 'preview': return {'mode':'preview','operation':request.operation,'base_version_id':meta['active_version_id'], **preview}
        new_meta=store.commit(sid,dataset_id,after,{'type':request.operation,'parameters':request.parameters,**impact})
        return {'mode':'applied','dataset':summary(new_meta,after),'impact':impact}
    except HTTPException:
        raise
    except Exception as exc:
        log.error('operation endpoint error: %s\n%s', exc, traceback.format_exc())
        raise HTTPException(500, str(exc) or 'Internal server error.')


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


@app.post('/datasets/{dataset_id}/goto')
def goto_version(dataset_id: str, request: GotoRequest, x_session_id: str|None=Header(None), authorization: str|None=Header(None)):
    sid=session(x_session_id, authorization)
    try: meta=store.goto(sid,dataset_id,request.version_id)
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
