import atexit
import logging

import streamlit as st

from src.core.background_runtime import BackgroundRuntime
from src.core.logging_config import configure_logging


# --------------------------------------------------
# Logging configuration
# --------------------------------------------------

configure_logging()

logger = logging.getLogger(__name__)


# --------------------------------------------------
# Streamlit page configuration
# --------------------------------------------------

st.set_page_config(
    page_title="Smart Invoice Processing",
    page_icon="📄",
    layout="wide"
)


# --------------------------------------------------
# Application runtime
# --------------------------------------------------

@st.cache_resource
def get_background_runtime() -> BackgroundRuntime:

    background_runtime = BackgroundRuntime()

    background_runtime.start()

    atexit.register(background_runtime.stop)

    return background_runtime


# --------------------------------------------------
# Page header
# --------------------------------------------------

st.title("Smart Invoice Processing")

st.caption(
    "SIP870 — Agent-Based Invoice Processing System"
)


# --------------------------------------------------
# Initialize the application
# --------------------------------------------------

try:

    background_runtime = get_background_runtime()

except Exception:

    logger.exception("Application initialization failed")

    st.error(
        "Unable to start the application runtime. "
        "Please verify that RabbitMQ is running."
    )

    st.stop()


# --------------------------------------------------
# Application status
# --------------------------------------------------

col1, col2, col3 = st.columns(3)

col1.metric("Module", "Reception")

col2.metric("Environment", "Development")

col3.metric(
    "Runtime",
    "Running"
    if background_runtime.thread.is_alive()
    and background_runtime.loop.is_running()
    else "Stopped"
)

st.divider()


# --------------------------------------------------
# Invoice upload
# --------------------------------------------------

st.subheader("Upload an invoice")

st.write(
    "Upload an invoice to initiate the reception process."
)

st.caption(
    "Supported formats: PDF, PNG, JPG, JPEG. "
    "Maximum size: 10 MB. "
    "PDF documents must contain exactly one page."
)

uploaded_file = st.file_uploader(
    "Select an invoice",
    type=["pdf", "png", "jpg", "jpeg"],
    accept_multiple_files=False
)


# --------------------------------------------------
# Submit invoice to Reception Agent
# --------------------------------------------------

if uploaded_file is not None:

    st.write("**File name:**", uploaded_file.name)

    st.write(
        "**File size:**",
        f"{uploaded_file.size / 1024:.2f} KB"
    )

    if st.button("Process Invoice", type="primary"):

        with st.spinner(
            "Reception Agent is processing the document..."
        ):

            try:

                future = background_runtime.submit_invoice(
                    file_name=uploaded_file.name,
                    file_content=uploaded_file.getvalue()
                )

                result = future.result(timeout=30)

                st.session_state["reception_result"] = result

            except TimeoutError:

                st.session_state["reception_result"] = {
                    "status": "unknown",
                    "message": (
                        "The request timed out. "
                        "Processing may still be running."
                    )
                }

            except Exception:

                logger.exception("Invoice submission failed")

                st.session_state["reception_result"] = {
                    "status": "failed",
                    "message": "Unable to process the invoice."
                }


# --------------------------------------------------
# Display Reception Agent result
# --------------------------------------------------

result = st.session_state.get("reception_result")

if result:

    st.divider()

    st.subheader("Reception Agent Result")

    if result["status"] == "accepted":

        st.success(result["message"])

        st.write(
            "**File name:**",
            result["file_name"]
        )

        st.write("**Technical validation:** Passed")

        st.write("**Temporary storage:** Completed")

        st.write("**Correlation ID:**")

        st.code(
            result["correlation_id"],
            language=None
        )

        st.write("**SHA-256 fingerprint:**")

        st.code(
            result["file_hash"],
            language=None
        )

        st.write("**Storage key:**")

        st.code(
            result["storage_key"],
            language=None
        )

        st.write(
            "**Event published:**",
            result.get("event_published", "None")
        )

        st.info(
            "Salesforce duplicate verification is currently mocked."
        )

    elif result["status"] in ("rejected", "unknown"):

        st.warning(result["message"])

    else:

        st.error(result["message"])

    with st.expander("View Reception Agent Response"):

        st.json(result)

    if st.button("Clear Result"):

        st.session_state.pop("reception_result", None)

        st.rerun()


# --------------------------------------------------
# Footer
# --------------------------------------------------

st.divider()

st.caption(
    "SIP870 | Modular Monolith | Event-Driven Agent Architecture"
)