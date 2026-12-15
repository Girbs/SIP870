import unittest

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

from src.communication.event_bus import EventBus
from src.communication.message import AgentMessage

from src.core.background_runtime import BackgroundRuntime

from src.modules.correction.correction_agent import CorrectionAgent
from src.modules.integration.integration_service import IntegrationService
from src.modules.supervision.supervision_service import SupervisionService
from src.modules.validation.escalation import (
    build_escalation_payload,
    build_validation_failure_payload
)
from src.modules.validation.validation_agent import ValidationAgent
from src.modules.validation.validation_models import (
    ValidationIssue,
    ValidationReport
)


class InMemoryEventBus(EventBus):

    def __init__(self):
        self.published: list[AgentMessage] = []

    async def connect(self) -> None:
        pass

    async def publish(self, message: AgentMessage) -> None:
        self.published.append(message)

    async def subscribe(self, queue_name, routing_key, handler) -> None:
        pass

    async def disconnect(self) -> None:
        pass


class StubStorage:

    def read(self, storage_key: str) -> bytes:
        return b"invoice"


class StubExtractionService:

    def prepare_image(self, storage_key: str, file_content: bytes):
        return object()


class StubValidationService:

    def __init__(self, report=None, error=None, outcomes=None):
        self.report = report
        self.error = error

        # Successive outcomes (a report or an exception) returned by
        # successive validations of the same invoice.
        self.outcomes = list(outcomes) if outcomes else None

    async def validate_invoice(
        self,
        image,
        extracted_data,
        correction_attempt=0
    ):
        if self.outcomes is not None:

            outcome = self.outcomes.pop(0)

            if isinstance(outcome, Exception):
                raise outcome

            return outcome

        if self.error:
            raise self.error

        return self.report


class StubCorrectionService:

    def __init__(self, error=None):
        self.error = error

    async def correct_invoice(
        self,
        image,
        extracted_data,
        validation_report
    ):
        if self.error:
            raise self.error

        return deepcopy(extracted_data)


def invoice_data() -> dict:

    return {
        "invoice_number": "INV-001",
        "invoice_date": "2025-01-31",
        "seller": {
            "name": "Acme Ltd",
            "address": None,
            "email": None,
            "tax_id": None
        },
        "bill_to": {
            "name": "Client",
            "address": None,
            "phone": None,
            "email": None,
            "tax_id": None
        },
        "subtotal": 100.0,
        "tax": 20.0,
        "total": 120.0,
        "payment_details": {
            "bank_name": None,
            "branch_name": None,
            "account_number": None,
            "swift_code": None
        },
        "items": [
            {
                "id": "1",
                "item_name": "Widget",
                "quantity": 2,
                "unit_price": 50.0,
                "subtotal": 100.0
            }
        ]
    }


def base_payload(**overrides) -> dict:

    payload = {
        "file_name": "invoice.pdf",
        "file_hash": "hash-123",
        "storage_key": "invoice.pdf",
        "extracted_data": invoice_data(),
        "correction_attempt": 0
    }

    payload.update(overrides)

    return payload


def failed_report(correction_attempt: int = 0) -> ValidationReport:

    return ValidationReport(
        status="failed",
        correction_attempt=correction_attempt,
        issues=[
            ValidationIssue(
                field="total",
                code="INCORRECT_VALUE",
                message="Total differs from the invoice.",
                source="ai",
                extracted_value=120.0,
                expected_value=125.0
            )
        ]
    )


def make_validation_agent(bus, validation_service) -> ValidationAgent:

    return ValidationAgent(
        event_bus=bus,
        validation_service=validation_service,
        extraction_service=StubExtractionService(),
        storage=StubStorage()
    )


def make_correction_agent(bus, correction_service) -> CorrectionAgent:

    return CorrectionAgent(
        event_bus=bus,
        correction_service=correction_service,
        extraction_service=StubExtractionService(),
        storage=StubStorage()
    )


def incoming(event_type: str, payload: dict, correlation_id=None):

    return AgentMessage(
        correlation_id=correlation_id or uuid4(),
        event_type=event_type,
        sender="test",
        payload=payload
    )


async def run_pipeline(
    bus,
    validation_agent,
    correction_agent,
    payload,
    correlation_id=None
):
    """
    Route events between the Validation and Correction agents the way
    the event bus does, and return the event types in publication order.
    """

    routes = {
        "invoice.extracted": validation_agent,
        "invoice.corrected": validation_agent,
        "validation.failed": correction_agent
    }

    pending = [
        incoming("invoice.extracted", payload, correlation_id)
    ]

    while pending:

        message = pending.pop(0)

        agent = routes.get(message.event_type)

        if agent is None:
            continue

        published_before = len(bus.published)

        await agent.handle_message(message)

        pending.extend(bus.published[published_before:])

    return [m.event_type for m in bus.published]


class ValidationEscalationTests(unittest.IsolatedAsyncioTestCase):

    async def test_validation_technical_error_is_sent_to_correction(self):

        bus = InMemoryEventBus()

        agent = make_validation_agent(
            bus,
            StubValidationService(error=ValueError("Malformed AI issue"))
        )

        await agent.handle_message(
            incoming("invoice.extracted", base_payload())
        )

        # A validation error is treated like a failed validation: the
        # invoice goes to Correction, not to a human reviewer.
        self.assertEqual(
            [m.event_type for m in bus.published],
            ["validation.failed"]
        )

        payload = bus.published[0].payload

        self.assertEqual(payload["validation_error_type"], "ValueError")
        self.assertEqual(payload["correction_attempt"], 0)
        self.assertNotIn("escalation_stage", payload)

        # Everything Correction needs is preserved.
        self.assertEqual(payload["file_hash"], "hash-123")
        self.assertEqual(payload["storage_key"], "invoice.pdf")
        self.assertEqual(payload["extracted_data"], invoice_data())

        report = payload["validation_report"]

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["correction_attempt"], 0)
        self.assertEqual(report["issues"][0]["source"], "system")
        self.assertEqual(report["issues"][0]["code"], "VALIDATION_ERROR")

    async def test_validation_error_without_document_is_escalated(self):

        bus = InMemoryEventBus()

        agent = make_validation_agent(
            bus,
            StubValidationService(error=ValueError("boom"))
        )

        payload = base_payload()
        del payload["storage_key"]

        await agent.handle_message(incoming("invoice.extracted", payload))

        # Correction needs the stored document (a missing storage key
        # makes validation fail too): go to a human directly.
        self.assertEqual(
            [m.event_type for m in bus.published],
            ["validation.escalated"]
        )

        escalation = bus.published[0].payload

        self.assertEqual(escalation["escalation_stage"], "validation")
        self.assertEqual(
            escalation["escalation_reason_code"],
            "VALIDATION_ERROR"
        )
        self.assertEqual(escalation["escalation_error_type"], "KeyError")
        self.assertEqual(escalation["extracted_data"], invoice_data())

        report = escalation["validation_report"]

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["issues"][0]["source"], "system")

    async def test_validation_error_during_revalidation_is_escalated(self):

        bus = InMemoryEventBus()

        agent = make_validation_agent(
            bus,
            StubValidationService(error=TimeoutError("OpenAI timeout"))
        )

        await agent.handle_message(
            incoming(
                "invoice.corrected",
                base_payload(correction_attempt=1)
            )
        )

        self.assertEqual(
            [m.event_type for m in bus.published],
            ["validation.escalated"]
        )

        payload = bus.published[0].payload

        self.assertEqual(payload["correction_attempt"], 1)
        self.assertEqual(
            payload["validation_report"]["correction_attempt"],
            1
        )

    async def test_validation_error_without_data_stays_terminal(self):

        bus = InMemoryEventBus()

        agent = make_validation_agent(
            bus,
            StubValidationService(error=ValueError("boom"))
        )

        payload = base_payload()
        del payload["extracted_data"]

        await agent.handle_message(incoming("invoice.extracted", payload))

        self.assertEqual(
            [m.event_type for m in bus.published],
            ["validation.error"]
        )

    async def test_regular_validation_outcomes_are_unchanged(self):

        cases = [
            ("passed", 0, "validation.passed"),
            ("failed", 0, "validation.failed"),
            ("failed", 1, "validation.escalated")
        ]

        for status, attempt, expected in cases:

            with self.subTest(status=status, attempt=attempt):

                bus = InMemoryEventBus()

                report = (
                    ValidationReport(status="passed")
                    if status == "passed"
                    else failed_report(attempt)
                )

                agent = make_validation_agent(
                    bus,
                    StubValidationService(report=report)
                )

                await agent.handle_message(
                    incoming(
                        "invoice.extracted",
                        base_payload(correction_attempt=attempt)
                    )
                )

                self.assertEqual(
                    [m.event_type for m in bus.published],
                    [expected]
                )



class CorrectionEscalationTests(unittest.IsolatedAsyncioTestCase):

    async def test_correction_error_is_escalated_with_findings(self):

        bus = InMemoryEventBus()

        agent = make_correction_agent(
            bus,
            StubCorrectionService(
                error=ValueError("Correction modified the invoice schema.")
            )
        )

        report = failed_report().model_dump(mode="json")

        await agent.handle_message(
            incoming(
                "validation.failed",
                base_payload(validation_report=report)
            )
        )

        self.assertEqual(
            [m.event_type for m in bus.published],
            ["validation.escalated"]
        )

        payload = bus.published[0].payload

        self.assertEqual(payload["escalation_stage"], "correction")
        self.assertEqual(
            payload["escalation_reason_code"],
            "CORRECTION_ERROR"
        )

        # The real validation findings are kept for the reviewer.
        self.assertEqual(payload["validation_report"], report)
        self.assertEqual(payload["extracted_data"], invoice_data())

    async def test_correction_error_without_data_stays_terminal(self):

        bus = InMemoryEventBus()

        agent = make_correction_agent(
            bus,
            StubCorrectionService(error=ValueError("boom"))
        )

        await agent.handle_message(
            incoming(
                "validation.failed",
                {
                    "storage_key": "invoice.pdf",
                    "validation_report": failed_report().model_dump(
                        mode="json"
                    )
                }
            )
        )

        self.assertEqual(
            [m.event_type for m in bus.published],
            ["correction.failed"]
        )

    async def test_successful_correction_is_unchanged(self):

        bus = InMemoryEventBus()

        agent = make_correction_agent(bus, StubCorrectionService())

        await agent.handle_message(
            incoming(
                "validation.failed",
                base_payload(
                    validation_report=failed_report().model_dump(mode="json")
                )
            )
        )

        self.assertEqual(
            [m.event_type for m in bus.published],
            ["invoice.corrected"]
        )

        self.assertNotIn("validation_report", bus.published[0].payload)


class EscalationPayloadTests(unittest.TestCase):

    def test_validation_failure_payload_goes_to_correction(self):

        payload = build_validation_failure_payload(
            payload=base_payload(correction_attempt="abc"),
            reason_code="VALIDATION_ERROR",
            reason="Validation failed.",
            error=ValueError("boom")
        )

        self.assertEqual(payload["validation_error_type"], "ValueError")
        self.assertEqual(payload["validation_report"]["status"], "failed")
        self.assertEqual(
            payload["validation_report"]["correction_attempt"],
            0
        )

    def test_invoice_without_data_or_document_cannot_be_corrected(self):

        cases = [
            base_payload(extracted_data=None),
            base_payload(extracted_data={}),
            base_payload(storage_key=None),
            base_payload(storage_key="")
        ]

        for payload in cases:

            with self.subTest(payload=payload):

                self.assertIsNone(
                    build_validation_failure_payload(
                        payload=payload,
                        reason_code="VALIDATION_ERROR",
                        reason="Validation failed."
                    )
                )

    def test_validation_failure_input_payload_is_not_modified(self):

        payload = base_payload()
        snapshot = deepcopy(payload)

        build_validation_failure_payload(
            payload=payload,
            reason_code="VALIDATION_ERROR",
            reason="Validation failed."
        )

        self.assertEqual(payload, snapshot)

    def test_invalid_correction_attempt_defaults_to_zero(self):

        payload = build_escalation_payload(
            payload=base_payload(correction_attempt="abc"),
            stage="validation",
            reason_code="VALIDATION_ERROR",
            reason="Validation failed."
        )

        self.assertEqual(
            payload["validation_report"]["correction_attempt"],
            0
        )

    def test_empty_invoice_data_is_not_reviewable(self):

        for extracted_data in (None, {}, "text", []):

            with self.subTest(extracted_data=extracted_data):

                self.assertIsNone(
                    build_escalation_payload(
                        payload=base_payload(extracted_data=extracted_data),
                        stage="validation",
                        reason_code="VALIDATION_ERROR",
                        reason="Validation failed."
                    )
                )

    def test_input_payload_is_not_modified(self):

        payload = base_payload()
        snapshot = deepcopy(payload)

        build_escalation_payload(
            payload=payload,
            stage="validation",
            reason_code="VALIDATION_ERROR",
            reason="Validation failed."
        )

        self.assertEqual(payload, snapshot)



class PipelineRoutingTests(unittest.IsolatedAsyncioTestCase):
    """
    End-to-end routing between Validation, Correction, manual review
    and Integration. A failure never goes straight to a human: it is
    corrected automatically first.
    """

    def build(self, validation_service, correction_service=None):

        bus = InMemoryEventBus()

        validation_agent = make_validation_agent(bus, validation_service)

        correction_agent = make_correction_agent(
            bus,
            correction_service or StubCorrectionService()
        )

        return bus, validation_agent, correction_agent

    async def run_flow(self, validation_service, correction_service=None):

        bus, validation_agent, correction_agent = self.build(
            validation_service,
            correction_service
        )

        events = await run_pipeline(
            bus,
            validation_agent,
            correction_agent,
            base_payload()
        )

        return bus, events

    async def test_validation_error_then_correction_then_revalidation_passes(self):

        bus, events = await self.run_flow(
            StubValidationService(
                outcomes=[
                    ValueError("Malformed AI issue"),
                    ValidationReport(status="passed", correction_attempt=1)
                ]
            )
        )

        # No human is involved: the corrected invoice is approved and
        # handed to Integration.
        self.assertEqual(
            events,
            [
                "validation.failed",
                "invoice.corrected",
                "validation.passed"
            ]
        )

        request = IntegrationService(
            salesforce_gateway=None
        ).build_request(bus.published[-1])

        self.assertEqual(request["approval_source"], "ai")
        self.assertEqual(request["correction_attempt"], 1)

    async def test_failed_validation_then_correction_then_revalidation_passes(self):

        bus, events = await self.run_flow(
            StubValidationService(
                outcomes=[
                    failed_report(0),
                    ValidationReport(status="passed", correction_attempt=1)
                ]
            )
        )

        self.assertEqual(
            events,
            [
                "validation.failed",
                "invoice.corrected",
                "validation.passed"
            ]
        )

    async def test_failed_revalidation_goes_to_human_after_correction(self):

        bus, events = await self.run_flow(
            StubValidationService(
                outcomes=[failed_report(0), failed_report(1)]
            )
        )

        self.assertEqual(
            events,
            [
                "validation.failed",
                "invoice.corrected",
                "validation.escalated"
            ]
        )

        # The human sees the findings that remain after correction.
        escalation = bus.published[-1].payload

        self.assertEqual(escalation["correction_attempt"], 1)
        self.assertEqual(
            escalation["validation_report"]["issues"][0]["code"],
            "INCORRECT_VALUE"
        )

    async def test_revalidation_error_goes_to_human_after_correction(self):

        bus, events = await self.run_flow(
            StubValidationService(
                outcomes=[failed_report(0), TimeoutError("OpenAI timeout")]
            )
        )

        self.assertEqual(
            events,
            [
                "validation.failed",
                "invoice.corrected",
                "validation.escalated"
            ]
        )

        escalation = bus.published[-1].payload

        self.assertEqual(escalation["escalation_stage"], "validation")
        self.assertEqual(escalation["correction_attempt"], 1)
    async def test_correction_error_goes_to_human(self):

        bus, events = await self.run_flow(
            StubValidationService(outcomes=[failed_report(0)]),
            StubCorrectionService(error=ValueError("Correction failed."))
        )

        self.assertEqual(
            events,
            ["validation.failed", "validation.escalated"]
        )

        self.assertEqual(
            bus.published[-1].payload["escalation_stage"],
            "correction"
        )

    async def test_validation_error_then_correction_error_goes_to_human(self):

        bus, events = await self.run_flow(
            StubValidationService(error=ValueError("boom")),
            StubCorrectionService(error=ValueError("Correction failed."))
        )

        self.assertEqual(
            events,
            ["validation.failed", "validation.escalated"]
        )

        escalation = bus.published[-1].payload

        self.assertEqual(escalation["escalation_stage"], "correction")

        # The human still sees why the invoice needs a review.
        self.assertEqual(
            escalation["validation_report"]["issues"][0]["code"],
            "VALIDATION_ERROR"
        )

    async def test_automatic_correction_runs_only_once(self):

        bus, events = await self.run_flow(
            StubValidationService(error=ValueError("boom"))
        )

        # Validation keeps failing: one correction, then a human.
        self.assertEqual(
            events,
            [
                "validation.failed",
                "invoice.corrected",
                "validation.escalated"
            ]
        )

        # The first attempt's technical findings must not leak into
        # the corrected invoice.
        self.assertNotIn("validation_error_type", bus.published[1].payload)

    async def test_escalation_is_not_integrated_before_human_approval(self):

        bus, events = await self.run_flow(
            StubValidationService(
                outcomes=[failed_report(0), failed_report(1)]
            )
        )

        escalation = bus.published[-1]

        self.assertEqual(escalation.event_type, "validation.escalated")

        self.assertNotIn(
            "validation.escalated",
            IntegrationService.APPROVAL_EVENTS
        )

        with self.assertRaises(ValueError):

            IntegrationService(
                salesforce_gateway=None
            ).build_request(escalation)





class ManualReviewHandOffTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):

        self.bus = InMemoryEventBus()
        self.supervision = SupervisionService()

        self.runtime = BackgroundRuntime()
        self.runtime.supervision_service = self.supervision
        self.runtime.runtime = SimpleNamespace(event_bus=self.bus)

        # The runtime thread is never started in these tests.
        self.runtime.loop.close()

    async def escalate_validation_error(self):

        correlation_id = uuid4()

        # Validation keeps failing: the invoice is corrected
        # automatically, fails again and only then reaches a human.
        events = await run_pipeline(
            self.bus,
            make_validation_agent(
                self.bus,
                StubValidationService(error=ValueError("boom"))
            ),
            make_correction_agent(self.bus, StubCorrectionService()),
            base_payload(),
            correlation_id
        )

        self.assertEqual(events[-1], "validation.escalated")

        for message in self.bus.published:
            self.supervision.process_event(message)

        self.bus.published.clear()

        return correlation_id

    async def test_human_correction_is_accepted_by_integration(self):

        correlation_id = await self.escalate_validation_error()

        edited = invoice_data()
        edited["total"] = 125.0

        result = await self.runtime._process_manual_review(
            correlation_id,
            "corrected",
            edited,
            "Total fixed manually."
        )

        self.assertEqual(result["event_type"], "invoice.manual_corrected")

        message = self.bus.published[-1]

        self.assertEqual(message.event_type, "invoice.manual_corrected")
        self.assertEqual(message.correlation_id, correlation_id)
        self.assertEqual(message.payload["extracted_data"]["total"], 125.0)
        self.assertEqual(message.payload["approval_source"], "human")

        # The Integration module accepts the human-reviewed invoice.
        request = IntegrationService(
            salesforce_gateway=None
        ).build_request(message)

        self.assertEqual(request["approval_source"], "human")
        self.assertEqual(request["document_hash"], "hash-123")
        self.assertEqual(request["invoice"]["total"], 125.0)

    async def test_human_approval_is_accepted_by_integration(self):

        correlation_id = await self.escalate_validation_error()

        await self.runtime._process_manual_review(
            correlation_id,
            "approved"
        )

        message = self.bus.published[-1]

        self.assertEqual(message.event_type, "invoice.manual_approved")

        request = IntegrationService(
            salesforce_gateway=None
        ).build_request(message)

        self.assertEqual(request["invoice"], invoice_data())

    async def test_only_one_final_decision_is_accepted(self):

        correlation_id = await self.escalate_validation_error()

        await self.runtime._process_manual_review(
            correlation_id,
            "approved"
        )

        with self.assertRaises(ValueError):

            await self.runtime._process_manual_review(
                correlation_id,
                "rejected"
            )


if __name__ == "__main__":
    unittest.main()

