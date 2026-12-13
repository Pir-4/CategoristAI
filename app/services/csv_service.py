import io
from csv import DictReader

import structlog
from fastapi import UploadFile

from app.core import settings
from app.core.exceptions import (
    CsvDecodeError,
    DuplicateHeadersError,
    EmptyCsvFileError,
    FileTooLargeError,
)
from app.services.institution_parser import CsvRow, ParsedCsv

logger = structlog.get_logger(__name__)


async def read_upload(file: UploadFile) -> bytes:
    """The upload's bytes, refused before anything parses them if too big."""
    contents = await file.read()
    if len(contents) > settings.upload.max_bytes:
        raise FileTooLargeError(
            filename=file.filename,
            size_bytes=len(contents),
            max_bytes=settings.upload.max_bytes,
        )
    return contents


async def read_csv(file: UploadFile) -> ParsedCsv:
    """Read the upload into rows that still know their position in the file."""
    return split_csv(await read_upload(file), filename=file.filename)


def split_csv(contents: bytes, filename: str | None) -> ParsedCsv:
    """Decode a statement and split it into numbered rows.

    Pure, and separate from `read_csv` so a statement on disk can go through
    exactly the path an upload does without being dressed up as one.
    `filename` is only carried into errors and the log line.
    """
    if not contents:
        raise EmptyCsvFileError(filename=filename)

    try:
        # utf-8-sig transparently strips a BOM if the bank ever adds one.
        text = contents.decode("utf-8-sig")
    except UnicodeDecodeError as ex:
        raise CsvDecodeError(filename=filename, position=ex.start) from ex

    reader = DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise EmptyCsvFileError(filename=filename)

    header = list(reader.fieldnames)
    if len(set(header)) != len(header):
        # DictReader silently keeps only the last of duplicate columns.
        raise DuplicateHeadersError(headers=header)

    # reader.line_num is read after the record is yielded, so it points at the
    # last physical line of that record - correct even with quoted newlines.
    rows = [
        CsvRow(number=number, line=reader.line_num, data=data)
        for number, data in enumerate(reader, start=1)
    ]
    if not rows:
        raise EmptyCsvFileError(filename=filename)

    logger.info(
        "csv.read.done",
        filename=filename,
        bytes=len(contents),
        total_rows=len(rows),
        header=header,
    )
    return ParsedCsv(header=header, rows=rows)
