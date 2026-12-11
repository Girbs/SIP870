
from pathlib import Path
from uuid import UUID


class LocalStorage:

    def __init__(
        self,
        base_directory: str = "data/uploads"
    ):
        self.base_directory = Path(base_directory).resolve()
        self.base_directory.mkdir(
            parents=True,
            exist_ok=True
        )

    def save(
        self,
        document_id: UUID,
        file_name: str,
        file_content: bytes
    ) -> str:

        extension = Path(file_name).suffix.lower()
        storage_key = f"{document_id}{extension}"

        file_path = self._resolve_path(storage_key)

        with file_path.open("xb") as file:
            file.write(file_content)

        return storage_key

    def read(self, storage_key: str) -> bytes:
        return self._resolve_path(storage_key).read_bytes()

    def exists(self, storage_key: str) -> bool:
        return self._resolve_path(storage_key).is_file()

    def delete(self, storage_key: str) -> None:
        self._resolve_path(storage_key).unlink(missing_ok=True)

    def _resolve_path(self, storage_key: str) -> Path:

        path = (self.base_directory / storage_key).resolve()

        if not path.is_relative_to(self.base_directory):
            raise ValueError(
                "Access outside the storage directory is forbidden."
            )

        return path
