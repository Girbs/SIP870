
from io import BytesIO
from pathlib import Path
import hashlib

from PIL import Image
from pypdf import PdfReader


class DocumentValidationError(ValueError):
    pass


class ReceptionService:

    SUPPORTED_FORMATS = {
        ".pdf": "PDF",
        ".png": "PNG",
        ".jpg": "JPEG",
        ".jpeg": "JPEG"
    }

    def __init__(
        self,
        max_file_size_mb: int = 10,
        max_pdf_pages: int = 1
    ):
        self.max_file_size = max_file_size_mb * 1024 * 1024
        self.max_pdf_pages = max_pdf_pages

    def validate_document(
        self,
        file_name: str,
        file_content: bytes
    ) -> None:

        extension = Path(file_name).suffix.lower()

        self._validate_extension(extension)
        self._validate_size(file_content)

        if extension == ".pdf":
            self._validate_pdf(file_content)
        else:
            self._validate_image(
                file_content,
                self.SUPPORTED_FORMATS[extension]
            )

    def _validate_extension(self, extension: str) -> None:

        if extension not in self.SUPPORTED_FORMATS:
            raise DocumentValidationError(
                f"Unsupported file format: {extension}"
            )

    def _validate_size(self, file_content: bytes) -> None:

        if not file_content:
            raise DocumentValidationError(
                "The uploaded file is empty."
            )

        if len(file_content) > self.max_file_size:
            raise DocumentValidationError(
                "The file exceeds the maximum allowed size."
            )

    def _validate_pdf(self, file_content: bytes) -> None:

        if not file_content.startswith(b"%PDF-"):
            raise DocumentValidationError(
                "Invalid PDF file."
            )

        try:
            reader = PdfReader(
                BytesIO(file_content),
                strict=True
            )

            if reader.is_encrypted:
                raise DocumentValidationError(
                    "Encrypted PDF files are not supported."
                )

            page_count = len(reader.pages)

            if not 1 <= page_count <= self.max_pdf_pages:
                raise DocumentValidationError(
                    f"Invalid PDF page count: {page_count}. "
                    f"Allowed maximum: {self.max_pdf_pages}."
                )

        except DocumentValidationError:
            raise

        except Exception as error:
            raise DocumentValidationError(
                "The PDF is corrupted or unreadable."
            ) from error

    def _validate_image(
        self,
        file_content: bytes,
        expected_format: str
    ) -> None:

        try:
            with Image.open(BytesIO(file_content)) as image:

                if image.format != expected_format:
                    raise DocumentValidationError(
                        "Image content does not match its extension."
                    )

                if getattr(image, "n_frames", 1) != 1:
                    raise DocumentValidationError(
                        "Only single-frame images are supported."
                    )

                image.verify()

            with Image.open(BytesIO(file_content)) as image:
                image.load()

        except DocumentValidationError:
            raise

        except Exception as error:
            raise DocumentValidationError(
                "The image is corrupted or unreadable."
            ) from error

    def calculate_hash(self, file_content: bytes) -> str:

        return hashlib.sha256(file_content).hexdigest()


    async def check_duplicate(self, file_hash: str) -> bool:
        """
        Temporary mock for Salesforce duplicate verification.

        Returns:
            True: The document already exists.
            False: The document does not exist.
        """

        # TODO: Replace with asynchronous Salesforce API query.

        return False
