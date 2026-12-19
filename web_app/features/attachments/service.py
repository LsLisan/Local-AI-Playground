import base64
import binascii
import io
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from web_app.core import config
from web_app.features.models import service as models


MAX_AUDIO_BYTES = 20_000_000
MAX_DOCUMENT_BYTES = 20_000_000
MAX_DOCUMENT_CHARS = 100_000
MAX_PDF_PAGES = 100


def transcribe_wav(model: str, filename: str, audio: bytes) -> str:
    boundary = f"----LocalAgentStudio{uuid.uuid4().hex}"
    safe_filename = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)
    fields = [
        (b"model", model.encode("utf-8")),
        (b"response_format", b"text"),
    ]
    body = bytearray()
    for name, value in fields:
        body.extend(f"--{boundary}\r\n".encode("ascii"))
        body.extend(
            f'Content-Disposition: form-data; name="{name.decode("ascii")}"\r\n\r\n'.encode(
                "ascii"
            )
        )
        body.extend(value)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}\r\n".encode("ascii"))
    body.extend(
        f'Content-Disposition: form-data; name="file"; filename="{safe_filename}"\r\n'.encode(
            "ascii"
        )
    )
    body.extend(b"Content-Type: audio/wav\r\n\r\n")
    body.extend(audio)
    body.extend(f"\r\n--{boundary}--\r\n".encode("ascii"))
    request = Request(
        f"{config.OLLAMA_BASE_URL}/v1/audio/transcriptions",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=300) as response:
            transcript = response.read().decode("utf-8").strip()
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(
            f"Cannot reach Ollama at {config.OLLAMA_BASE_URL}. {error.reason}"
        ) from error
    if not transcript:
        raise RuntimeError("Ollama returned an empty audio transcript.")
    return transcript


def transcribe_audio(payload: dict[str, object]) -> str:
    model_name = models.validate_name(payload.get("model"))
    filename = payload.get("filename")
    audio_base64 = payload.get("audio_base64")
    if not isinstance(filename, str) or Path(filename).suffix.lower() != ".wav":
        raise ValueError("Only WAV audio files are supported.")
    if not isinstance(audio_base64, str):
        raise ValueError("Audio must be sent as base64 data.")
    try:
        audio = base64.b64decode(audio_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("The audio attachment is not valid base64 data.") from error
    if not audio or len(audio) > MAX_AUDIO_BYTES:
        raise ValueError("WAV audio must be between 1 byte and 20 MB.")

    selected_model = models.validate_available_model(model_name)
    if "audio" not in selected_model["capabilities"]:
        raise ValueError("The selected model does not support audio input.")
    return transcribe_wav(model_name, filename, audio)


def extract_document_text(filename: str, document: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if extension == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(document)) as archive:
                document_xml = archive.getinfo("word/document.xml")
                if document_xml.file_size > MAX_DOCUMENT_BYTES:
                    raise ValueError("The uncompressed DOCX document is too large.")
                root = ET.fromstring(archive.read(document_xml))
        except (KeyError, ET.ParseError, zipfile.BadZipFile) as error:
            raise ValueError("This DOCX file is invalid or could not be read.") from error
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = [
            "".join(node.text or "" for node in paragraph.iter(f"{namespace}t"))
            for paragraph in root.iter(f"{namespace}p")
        ]
        text = "\n".join(paragraph for paragraph in paragraphs if paragraph)
    elif extension == ".pdf":
        try:
            from pypdf import PdfReader
            from pypdf.errors import PdfReadError
        except ImportError as error:
            raise RuntimeError(
                "Install the app dependencies with `python -m pip install -r requirements.txt`."
            ) from error
        try:
            reader = PdfReader(io.BytesIO(document))
            if reader.is_encrypted:
                raise ValueError("Password-protected PDF files are not supported.")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise ValueError(f"PDF files are limited to {MAX_PDF_PAGES} pages.")
            page_text = []
            total_characters = 0
            for page in reader.pages:
                extracted = page.extract_text() or ""
                total_characters += len(extracted)
                if total_characters > MAX_DOCUMENT_CHARS:
                    raise ValueError(
                        f"Extracted document text is limited to {MAX_DOCUMENT_CHARS} characters."
                    )
                page_text.append(extracted)
            text = "\n\n".join(page_text)
        except (PdfReadError, OSError) as error:
            raise ValueError("This PDF file is invalid or could not be read.") from error
    else:
        raise ValueError("Only PDF and DOCX files can be extracted by the server.")

    text = text.strip()
    if not text:
        raise ValueError("No readable text was found in the document.")
    if len(text) > MAX_DOCUMENT_CHARS:
        raise ValueError(
            f"Extracted document text is limited to {MAX_DOCUMENT_CHARS} characters."
        )
    return text


def extract_document(payload: dict[str, object]) -> str:
    filename = payload.get("filename")
    document_base64 = payload.get("document_base64")
    if not isinstance(filename, str):
        raise ValueError("Choose a PDF or DOCX file.")
    if not isinstance(document_base64, str):
        raise ValueError("The document must be sent as base64 data.")
    try:
        document = base64.b64decode(document_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("The document attachment is not valid base64 data.") from error
    if not document or len(document) > MAX_DOCUMENT_BYTES:
        raise ValueError("Documents must be between 1 byte and 20 MB.")
    return extract_document_text(filename, document)
