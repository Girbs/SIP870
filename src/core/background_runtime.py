import asyncio
import logging
import threading

from concurrent.futures import Future

from src.core.bootstrap import create_application


logger = logging.getLogger(__name__)


class BackgroundRuntime:

    def __init__(self):

        self.loop = asyncio.new_event_loop()

        self.runtime = None
        self.reception_agent = None

        self.startup_future = Future()

        self.thread = threading.Thread(
            target=self._run,
            name="sip870-runtime",
            daemon=True
        )

    def _run(self):

        asyncio.set_event_loop(self.loop)

        try:

            (
                self.runtime,
                self.reception_agent,
                self.supervision_service
            ) = create_application()

            self.loop.run_until_complete(
                self.runtime.start()
            )

            self.startup_future.set_result(True)

            logger.info("Background runtime started")

            self.loop.run_forever()

        except Exception as error:

            if not self.startup_future.done():
                self.startup_future.set_exception(error)

            logger.exception("Background runtime failed")

        finally:

            if self.runtime and self.runtime.is_running:

                self.loop.run_until_complete(
                    self.runtime.stop()
                )

            self.loop.close()

            logger.info("Background runtime stopped")

    def start(self):

        self.thread.start()

        self.startup_future.result(timeout=30)

    def submit_invoice(
        self,
        file_name: str,
        file_content: bytes
    ) -> Future:

        if not self.loop.is_running():
            raise RuntimeError(
                "Background runtime is not running."
            )

        return asyncio.run_coroutine_threadsafe(
            self.reception_agent.receive_invoice(
                file_name=file_name,
                file_content=file_content
            ),
            self.loop
        )

    def stop(self):

        if self.loop.is_running():

            self.loop.call_soon_threadsafe(
                self.loop.stop
            )

        self.thread.join(timeout=10)

    def get_execution(self, correlation_id: str):
        return self.supervision_service.get_execution(
            correlation_id
        )


    def submit_manual_review(
        self,
        correlation_id,
        decision,
        edited_data=None,
        comments=""
    ):
        import asyncio

        if not self.loop.is_running():
            raise RuntimeError("Application runtime is not running.")

        return asyncio.run_coroutine_threadsafe(
            self._process_manual_review(
                correlation_id,
                decision,
                edited_data,
                comments
            ),
            self.loop
        )

    async def _process_manual_review(
        self,
        correlation_id,
        decision,
        edited_data=None,
        comments=""
    ):
        import asyncio
        import logging

        from copy import deepcopy
        from uuid import UUID

        from src.communication.message import AgentMessage
        from src.modules.correction.correction_service import CorrectionService

        logger = logging.getLogger(__name__)

        if not hasattr(self, "_manual_review_lock"):
            self._manual_review_lock = asyncio.Lock()
            self._manual_review_decisions = set()

        correlation_id = str(UUID(str(correlation_id)))

        async with self._manual_review_lock:

            execution = self.get_execution(correlation_id)

            if not execution:
                raise ValueError("Invoice execution not found.")

            events = execution["events"]

            decision_events = {
                "invoice.manual_approved",
                "invoice.manual_corrected",
                "invoice.manual_rejected"
            }

            if (
                correlation_id in self._manual_review_decisions
                or any(
                    event["event_type"] in decision_events
                    for event in events
                )
            ):
                raise ValueError(
                    "A final manual decision already exists."
                )

            escalation = next(
                (
                    event for event in reversed(events)
                    if event["event_type"] == "validation.escalated"
                ),
                None
            )

            if escalation is None:
                raise ValueError(
                    "This invoice is not awaiting manual review."
                )

            payload = deepcopy(escalation["payload"])
            original_data = payload["extracted_data"]

            event_types = {
                "approved": "invoice.manual_approved",
                "corrected": "invoice.manual_corrected",
                "rejected": "invoice.manual_rejected"
            }

            if decision not in event_types:
                raise ValueError("Invalid manual review decision.")

            if decision == "corrected":

                if not isinstance(edited_data, dict):
                    raise ValueError(
                        "Corrected invoice must be a JSON object."
                    )

                CorrectionService(
                    openai_client=None
                ).validate_structure(
                    original_data,
                    edited_data
                )

                payload["extracted_data"] = deepcopy(edited_data)

            event_type = event_types[decision]

            payload.update({
                "approval_source": "human",
                "reviewer": "prototype_user",
                "decision": decision,
                "reviewer_comments": comments,
                "manual_correction": decision == "corrected",
                "manual_review_status": (
                    "rejected"
                    if decision == "rejected"
                    else "approved"
                ),
                "approved_for_integration": decision != "rejected"
            })

            message = AgentMessage(
                correlation_id=UUID(correlation_id),
                event_type=event_type,
                sender="manual_reviewer",
                payload=payload
            )

            log_context = {
                "correlation_id": correlation_id,
                "agent": "manual_reviewer",
                "event_type": event_type
            }

            logger.info(
                "Manual review decision submitted: %s",
                decision,
                extra=log_context
            )

            try:
                await self.runtime.event_bus.publish(message)

            except Exception:
                logger.exception(
                    "Manual review publication failed",
                    extra=log_context
                )
                raise

            self._manual_review_decisions.add(correlation_id)

            logger.info(
                "Manual review decision published successfully: %s",
                decision,
                extra=log_context
            )

            return {
                "status": "published",
                "decision": decision,
                "event_type": event_type,
                "correlation_id": correlation_id
            }
