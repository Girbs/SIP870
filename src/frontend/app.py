import atexit
import json
import logging
from collections import deque
from threading import Lock
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import pymupdf
import streamlit as st
from PIL import Image
from src.core.background_runtime import BackgroundRuntime
from src.core.logging_config import configure_logging

configure_logging()
logger = logging.getLogger(__name__)
st.set_page_config(page_title='Smart Invoice Processing', page_icon='📄', layout='wide')
st.markdown('''<style>
.block-container {max-width: 1500px; padding-top: 2.5rem; padding-bottom: 1rem;}
[data-testid="stMetricValue"] {font-size: 1.45rem;}
[data-testid="stMetricLabel"] {font-size: .85rem;}
[data-testid="stVerticalBlock"] {gap: .65rem;}
h1 {font-size: 1.9rem;} h2 {font-size: 1.3rem;} h3 {font-size: 1.05rem;}

.sip-processing {
    border: 1px solid rgba(37, 99, 235, .25);
    border-radius: 8px;
    padding: 10px 14px;
    margin: 4px 0 8px;
    background: rgba(37, 99, 235, .035);
}

.sip-processing-row {
    display: flex;
    align-items: center;
    gap: 12px;
}

.sip-spinner {
    width: 22px;
    height: 22px;
    flex-shrink: 0;
    border: 3px solid rgba(37, 99, 235, .15);
    border-top-color: #2563eb;
    border-radius: 50%;
    animation: sip-spin .8s linear infinite;
}

.sip-processing-title {
    font-size: 13px;
    font-weight: 600;
    color: #3b82f6;
}

.sip-processing-description {
    font-size: 12px;
    opacity: .75;
    margin-top: 3px;
}

.sip-processing-time {
    margin-left: auto;
    font-size: 13px;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.sip-progress-track {
    height: 3px;
    margin-top: 10px;
    background: rgba(37, 99, 235, .12);
    border-radius: 4px;
    overflow: hidden;
}

.sip-progress-moving {
    width: 30%;
    height: 100%;
    background: #2563eb;
    border-radius: 4px;
    animation: sip-move 1.8s ease-in-out infinite;
}

.sip-active-stage {
    color: #3b82f6;
    font-size: 13px;
    font-weight: 600;
}

@keyframes sip-spin {
    to { transform: rotate(360deg); }
}

@keyframes sip-move {
    from { transform: translateX(-100%); }
    to { transform: translateX(340%); }
}

@media (prefers-reduced-motion: reduce) {
    .sip-spinner,
    .sip-progress-moving {
        animation: none;
    }
}

</style>''', unsafe_allow_html=True)

class WorkspaceLogHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = deque(maxlen=10000)
        self.guard = Lock()
        self.total = 0

    def emit(self, record):
        entry = {
            'timestamp': datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'thread': record.threadName,
            'correlation_id': str(getattr(record, 'correlation_id', '') or ''),
            'agent': getattr(record, 'agent', None),
            'event_type': getattr(record, 'event_type', None),
            'exception': logging.Formatter().formatException(record.exc_info) if record.exc_info else None,
        }
        with self.guard:
            self.records.append(entry)
            self.total += 1

    def snapshot(self):
        with self.guard:
            return list(self.records), self.total


@st.cache_resource
def get_log_handler():
    return WorkspaceLogHandler()


log_handler = get_log_handler()
# configure_logging may reset root handlers on a full Streamlit rerun.
if log_handler not in logging.getLogger().handlers:
    logging.getLogger().addHandler(log_handler)


@st.cache_resource
def get_runtime():
    runtime = BackgroundRuntime()
    runtime.start()
    atexit.register(runtime.stop)
    return runtime

@st.cache_data(show_spinner=False, max_entries=8)
def preview(name, content):
    if Path(name).suffix.lower() == '.pdf':
        with pymupdf.open(stream=content, filetype='pdf') as doc:
            return doc[0].get_pixmap(dpi=120, alpha=False).tobytes('png')
    with Image.open(BytesIO(content)) as image:
        out = BytesIO()
        image.convert('RGB').save(out, format='PNG')
        return out.getvalue()


def display_processing_indicator(stage, description, events):
    from html import escape

    elapsed = 0

    reception = next(
        (
            event for event in events
            if event["event_type"] == "invoice.received"
        ),
        None
    )

    if reception:
        try:
            started = datetime.fromisoformat(
                reception["timestamp"]
            )

            elapsed = max(
                0,
                int(
                    (
                        datetime.now(timezone.utc) - started
                    ).total_seconds()
                )
            )
        except (ValueError, TypeError):
            pass

    minutes, seconds = divmod(elapsed, 60)

    st.markdown(
        f"""
        <div class="sip-processing" role="status">
            <div class="sip-processing-row">
                <div class="sip-spinner"></div>
                <div>
                    <div class="sip-processing-title">
                        {escape(stage)} — Processing
                    </div>
                    <div class="sip-processing-description">
                        {escape(description)}
                    </div>
                </div>
                <div class="sip-processing-time">
                    {minutes:02d}:{seconds:02d}
                </div>
            </div>
            <div class="sip-progress-track">
                <div class="sip-progress-moving"></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )


def payload(event):
    return event['payload'] if event else {}

def duration(event, key):
    value = payload(event).get(key)
    return f'{value:.2f} s' if isinstance(value, (int, float)) else '—'

def report(event):
    return payload(event).get('validation_report', {})

def issues_view(event):
    issues = report(event).get('issues', [])
    if issues:
        display_issues = [
            {
                key: (
                    value if isinstance(value, str)
                    else json.dumps(value, ensure_ascii=False, default=str)
                )
                for key, value in issue.items()
            }
            for issue in issues
        ]

        st.dataframe(
            display_issues,
            width='stretch',
            height=210,
            hide_index=True
        )
    elif event:
        st.caption('No reported issues.')
    else:
        st.caption('No validation result yet.')

try:
    runtime = get_runtime()
except Exception:
    logger.exception('Runtime startup failed')
    st.error('Unable to start application runtime.')
    st.stop()

st.title('Smart Invoice Processing')
st.caption('SIP870  /  Invoice workspace  /  Modular Monolith')
with st.sidebar:
    st.subheader('Workspace')
    st.caption('Development environment')
    online = runtime.thread.is_alive() and runtime.loop.is_running()
    st.write('🟢 Runtime online' if online else '🔴 Runtime offline')
    st.divider()
    uploaded = st.file_uploader('Upload invoice', type=['pdf','png','jpg','jpeg'])
    st.caption('Single page · Maximum 10 MB')
    busy = bool(st.session_state.get('reception_result')) and not st.session_state.get('execution_terminal', False)
    if st.button('Process invoice', type='primary', width='stretch', disabled=not uploaded or not online or busy):
        st.session_state['execution_terminal'] = False
        st.session_state['document'] = (uploaded.name, uploaded.getvalue())
        try:
            with st.spinner('Submitting invoice…'):
                st.session_state['reception_result'] = runtime.submit_invoice(uploaded.name, uploaded.getvalue()).result(timeout=30)
        except TimeoutError:
            st.session_state['reception_result'] = {'status':'unknown','message':'Submission timed out; processing may still be running.'}
        except Exception:
            logger.exception('Submission failed')
            st.session_state['reception_result'] = {'status':'failed','message':'Unable to submit invoice.'}
        st.rerun()
    if st.button('Clear workspace', width='stretch', disabled=busy):
        for key in list(st.session_state):
            if key in ('reception_result','execution_terminal','document') or key.startswith('review_'):
                del st.session_state[key]
        st.rerun()
    st.divider()
    st.caption('RabbitMQ · Qwen · OpenAI · LangSmith · Salesforce')

@st.fragment(run_every=None if st.session_state.get('execution_terminal', True) else 1)
def workspace():
    result = st.session_state.get('reception_result')
    if not result:
        st.info('Upload an invoice using the sidebar to begin.')
        return
    if result['status'] != 'accepted':
        st.warning(result.get('message','Submission not accepted.'))
        if not st.session_state.get('execution_terminal'):
            st.session_state['execution_terminal'] = True
            st.rerun()
        return
    cid = result['correlation_id']
    execution = runtime.get_execution(cid) or {}
    events = execution.get('events', [])
    def find(*types, attempt=None):
        return next((e for e in reversed(events) if e['event_type'] in types and (attempt is None or payload(e).get('correction_attempt',0)==attempt)), None)
    extracted = find('invoice.extracted')
    initial = find('validation.passed','validation.failed','validation.escalated', attempt=0)
    corrected = find('invoice.corrected')
    final = find('validation.passed','validation.failed','validation.escalated', attempt=1)
    approved = find('validation.passed','invoice.manual_approved','invoice.manual_corrected')
    rejected = find('invoice.manual_rejected')
    escalated = find('validation.escalated')
    escalation_stage = payload(escalated).get('escalation_stage')
    escalation_reason = payload(escalated).get('escalation_reason')
    validation_errored = bool(escalated and escalation_stage == 'validation')
    correction_errored = bool(escalated and escalation_stage == 'correction')
    failure = find('extraction.failed','validation.error','correction.failed','reception.failed')
    integration_started = find('integration.started')
    integration_outcome = find('invoice.integrated', 'integration.failed', 'integration.unknown')
    integrated = bool(integration_outcome and integration_outcome['event_type'] == 'invoice.integrated')
    integration_failed = bool(integration_outcome and integration_outcome['event_type'] == 'integration.failed')
    integration_unknown = bool(integration_outcome and integration_outcome['event_type'] == 'integration.unknown')
    integration_result = payload(integration_outcome).get('integration_result', {})
    initial_pass = bool(initial and initial['event_type']=='validation.passed')
    review = bool(escalated and not approved and not rejected and not failure)
    terminal = bool(integration_outcome or rejected or failure or (review and not st.session_state.get('review_pending_'+cid)))
    current = approved or final or corrected or initial or extracted
    data = payload(current).get('extracted_data', {})
    latest_report = final or initial
    issues = report(latest_report).get('issues', [])
    errors = sum(i.get('severity')=='error' for i in issues)
    warnings = sum(i.get('severity')=='warning' for i in issues)
    status = 'Integrated' if integrated else 'Integration failed' if integration_failed else 'Confirmation required' if integration_unknown else 'Rejected' if rejected else 'Technical failure' if failure else 'Integrating' if integration_started else 'Awaiting integration' if approved else 'Review required' if review else 'Processing'
    cols = st.columns(4)
    for col, label, value in zip(cols, ['Status','AI errors / warnings','Corrections','Invoice total'], [status,f'{errors} / {warnings}',f'{int(bool(corrected))} / 1',str(data.get('total') if data.get('total') is not None else '—')]):
        col.metric(label,value)
    done = 1 + sum(bool(e) for e in (extracted,initial,corrected,final))
    progress = 1.0 if integrated else 0.9 if approved or integration_outcome else min(done/6, 0.8)
    st.progress(progress, text='Invoice processing · '+status)
    correction_skipped = initial_pass or bool(validation_errored and not corrected)
    revalidation_skipped = correction_skipped or correction_errored
    stages = [('Reception','✓'),('Extraction','✓' if extracted else '…'),('Validation','✓' if initial_pass else '!' if initial else '…'),('Correction','—' if correction_skipped else '!' if correction_errored else '✓' if corrected else '…'),('Revalidation','—' if revalidation_skipped else '✓' if final and final['event_type']=='validation.passed' else '!' if final else '…'),('Integration','✓' if integrated else 'Failed' if integration_failed else 'Unknown' if integration_unknown else 'Blocked' if rejected or failure else 'Processing' if integration_started else 'Queued' if approved else 'Pending')]
    active_stage = None
    active_description = ""

    review_pending = st.session_state.get(
        'review_pending_'+cid, False
    )

    if (approved or integration_started) and not (integration_outcome or rejected or failure):
        active_stage = "Integration"
        active_description = (
            "Submitting invoice to Salesforce and waiting for confirmation..."
            if integration_started else "Waiting for the Integration Agent..."
        )
    elif not (approved or rejected or failure or integration_outcome):

        if review and review_pending:
            active_stage = "Manual Review"
            active_description = (
                "Waiting for supervision to confirm "
                "the human decision..."
            )

        elif not review:

            if corrected:
                active_stage = "Revalidation"
                active_description = (
                    "Validating the automatically "
                    "corrected invoice..."
                )

            elif initial:
                active_stage = "Correction"
                active_description = (
                    "Analyzing and correcting "
                    "detected discrepancies..."
                )

            elif extracted:
                active_stage = "Validation"
                active_description = (
                    "Comparing extracted data "
                    "with the original invoice..."
                )

            else:
                active_stage = "Extraction"
                active_description = (
                    "Extracting invoice information "
                    "using the fine-tuned Qwen model..."
                )

    for col, (name, state) in zip(st.columns(6), stages):

        col.caption(name)

        if name == active_stage:

            col.markdown(
                '<span class="sip-active-stage">'
                '● Processing</span>',
                unsafe_allow_html=True
            )

        else:
            col.write(state)

    if active_stage:

        display_processing_indicator(
            active_stage,
            active_description,
            events
        )
    if failure:
        st.error(payload(failure).get('reason','Technical failure'))
    if integrated:
        st.success('Invoice successfully integrated into Salesforce.' if not integration_result.get('duplicate') else 'Invoice already integrated. No duplicate records created.')
        a, b, c, d = st.columns(4)
        a.metric('Salesforce invoice', integration_result.get('invoice_number') or '—')
        b.metric('Line items created', integration_result.get('line_items_created', '—'))
        c.metric('Integration duration', duration(integration_outcome, 'integration_duration_seconds'))
        d.metric('Duplicate', 'Yes' if integration_result.get('duplicate') else 'No')
        record_id = integration_result.get('invoice_record_id')
        if record_id:
            st.caption('Salesforce record ID')
            st.code(record_id, language=None)
            import os
            import re
            base = os.getenv('SALESFORCE_LOGIN_URL', '').rstrip('/')
            if base.startswith('https://') and re.fullmatch(r'[a-zA-Z0-9]{15}(?:[a-zA-Z0-9]{3})?', str(record_id)):
                st.link_button('Open invoice in Salesforce', f'{base}/lightning/r/Invoice__c/{record_id}/view')
    elif integration_failed:
        st.error(integration_result.get('message') or 'Salesforce integration failed.')
    elif integration_unknown:
        st.warning('Salesforce integration could not be confirmed. Verify the invoice in Salesforce before retrying.')
    if integration_outcome:
        with st.expander('Salesforce integration response'):
            st.json(integration_result, expanded=False)
    if rejected:
        st.error('Invoice definitively rejected.')
    review_tab, agents_tab, history_tab = st.tabs(['Invoice review','Agent execution','Event history'])
    with review_tab:
        left,right = st.columns([1,1.15])
        with left:
            st.subheader('Original document')
            with st.container(height=460,border=True):
                document = st.session_state.get('document')
                if document:
                    try:
                        st.image(preview(*document),width='stretch')
                    except Exception:
                        st.caption('Preview unavailable.')
                else:
                    st.caption('Original upload unavailable in this session.')
        with right:
            st.subheader('Invoice data')
            if review and st.session_state.get('review_pending_'+cid):
                st.info('Decision published. Waiting for supervision confirmation…')
            elif review:
                st.warning(escalation_reason or 'Automatic validation did not pass. Manual review is required.')
                st.caption('Human approval overrides AI findings. Edit any field, including line items, in the JSON editor.')
                with st.form('review_form_'+cid):
                    edited = st.text_area('Editable invoice JSON', value=json.dumps(data,indent=2,ensure_ascii=False),height=280,key='review_json_'+cid)
                    comments = st.text_input('Reviewer comments (optional)',key='review_comments_'+cid)
                    confirm = st.checkbox('Confirm definitive rejection',key='review_confirm_'+cid)
                    a,b,c = st.columns(3)
                    approve = a.form_submit_button('Approve original',width='stretch')
                    save = b.form_submit_button('Save & approve',type='primary',width='stretch')
                    reject = c.form_submit_button('Reject',width='stretch')
                if approve or save or reject:
                    try:
                        if reject and not confirm:
                            raise ValueError('Confirm definitive rejection first.')
                        edited_data = json.loads(edited) if save else None
                        decision = 'corrected' if save else 'rejected' if reject else 'approved'
                        runtime.submit_manual_review(cid,decision,edited_data,comments).result(timeout=30)
                        st.session_state['review_pending_'+cid] = True
                        st.session_state['execution_terminal'] = False
                        st.rerun()
                    except Exception as exc:
                        st.error(f'Review not confirmed: {exc}')
                with st.expander('Remaining AI findings'):
                    issues_view(latest_report)
            else:
                with st.container(height=460,border=True):
                    if data:
                        st.write('**Invoice:**',data.get('invoice_number'))
                        st.write('**Supplier:**',(data.get('seller') or {}).get('name') if isinstance(data.get('seller'),dict) else '—')
                        st.write('**Date:**',data.get('invoice_date'))
                        if data.get('items'):
                            st.dataframe(data['items'],height=180,width='stretch',hide_index=True)
                        with st.expander('Complete invoice JSON'):
                            st.json(data)
                    else:
                        st.caption('Waiting for extraction.')
    with agents_tab:
        st.dataframe([{'Agent':n,'Status':s,'Duration':d} for n,s,d in [('Reception','Accepted','—'),('Extraction','Completed' if extracted else 'Pending',duration(extracted,'extraction_duration_seconds')),('Initial validation',report(initial).get('status','Pending'),duration(initial,'validation_duration_seconds')),('Correction','Completed' if corrected else 'Failed' if correction_errored else 'Skipped' if correction_skipped else 'Pending',duration(corrected,'correction_duration_seconds')),('Final validation',report(final).get('status','Skipped' if revalidation_skipped else 'Pending'),duration(final,'validation_duration_seconds')),('Integration',status if integration_outcome or approved or integration_started else 'Pending',duration(integration_outcome,'integration_duration_seconds'))]],width='stretch',hide_index=True)
        with st.expander('Initial validation findings'):
            issues_view(initial)
            st.json(report(initial),expanded=False)
        with st.expander('Final validation findings'):
            issues_view(final)
            st.json(report(final),expanded=False)
        with st.expander('Compare original and corrected data'):
            a,b=st.columns(2)
            with a:
                st.caption('Original extraction'); st.json(payload(extracted).get('extracted_data',{}),expanded=False)
            with b:
                st.caption('Automatic correction'); st.json(payload(corrected).get('extracted_data',{}),expanded=False)
    with history_tab:
        st.dataframe([{'Timestamp':e['timestamp'],'Agent':e['sender'],'Event':e['event_type'],'Attempt':payload(e).get('correction_attempt',0)} for e in events],width='stretch',height=280,hide_index=True)
        st.caption('Correlation ID'); st.code(cid,language=None)
        with st.expander('Reception details'): st.json(result)
        if events:
            selected = st.selectbox('Inspect complete event', range(len(events)), format_func=lambda i: f"{i+1}. {events[i]['event_type']} · {events[i]['timestamp']}", key='event_detail_'+cid)
            with st.container(height=300, border=True):
                st.json(events[selected], expanded=False)
            st.download_button('Export full event history', json.dumps(events, indent=2, ensure_ascii=False, default=str), file_name=f'{cid}-events.json', mime='application/json', key='export_events_'+cid)
    if terminal and not st.session_state.get('execution_terminal'):
        st.session_state['execution_terminal']=True
        st.rerun()

workspace()

with st.expander('Runtime logs — detailed diagnostics', expanded=False):
    @st.fragment(run_every=2)
    def runtime_logs():
        records, total = log_handler.snapshot()
        result = st.session_state.get('reception_result') or {}
        cid = result.get('correlation_id')
        a,b,c = st.columns([1,1,2])
        scope = a.selectbox('Scope', ['Current invoice', 'All runtime logs'], index=0 if cid else 1)
        levels = b.multiselect('Level', ['DEBUG','INFO','WARNING','ERROR','CRITICAL'], default=['DEBUG','INFO','WARNING','ERROR','CRITICAL'])
        query = c.text_input('Search logs', placeholder='Agent, event, message, exception…')
        selected = [r for r in records if (scope != 'Current invoice' or (cid and r['correlation_id']==str(cid))) and r['level'] in levels and query.casefold() in json.dumps(r,default=str).casefold()]
        st.caption(f'{len(selected)} matching records · {len(records)} retained / {total} captured · UTC · Current invoice scope excludes untagged logs.')
        st.dataframe(list(reversed(selected)), width='stretch', height=300, hide_index=True)
        if selected:
            index = st.selectbox('Inspect full log record (oldest first)', range(len(selected)), format_func=lambda i: f"{selected[i]['timestamp']} · {selected[i]['level']} · {selected[i]['logger']}")
            with st.container(height=220,border=True):
                st.json(selected[index], expanded=True)
        st.download_button('Export filtered logs (JSONL)', '\n'.join(json.dumps(r,ensure_ascii=False,default=str) for r in selected), file_name='sip870-runtime.jsonl', mime='application/x-ndjson')
        st.caption('Development diagnostics may contain sensitive data. Export only to authorized locations.')
    runtime_logs()
