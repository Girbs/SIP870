import atexit
import logging

import streamlit as st

from src.core.background_runtime import BackgroundRuntime
from src.core.logging_config import configure_logging

configure_logging()
logger = logging.getLogger(__name__)

st.set_page_config(
    page_title="Smart Invoice Processing",
    page_icon="📄",
    layout="wide"
)


@st.cache_resource
def get_background_runtime():
    runtime = BackgroundRuntime()
    runtime.start()
    atexit.register(runtime.stop)
    return runtime


st.title("Smart Invoice Processing")
st.caption("SIP870 — Agent-Based Invoice Processing System")

try:
    background_runtime = get_background_runtime()
except Exception:
    logger.exception("Application initialization failed")
    st.error("Unable to start the application runtime.")
    st.stop()


col1, col2, col3 = st.columns(3)

col1.metric("Architecture", "Modular Monolith")
col2.metric("Environment", "Development")
col3.metric(
    "Runtime",
    "Running"
    if background_runtime.thread.is_alive()
    and background_runtime.loop.is_running()
    else "Stopped"
)

st.divider()

st.subheader("Upload an invoice")

st.caption(
    "Supported formats: PDF, PNG, JPG, JPEG. "
    "Maximum size: 10 MB. Single-page PDF only."
)

uploaded_file = st.file_uploader(
    "Select an invoice",
    type=["pdf", "png", "jpg", "jpeg"],
    accept_multiple_files=False
)

if uploaded_file is not None:

    st.write("**File name:**", uploaded_file.name)
    st.write(
        "**File size:**",
        f"{uploaded_file.size / 1024:.2f} KB"
    )

    if st.button("Process Invoice", type="primary"):

        st.session_state.pop("reception_result", None)

        with st.spinner("Submitting invoice..."):

            try:
                future = background_runtime.submit_invoice(
                    file_name=uploaded_file.name,
                    file_content=uploaded_file.getvalue()
                )

                st.session_state["reception_result"] = (
                    future.result(timeout=30)
                )

            except TimeoutError:
                st.session_state["reception_result"] = {
                    "status": "unknown",
                    "message": "Submission timed out. Processing may still be running."
                }

            except Exception:
                logger.exception("Invoice submission failed")

                st.session_state["reception_result"] = {
                    "status": "failed",
                    "message": "Unable to submit invoice."
                }


@st.fragment(run_every=1)
def display_execution():

    result = st.session_state.get("reception_result")

    if not result:
        return

    st.divider()
    st.subheader("Execution Timeline")

    if result["status"] != "accepted":
        st.warning(result["message"])
        return

    correlation_id = result["correlation_id"]

    execution = background_runtime.get_execution(
        correlation_id
    )

    events = execution["events"] if execution else []

    events_by_type = {
        event["event_type"]: event
        for event in events
    }

    latest_event = (
        execution["latest_event"]["event_type"]
        if execution and execution["latest_event"]
        else "invoice.received"
    )

    extraction = events_by_type.get("invoice.extracted")

    validation = (
        events_by_type.get("validation.passed")
        or events_by_type.get("validation.failed")
        or events_by_type.get("validation.escalated")
    )

    extraction_error = events_by_type.get(
        "extraction.failed"
    )

    validation_error = events_by_type.get(
        "validation.error"
    )

    terminal_events = {
        "validation.passed",
        "validation.failed",
        "validation.escalated",
        "validation.error",
        "extraction.failed",
        "reception.failed",
        "invoice.rejected"
    }

    completed_stages = 1

    if extraction:
        completed_stages += 1

    if validation:
        completed_stages += 1

    st.progress(
        completed_stages / 3,
        text=f"{completed_stages} of 3 stages completed"
    )

    if latest_event == "validation.passed":
        st.success("Processing completed — invoice validated.")

    elif latest_event == "validation.failed":
        st.warning("Processing completed — correction required.")

    elif latest_event == "validation.escalated":
        st.warning("Processing completed — manual review required.")

    elif latest_event in terminal_events:
        st.error("Processing stopped due to a failure.")

    else:
        st.info("Invoice processing is in progress...")


    # Reception Agent

    with st.container(border=True):

        st.markdown("#### 1. Reception Agent")
        st.success("Completed")

        st.caption(
            "Document validation, fingerprint generation "
            "and temporary storage."
        )

        st.caption("Duplicate verification: mocked")


    # Extraction Agent

    with st.container(border=True):

        st.markdown("#### 2. Extraction Agent")

        if extraction_error:

            st.error("Extraction failed")

            st.write(
                extraction_error["payload"].get(
                    "reason",
                    "Unable to extract invoice data."
                )
            )

        elif extraction:

            st.success("Completed")

            payload = extraction["payload"]

            duration = payload.get(
                "extraction_duration_seconds"
            )

            if duration is not None:
                st.caption(f"Duration: {duration:.3f} seconds")

            with st.expander("View extracted invoice JSON"):
                st.json(
                    payload.get("extracted_data", {})
                )

        else:
            st.info("Waiting for extraction result...")


    # Validation Agent

    with st.container(border=True):

        st.markdown("#### 3. Validation Agent")

        if validation_error:

            st.error("Technical validation error")

            st.write(
                validation_error["payload"].get(
                    "reason",
                    "Unable to complete validation."
                )
            )

        elif validation:

            payload = validation["payload"]

            report = payload.get(
                "validation_report", {}
            )

            issues = report.get("issues", [])

            if report.get("status") == "passed":
                st.success("Validation passed")
            else:
                st.warning("Validation failed")

            col1, col2 = st.columns(2)

            col1.metric("Issues detected", len(issues))

            duration = payload.get(
                "validation_duration_seconds"
            )

            col2.metric(
                "Duration",
                f"{duration:.2f} s"
                if duration is not None
                else "N/A"
            )

            if issues:
                with st.expander(
                    "View validation issues",
                    expanded=True
                ):
                    st.dataframe(
                        issues,
                        use_container_width=True,
                        hide_index=True
                    )

            with st.expander("View validation report"):
                st.json(report)

        elif extraction_error:
            st.caption("Not executed — extraction failed.")

        elif extraction:
            st.info("Waiting for validation result...")

        else:
            st.caption("Waiting for extraction.")


    # Future agents

    with st.container(border=True):
        st.markdown("#### 4. Correction Agent")
        st.caption("Not implemented yet.")

    with st.container(border=True):
        st.markdown("#### 5. Integration Agent")
        st.caption("Not implemented yet.")


    # Event history

    st.subheader("Event History")

    if events:

        st.dataframe(
            [
                {
                    "Timestamp": event["timestamp"],
                    "Agent": event["sender"],
                    "Event": event["event_type"]
                }
                for event in events
            ],
            use_container_width=True,
            hide_index=True
        )

    with st.expander("Execution details"):
        st.write("Correlation ID")
        st.code(correlation_id, language=None)
        st.write("Latest event:", latest_event)
        st.json(result)

    if st.button("Clear Result"):
        st.session_state.pop("reception_result", None)
        st.rerun()


display_execution()

st.divider()

st.caption(
    "SIP870 | Modular Monolith | "
    "Event-Driven Agent Architecture"
)
