import asyncio
import logging
import os

import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class SalesforceGateway:

    def __init__(self):
        self.login_url = os.getenv(
            "SALESFORCE_LOGIN_URL", ""
        ).rstrip("/")

        self.consumer_key = os.getenv(
            "SALESFORCE_CONSUMER_KEY"
        )

        self.consumer_secret = os.getenv(
            "SALESFORCE_CONSUMER_SECRET"
        )

        self.invoice_endpoint = os.getenv(
            "SALESFORCE_INVOICE_ENDPOINT",
            "/services/apexrest/invoices"
        )

        self.timeout = float(
            os.getenv("SALESFORCE_TIMEOUT", "30")
        )

        if not all([
            self.login_url,
            self.consumer_key,
            self.consumer_secret
        ]):
            raise ValueError(
                "Missing Salesforce configuration."
            )

        self._access_token = None
        self._instance_url = None
        self._auth_lock = asyncio.Lock()

    async def authenticate(
        self,
        rejected_token=None
    ) -> str:

        async with self._auth_lock:

            if (
                self._access_token
                and self._access_token != rejected_token
            ):
                return self._access_token

            token_url = (
                f"{self.login_url}/services/oauth2/token"
            )

            async with httpx.AsyncClient(
                timeout=self.timeout
            ) as client:

                response = await client.post(
                    token_url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self.consumer_key,
                        "client_secret": self.consumer_secret
                    }
                )

                response.raise_for_status()

                result = response.json()

                self._access_token = result["access_token"]
                self._instance_url = result[
                    "instance_url"
                ].rstrip("/")

                logger.info(
                    "Salesforce authentication successful"
                )

                return self._access_token

    async def request(
        self,
        method: str,
        endpoint: str,
        payload: dict | None = None
    ) -> httpx.Response:

        token = await self.authenticate()

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            for attempt in range(2):

                url = f"{self._instance_url}{endpoint}"

                response = await client.request(
                    method=method,
                    url=url,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                        "Accept": "application/json"
                    },
                    json=payload
                )

                if response.status_code == 401 and attempt == 0:

                    logger.warning(
                        "Salesforce token rejected. "
                        "Authenticating again."
                    )

                    token = await self.authenticate(
                        rejected_token=token
                    )

                    continue

                return response

        raise RuntimeError(
            "Salesforce request could not be completed."
        )

    async def create_invoice(
        self,
        payload: dict
    ) -> httpx.Response:

        return await self.request(
            method="POST",
            endpoint=self.invoice_endpoint,
            payload=payload
        )
