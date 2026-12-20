"""EduNexus TZ CSV export builders for active teachers and students.

Produces RFC 4180 UTF-8 (with BOM) CSV files with CRLF line endings,
spreadsheet formula-prefix neutralization, strict field normalization,
and automatic batching (max 1,000 data rows and 2 MB per file).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .models import Darasa, Mwalimu, Mwanafunzi

TEACHERS_HEADER = ("Full Name", "Role", "Email", "Phone")
STUDENTS_HEADER = (
    "First Name",
    "Last Name",
    "Admission Number",
    "Class",
    "Stream",
    "Gender",
    "Email",
)

TEACHERS_BASE_FILENAME = "madrasa-teachers-edunexus"
STUDENTS_BASE_FILENAME = "madrasa-students-edunexus"

MAX_ROWS_PER_FILE = 1000
MAX_BYTES_PER_FILE = 2 * 1024 * 1024  # 2 MB

FORMULA_PREFIXES = ("=", "+", "-", "@")
PHONE_PATTERN = re.compile(r"^[+\d][\d\s\-()]{6,24}$")
EMAIL_STRICT_PATTERN = re.compile(
    r"^[a-z0-9_][a-z0-9._%+\-]*@[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)+$"
)

MALE_VALUES = frozenset({"m", "me", "male", "kiume", "mv", "mwanamume", "mvulana", "boy"})
FEMALE_VALUES = frozenset({"f", "ke", "female", "kike", "ms", "mwanamke", "msichana", "girl"})

TEACHER_ROLE_MAP = {
    "mwalimu wa kawaida": "teacher",
    "teacher": "teacher",
    "jaji": "academic_master",
    "academic_master": "academic_master",
    "academic master": "academic_master",
    "mkuu wa taaluma": "academic_master",
}


@dataclass(frozen=True)
class SkippedRecord:
    obj_id: int | None
    label: str
    reason: str
    category: str  # e.g. 'missing_email', 'duplicate_email', 'excluded_role', 'missing_class', 'invalid_name'


@dataclass(frozen=True)
class CsvBatch:
    part: int
    total_parts: int
    row_count: int
    content: bytes
    filename: str

    @property
    def size_bytes(self) -> int:
        return len(self.content)


@dataclass
class TeachersExportResult:
    rows: list[tuple[str, str, str, str]] = field(default_factory=list)
    batches: list[CsvBatch] = field(default_factory=list)
    skipped_missing_email: list[SkippedRecord] = field(default_factory=list)
    skipped_other: list[SkippedRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total_exported(self) -> int:
        return len(self.rows)

    @property
    def all_skipped(self) -> list[SkippedRecord]:
        return [*self.skipped_missing_email, *self.skipped_other]


@dataclass
class StudentsExportResult:
    rows: list[tuple[str, str, str, str, str, str, str]] = field(default_factory=list)
    batches: list[CsvBatch] = field(default_factory=list)
    classes: list[tuple[str, str]] = field(default_factory=list)
    skipped: list[SkippedRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total_exported(self) -> int:
        return len(self.rows)


def sanitize_csv_text(value: str | None, *, max_len: int | None = None) -> str:
    """Trim, collapse whitespace, strip leading formula prefixes (=,+,-,@), and cap length."""
    if value is None:
        return ""
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    while cleaned and cleaned[0] in FORMULA_PREFIXES:
        cleaned = cleaned.lstrip("=+-@ \t")
    if max_len is not None and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].strip()
    return cleaned


def normalize_email(value: str | None) -> str:
    """Validate and lowercase an email (max 180 chars); return '' if missing or invalid."""
    if not value:
        return ""
    cleaned = str(value).strip().lower()
    if not cleaned or len(cleaned) > 180:
        return ""
    if cleaned[0] in FORMULA_PREFIXES:
        return ""
    if ".." in cleaned or any(ch.isspace() for ch in cleaned):
        return ""
    if not EMAIL_STRICT_PATTERN.match(cleaned):
        return ""
    try:
        validate_email(cleaned)
    except ValidationError:
        return ""
    return cleaned


def normalize_phone(value: str | None) -> str:
    """Normalize phone to clean digits or +<digits> (7-15 digits); return '' if invalid."""
    if not value:
        return ""
    raw = re.sub(r"\s+", " ", str(value)).strip()
    if not raw or not PHONE_PATTERN.match(raw):
        return ""
    if raw.count("+") > (1 if raw.startswith("+") else 0):
        return ""
    has_plus = raw.startswith("+")
    digits = re.sub(r"\D", "", raw)
    if not (7 <= len(digits) <= 15):
        return ""
    normalized = f"+{digits}" if has_plus else digits
    if not PHONE_PATTERN.match(normalized):
        return ""
    return normalized


def _canonical_phone_key(normalized_phone: str) -> str:
    """Canonical deduplication key (treats TZ 07xxxxxxxx and +2557xxxxxxxx as equivalent)."""
    digits = re.sub(r"\D", "", normalized_phone)
    if normalized_phone.startswith("+255") and len(digits) == 12:
        return "0" + digits[3:]
    return digits


def normalize_gender(value: str | None) -> str:
    """Normalize gender strictly to 'male', 'female', or ''."""
    if not value:
        return ""
    cleaned = str(value).strip().lower()
    if cleaned in MALE_VALUES:
        return "male"
    if cleaned in FEMALE_VALUES:
        return "female"
    return ""


def map_teacher_role(mwalimu: Mwalimu) -> tuple[str | None, str]:
    """Return (edunexus_role, skip_reason) for a Mwalimu record."""
    user = mwalimu.user
    if user.is_superuser:
        return None, "Superadmin (excluded)"
    raw_cheo = (mwalimu.cheo or "").strip()
    key = raw_cheo.lower()
    if key in TEACHER_ROLE_MAP:
        return TEACHER_ROLE_MAP[key], ""
    if key in {"mwalimu mkuu", "headmaster", "mkuu"}:
        return None, f"Headmaster / {raw_cheo} (excluded)"
    return None, f"Excluded role: {raw_cheo or '—'}"


def build_teacher_full_name(mwalimu: Mwalimu) -> str:
    """Build sanitized Full Name (1-160 chars) from User first/middle/last names or username."""
    user = mwalimu.user
    parts = [
        (getattr(user, "first_name", "") or "").strip(),
        (getattr(user, "middle_name", "") or "").strip(),
        (getattr(user, "last_name", "") or "").strip(),
    ]
    combined = " ".join(p for p in parts if p)
    if not combined:
        combined = (user.username or "").strip()
    return sanitize_csv_text(combined, max_len=160)


def split_student_name(
    full_name: str | None,
    *,
    first_name: str | None = None,
    last_name: str | None = None,
) -> tuple[str, str]:
    """Return sanitized (First Name, Last Name), each 1-100 chars, or ('', '') if empty."""
    explicit_first = sanitize_csv_text(first_name, max_len=100)
    explicit_last = sanitize_csv_text(last_name, max_len=100)
    if explicit_first and explicit_last:
        return explicit_first, explicit_last

    cleaned_full = sanitize_csv_text(full_name, max_len=200)
    if not cleaned_full:
        if explicit_first:
            return explicit_first, explicit_first
        return "", ""

    tokens = cleaned_full.split()
    sanitized_tokens = [sanitize_csv_text(tok, max_len=100) for tok in tokens]
    sanitized_tokens = [tok for tok in sanitized_tokens if tok]
    if not sanitized_tokens:
        return "", ""
    if len(sanitized_tokens) == 1:
        single = sanitized_tokens[0][:100].strip()
        return single, single
    first = sanitized_tokens[0][:100].strip()
    rest = sanitize_csv_text(" ".join(sanitized_tokens[1:]), max_len=100)
    if not rest:
        rest = first
    return first, rest


def _encode_csv_row(values: Sequence[str]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(
        buf,
        delimiter=",",
        quotechar='"',
        quoting=csv.QUOTE_MINIMAL,
        doublequote=True,
        lineterminator="\r\n",
    )
    writer.writerow(values)
    return buf.getvalue().encode("utf-8")


def split_csv_batches(
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    base_filename: str,
    max_rows: int = MAX_ROWS_PER_FILE,
    max_bytes: int = MAX_BYTES_PER_FILE,
) -> list[CsvBatch]:
    """Encode rows into one or more UTF-8-BOM CRLF CSV batches respecting row & byte limits."""
    bom = b"\xef\xbb\xbf"
    header_bytes = _encode_csv_row(header)
    prefix = bom + header_bytes

    if not rows:
        return [
            CsvBatch(
                part=1,
                total_parts=1,
                row_count=0,
                content=prefix,
                filename=f"{base_filename}.csv",
            )
        ]

    raw_chunks: list[tuple[int, bytes]] = []
    current_parts: list[bytes] = [prefix]
    current_size = len(prefix)
    current_count = 0

    for row in rows:
        encoded = _encode_csv_row(row)
        if current_count > 0 and (
            current_count >= max_rows or current_size + len(encoded) > max_bytes
        ):
            raw_chunks.append((current_count, b"".join(current_parts)))
            current_parts = [prefix]
            current_size = len(prefix)
            current_count = 0

        current_parts.append(encoded)
        current_size += len(encoded)
        current_count += 1

    if current_count > 0:
        raw_chunks.append((current_count, b"".join(current_parts)))

    total_parts = len(raw_chunks)
    batches: list[CsvBatch] = []
    for idx, (count, payload) in enumerate(raw_chunks, start=1):
        filename = (
            f"{base_filename}.csv"
            if total_parts == 1
            else f"{base_filename}-part-{idx}.csv"
        )
        batches.append(
            CsvBatch(
                part=idx,
                total_parts=total_parts,
                row_count=count,
                content=payload,
                filename=filename,
            )
        )
    return batches


def build_zip_bundle(batches: Sequence[CsvBatch]) -> bytes:
    """Package multiple CSV part batches into an in-memory ZIP archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for batch in batches:
            zf.writestr(batch.filename, batch.content)
    return buf.getvalue()


def build_teachers_export(
    walimu: Iterable[Mwalimu] | None = None,
    *,
    max_rows: int = MAX_ROWS_PER_FILE,
    max_bytes: int = MAX_BYTES_PER_FILE,
) -> TeachersExportResult:
    """Build EduNexus Teachers/Staff CSV rows, batches, and skipped/warning metadata."""
    if walimu is None:
        walimu = (
            Mwalimu.objects.select_related("user")
            .filter(user__is_active=True)
            .order_by("id")
        )

    result = TeachersExportResult()
    seen_emails: set[str] = set()
    seen_phones: set[str] = set()

    for mwalimu in walimu:
        user = mwalimu.user
        display_name = build_teacher_full_name(mwalimu) or user.username

        if not user.is_active:
            result.skipped_other.append(
                SkippedRecord(
                    obj_id=mwalimu.id,
                    label=display_name,
                    reason="Akaunti imezimwa (inactive)",
                    category="inactive",
                )
            )
            continue

        role, role_skip_reason = map_teacher_role(mwalimu)
        if not role:
            result.skipped_other.append(
                SkippedRecord(
                    obj_id=mwalimu.id,
                    label=display_name,
                    reason=role_skip_reason,
                    category="excluded_role",
                )
            )
            continue

        full_name = build_teacher_full_name(mwalimu)
        if not full_name:
            result.skipped_other.append(
                SkippedRecord(
                    obj_id=mwalimu.id,
                    label=user.username or f"Mwalimu #{mwalimu.id}",
                    reason="Jina kamili halipo",
                    category="invalid_name",
                )
            )
            continue

        email = normalize_email(user.email)
        if not email:
            result.skipped_missing_email.append(
                SkippedRecord(
                    obj_id=mwalimu.id,
                    label=full_name,
                    reason="Barua pepe haipo au si sahihi",
                    category="missing_email",
                )
            )
            continue

        if email in seen_emails:
            result.skipped_other.append(
                SkippedRecord(
                    obj_id=mwalimu.id,
                    label=full_name,
                    reason=f"Barua pepe imejirudia ({email})",
                    category="duplicate_email",
                )
            )
            continue
        seen_emails.add(email)

        phone = normalize_phone(mwalimu.namba_ya_simu)
        if phone:
            phone_key = _canonical_phone_key(phone)
            if phone_key in seen_phones:
                result.warnings.append(
                    f"Namba ya simu ya {full_name} ({phone}) imejirudia na mwalimu mwingine — imeachwa wazi kwenye CSV."
                )
                phone = ""
            else:
                seen_phones.add(phone_key)

        result.rows.append((full_name, role, email, phone))

    result.batches = split_csv_batches(
        TEACHERS_HEADER,
        result.rows,
        base_filename=TEACHERS_BASE_FILENAME,
        max_rows=max_rows,
        max_bytes=max_bytes,
    )
    return result


def build_students_export(
    wanafunzi: Iterable[Mwanafunzi] | None = None,
    *,
    darasa_id: int | str | None = None,
    max_rows: int = MAX_ROWS_PER_FILE,
    max_bytes: int = MAX_BYTES_PER_FILE,
) -> StudentsExportResult:
    """Build EduNexus Students CSV rows, batches, unique classes, and skipped metadata."""
    if wanafunzi is None:
        qs = (
            Mwanafunzi.objects.active()
            .select_related("darasa")
            .order_by("darasa__jina", "namba_ya_usajili", "id")
        )
        if darasa_id not in (None, ""):
            qs = qs.filter(darasa_id=darasa_id)
        wanafunzi = qs

    student_list = list(wanafunzi)
    result = StudentsExportResult()
    seen_admissions: set[str] = set()
    # Reserve existing admission numbers upfront so generated MAD-#### codes never steal one.
    reserved_admissions: set[str] = {
        sanitize_csv_text(s.namba_ya_usajili, max_len=40).lower()
        for s in student_list
        if not getattr(s, "amehifadhiwa", False) and sanitize_csv_text(s.namba_ya_usajili, max_len=40)
    }
    seen_classes: set[tuple[str, str]] = set()
    fallback_counter = 1

    def next_admission(student_obj: Mwanafunzi) -> str:
        nonlocal fallback_counter
        raw = sanitize_csv_text(student_obj.namba_ya_usajili, max_len=40)
        if raw and raw.lower() not in seen_admissions:
            seen_admissions.add(raw.lower())
            return raw

        if student_obj.id is not None:
            candidate = f"MAD-{int(student_obj.id):04d}"
            if (
                candidate.lower() not in seen_admissions
                and candidate.lower() not in reserved_admissions
            ):
                seen_admissions.add(candidate.lower())
                return candidate

        while True:
            candidate = f"MAD-{fallback_counter:04d}"
            fallback_counter += 1
            if (
                candidate.lower() not in seen_admissions
                and candidate.lower() not in reserved_admissions
            ):
                seen_admissions.add(candidate.lower())
                return candidate

    for student in student_list:
        raw_label = (student.jina_kamili or f"Mwanafunzi #{student.id}").strip()

        if getattr(student, "amehifadhiwa", False):
            result.skipped.append(
                SkippedRecord(
                    obj_id=student.id,
                    label=raw_label,
                    reason="Amehifadhiwa / si hai",
                    category="archived",
                )
            )
            continue

        first_name, last_name = split_student_name(
            student.jina_kamili,
            first_name=getattr(student, "first_name", None),
            last_name=getattr(student, "last_name", None),
        )
        if not first_name or not last_name:
            result.skipped.append(
                SkippedRecord(
                    obj_id=student.id,
                    label=raw_label,
                    reason="Jina kamili halipo au si sahihi",
                    category="invalid_name",
                )
            )
            continue

        class_name = sanitize_csv_text(
            student.darasa.jina if student.darasa_id and student.darasa else "",
            max_len=121,
        )
        if not class_name:
            result.skipped.append(
                SkippedRecord(
                    obj_id=student.id,
                    label=raw_label,
                    reason="Hana darasa (Class inahitajika EduNexus)",
                    category="missing_class",
                )
            )
            continue

        raw_stream = getattr(student, "stream", None)
        if not raw_stream and student.darasa_id and student.darasa:
            raw_stream = getattr(student.darasa, "stream", None)
        stream = sanitize_csv_text(raw_stream, max_len=40)

        admission_no = next_admission(student)
        gender = normalize_gender(student.jinsia)
        email = normalize_email(getattr(student, "email", None))

        seen_classes.add((class_name, stream))
        result.rows.append(
            (first_name, last_name, admission_no, class_name, stream, gender, email)
        )

    result.classes = sorted(seen_classes, key=lambda pair: (pair[0].lower(), pair[1].lower()))
    result.batches = split_csv_batches(
        STUDENTS_HEADER,
        result.rows,
        base_filename=STUDENTS_BASE_FILENAME,
        max_rows=max_rows,
        max_bytes=max_bytes,
    )
    return result
