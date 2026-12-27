"""PDF geometry and reviewable scan grouping for paper assessments."""

from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from math import isfinite, sqrt
from numbers import Real
from pathlib import Path
import re
from stat import S_ISREG
from threading import Lock

import fitz


# The observed final was typically 11 pages per student. Leave room for
# longer papers and extra writing pages in a single 200-student scan.
MAX_PDF_BYTES = 1024 ** 3
MAX_PDF_PAGES = 3200
MAX_RENDER_SIDE = 4096

_MAX_RENDER_SCALE = 8.0  # pixels per PDF point
_ROTATIONS = (0, 90, 180, 270)
_PDF_LOCK = Lock()  # PyMuPDF operations in this module share a native runtime.
_ISSUE_CODE = re.compile(r"[a-z][a-z0-9_]{0,47}")


@contextmanager
def _open_pdf(path):
    path = Path(path)
    try:
        file_info = path.stat()
        if not S_ISREG(file_info.st_mode) or not 0 < file_info.st_size <= MAX_PDF_BYTES:
            raise ValueError("PDF file is empty, oversized, or is not a regular file.")
        with _PDF_LOCK, fitz.open(filename=str(path), filetype="pdf") as doc:
            if not doc.is_pdf or doc.is_repaired:
                raise ValueError("PDF is invalid or damaged.")
            encryption = doc.xref_get_key(-1, "Encrypt")[0]
            if doc.needs_pass or doc.is_encrypted or encryption != "null":
                raise ValueError("Encrypted PDFs are unsupported.")
            if not 1 <= doc.page_count <= MAX_PDF_PAGES:
                raise ValueError("PDF page count is outside the supported range.")
            yield doc, file_info.st_size
    except (OSError, RuntimeError) as exc:
        raise ValueError("PDF could not be read.") from exc


def _page_rect(page):
    rect = page.rect
    if not all(isfinite(value) for value in rect) or rect.is_empty or rect.is_infinite:
        raise ValueError("PDF page dimensions are invalid.")
    return rect


def inspect_pdf(path) -> dict:
    """Return display dimensions in PDF points and the original clockwise rotation."""
    with _open_pdf(path) as (doc, size_bytes):
        info = []
        for page in doc:
            rect = _page_rect(page)
            info.append({
                "page": page.number + 1,
                "width": rect.width,
                "height": rect.height,
                "rotation": page.rotation,
            })
        return {"pages": doc.page_count, "size_bytes": size_bytes, "info": info}


def validate_box(box) -> list:
    """Validate a nonempty normalized box using top-left origin and downward y."""
    if not isinstance(box, (tuple, list)) or len(box) != 4:
        raise ValueError("A page box requires four coordinates.")
    if any(
        isinstance(value, bool) or not isinstance(value, Real) or not 0 <= value <= 1
        for value in box
    ):
        raise ValueError("Page box coordinates must be finite numbers from 0 to 1.")
    x0, y0, x1, y1 = map(float, box)
    if x0 >= x1 or y0 >= y1:
        raise ValueError("Page box must have positive width and height.")
    return [x0, y0, x1, y1]


def rotate_box(box, rotation) -> list:
    """Rotate a normalized box clockwise. A negative rotation reverses the mapping."""
    if type(rotation) is not int or rotation % 90:
        raise ValueError("Box rotation must be a multiple of 90 degrees.")
    x0, y0, x1, y1 = validate_box(box)
    match rotation % 360:
        case 90:
            return [1 - y1, x0, 1 - y0, x1]
        case 180:
            return [1 - x1, 1 - y1, 1 - x0, 1 - y0]
        case 270:
            return [y0, 1 - x1, y1, 1 - x0]
    return [x0, y0, x1, y1]


def _load_page(doc, page):
    if type(page) is not int or not 1 <= page <= doc.page_count:
        raise ValueError("PDF page number is out of range.")
    return doc.load_page(page - 1)


def _render(page, rotation, box, max_side, colorspace):
    rect = _page_rect(page)
    if box is not None:
        x0, y0, x1, y1 = rotate_box(box, -rotation)
        rect = fitz.Rect(
            rect.x0 + x0 * rect.width,
            rect.y0 + y0 * rect.height,
            rect.x0 + x1 * rect.width,
            rect.y0 + y1 * rect.height,
        )
    if rect.is_empty:
        raise ValueError("Page box is too small to render.")
    # Leave a fraction of a pixel for the bounding rectangle rounding in MuPDF.
    scale = min(_MAX_RENDER_SCALE, (max_side - 0.25) / max(rect.width, rect.height))
    matrix = fitz.Matrix(scale, scale).prerotate(rotation)
    bounds = rect * matrix
    matrix.e -= bounds.x0
    matrix.f -= bounds.y0
    pix = page.get_pixmap(matrix=matrix, clip=rect, colorspace=colorspace, alpha=False)
    if not 0 < pix.width <= max_side or not 0 < pix.height <= max_side:
        raise ValueError("Page box produces unsupported image dimensions.")
    return pix


def render_page(path, page, *, rotation=0, box=None, max_side=1800) -> bytes:
    """Render a one-based PDF page or a region as JPEG.

    Rotation is additional to PDF display rotation. A crop box is supplied in
    the corrected orientation, normalized to the whole corrected page.
    """
    if type(rotation) is not int or rotation not in _ROTATIONS:
        raise ValueError("Page rotation must be 0, 90, 180, or 270 degrees.")
    if type(max_side) is not int or not 1 <= max_side <= MAX_RENDER_SIDE:
        raise ValueError("Requested image dimensions are outside the supported range.")
    with _open_pdf(path) as (doc, _):
        pix = _render(_load_page(doc, page), rotation, box, max_side, fitz.csRGB)
        return pix.tobytes("jpeg", jpg_quality=90)


def page_fingerprint(path, page) -> str:
    """Hash the canonical grayscale raster to flag identical reproduced pages."""
    with _open_pdf(path) as (doc, _):
        source_page = _load_page(doc, page)
        rotation = -source_page.rotation % 360
        pix = _render(source_page, rotation, None, 512, fitz.csGRAY)
        digest = sha256(f"{pix.width}x{pix.height}:".encode("ascii"))
        digest.update(pix.samples_mv)
        return digest.hexdigest()


_SCAN_RENDER_SIDE = 2600
_SCAN_CORE = 252
_SCAN_NONWHITE = 255
_SCAN_MASKS = {level: bytes(value < level for value in range(256))
               for level in (_SCAN_CORE, _SCAN_NONWHITE)}


def _scan_components(samples, width, height, level, max_pixels):
    """Measure connected pixels, including diagonal strokes and the page edges."""
    mask = bytearray(samples.translate(_SCAN_MASKS[level]))
    if mask.count(1) > max_pixels:
        yield None
        return
    cursor = 0
    while (start := mask.find(b"\x01", cursor)) != -1:
        cursor = start + 1
        left = right = start % width
        top = bottom = start // width
        area = core = 0
        darkest = 255
        pending = [start]
        mask[start] = 0
        while pending:
            index = pending.pop()
            y, x = divmod(index, width)
            left, right = min(left, x), max(right, x)
            top, bottom = min(top, y), max(bottom, y)
            shade = samples[index]
            darkest = min(darkest, shade)
            area += 1
            core += shade < _SCAN_CORE
            for row in range(max(0, y - 1), min(height, y + 2)):
                offset = row * width
                for col in range(max(0, x - 1), min(width, x + 2)):
                    neighbor = offset + col
                    if mask[neighbor]:
                        mask[neighbor] = 0
                        pending.append(neighbor)
        yield area, right - left + 1, bottom - top + 1, darkest, core


def is_empty_scan(path, page, rotation=0) -> bool:
    """Recognize a near-white full scan, erring towards retaining uncertain pages.

    Page numbers start at one. Orthogonal correction does not change whether
    the whole page is blank. Use a canonical orientation for stable sampling.
    """
    if type(rotation) is not int or rotation not in _ROTATIONS:
        return False
    try:
        with _open_pdf(path) as (doc, _):
            source_page = _load_page(doc, page)
            canonical = -source_page.rotation % 360
            pix = _render(source_page, canonical, None, _SCAN_RENDER_SIDE, fitz.csGRAY)
            width, height = pix.width, pix.height
            samples = pix.samples
    except (ValueError, RuntimeError, TypeError, OverflowError):
        return False
    if min(width, height) < 1000 or len(samples) != width * height:
        return False

    # Bound the total work and reject darker backgrounds. Small foreground
    # islands must also be compact to distinguish specks from thin pen strokes.
    for part in _scan_components(samples, width, height, _SCAN_CORE, width * height // 2000):
        if part is None:
            return False
        area, columns, rows, _, _ = part
        span, thickness = max(columns, rows), min(columns, rows)
        if area > 44 or span > 13 or (span >= 5 and span * 2 >= thickness * 5):
            return False

    # Include even the lightest gray. A compression halo may join specks, but
    # coherent pale marks and compact high-contrast marks can be actual writing.
    for part in _scan_components(samples, width, height, _SCAN_NONWHITE, 24000):
        if part is None:
            return False
        area, columns, rows, darkest, core = part
        if area <= 2 and darkest >= 247:
            continue
        if area > 950 or max(columns, rows) > 54 or darkest >= 220 or core * 3 > area:
            return False
    return True


_DENSITY = bytes(min(100, max(0, 235 - value)) for value in range(256))


def _header(page):
    """Measure coarse ink density in the top quarter. Never decode or save identity fields."""
    rect = _page_rect(page)
    area = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + .235 * rect.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(288 / rect.width, 408 / rect.height),
                          colorspace=fitz.csGRAY, clip=area, alpha=False)
    ink = pix.samples.translate(_DENSITY)
    bins = []
    for y in range(0, 96, 8):
        for x in range(0, 288, 12):
            amount = sum(sum(ink[row*pix.width+x:row*pix.width+x+12]) for row in range(y, y+8))
            bins.append(amount ** .6)
    return bins


def _similarity(reference, current):
    """Cosine similarity with a bounded vertical offset to tolerate scanner drift."""
    norm = sqrt(sum(v*v for v in reference) * sum(v*v for v in current))
    if not norm:
        return 0
    return max(sum(reference[i] * current[i+offset]
                   for i in range(max(0, -offset), min(len(reference), len(reference)-offset)))
               for offset in (-48, -24, 0, 24, 48)) / norm


def local_layout(doc, start, stop):
    """Supply editable boundary hints only. Never identify a student or mark a response."""
    cover = _header(_load_page(doc, 1))
    second = _header(_load_page(doc, 2)) if len(doc)>1 else None
    separate = second is not None and _similarity(cover, second) < .80
    out = []
    for n in range(start, stop+1):
        sample = _header(_load_page(doc, n))
        similarity = _similarity(cover, sample)
        rival = _similarity(second, sample) if separate else 0
        first = n == 1 or (similarity >= .73 and similarity > rival + .015)
        issues = []
        if .65 <= similarity <= .80 or (similarity >= .73 and abs(similarity-rival)<.04):
            issues.append("uncertain_split")
        out.append(dict(page=n, first=first, regions=[], rotation=0, issues=issues))
    return out


def read_headers(path, start, stop):
    with _open_pdf(path) as (doc, _):
        return local_layout(doc, start, stop)


def group_local_layout(pages):
    """Recover skipped headers inside a regular scan. Inferred splits require inspection."""
    sources = [dict(p, issues=list(p.get("issues",[]))) for p in pages]
    starts = [i for i,p in enumerate(sources) if p.get("first")]
    if len(starts) >= 5 and starts[0] == 0:
        spans = [end-i for i,end in zip(starts,starts[1:]+[len(pages)])]
        step, frequency = Counter(spans).most_common(1)[0]
        # Only infer an interval if every observed header and the end of the
        # PDF lie on it. One missing or extra page disables the inference.
        if (step > 1 and frequency / len(spans) >= .75 and all(n % step == 0 for n in spans)):
            for i in range(step,len(sources),step):
                if not sources[i].get("first"):
                    sources[i]["first"] = True
                    sources[i]["issues"].append("inferred_boundary")
                    sources[i-1]["issues"].append("uncertain_split")
    return split_pages(sources)


def _positive_integer(value):
    return value if type(value) is int and 1 <= value <= MAX_PDF_PAGES else None


@dataclass
class _PageHints:
    source: dict
    number: int | None
    total: int | None
    student_id: str
    first: bool
    fingerprint: str

    @classmethod
    def read(cls, source):
        student_id = source.get("student_id")
        fingerprint = source.get("fingerprint")
        return cls(
            source=source,
            number=_positive_integer(source.get("number")),
            total=_positive_integer(source.get("total")),
            student_id=student_id.strip() if isinstance(student_id, str) else "",
            first=source.get("first") is True,
            fingerprint=fingerprint.strip() if isinstance(fingerprint, str) else "",
        )

    @property
    def starts_copy(self):
        # A printed continuation number and a detected first-page layout disagree.
        return self.number == 1 or (self.first and self.number is None)


@dataclass
class _ScanGroup:
    pages: list[_PageHints] = field(default_factory=list)
    issues: set[str] = field(default_factory=set)
    numbers: set[int] = field(default_factory=set)
    totals: set[int] = field(default_factory=set)
    students: set[str] = field(default_factory=set)
    fingerprints: set[str] = field(default_factory=set)
    unnumbered: int = 0
    distinct_images: int = 0

    def add(self, page):
        repeated_image = page.fingerprint in self.fingerprints
        if not repeated_image:
            self.distinct_images += 1
        if page.number is None:
            if not repeated_image:
                self.unnumbered += 1
        else:
            if page.number in self.numbers:
                self.issues.add("duplicate_pages")
            if self.numbers and page.number < max(self.numbers):
                self.issues.add("out_of_order")
            self.numbers.add(page.number)
        if page.total:
            self.totals.add(page.total)
        if page.fingerprint:
            self.fingerprints.add(page.fingerprint)
        if page.student_id:
            self.students.add(page.student_id)
        if page.first and page.number not in (None, 1):
            self.issues.update(("page_number_conflict", "uncertain_split"))
        page_issues = page.source.get("issues")
        if isinstance(page_issues, (list, tuple)):
            self.issues.update(
                code for code in page_issues
                if isinstance(code, str) and _ISSUE_CODE.fullmatch(code)
            )
        self.pages.append(page)

    def target(self, expected):
        if expected:
            return expected
        return next(iter(self.totals)) if len(self.totals) == 1 else 0

    def boundary(self, incoming, expected):
        """Return 'anchored', 'uncertain', or no boundary before this page."""
        same_identity = incoming.student_id in self.students
        different_identity = (
            incoming.student_id and self.students and not same_identity
        )
        repeated_image = incoming.fingerprint in self.fingerprints
        if (len(self.pages) == 1 and self.pages[0].number is None
                and (self.pages[0].first or self.students) and incoming.number == 1
                and not incoming.first and not different_identity and expected != 1):
            # Some exams put an unnumbered identity cover in front of printed page 1.
            # Retain the cover and require an explicit check of the proposed boundary.
            self.issues.add("uncertain_split")
            return None
        if incoming.starts_copy:
            late_first_page = same_identity and not self.pages[0].starts_copy
            if not late_first_page and (not repeated_image or different_identity):
                return "anchored"
            self.issues.add("uncertain_split")
            return None
        if repeated_image and not different_identity:
            return None

        target = self.target(expected)
        known_pages = min(self.distinct_images, len(self.numbers) + self.unnumbered)
        reached_target = target and known_pages >= target
        if different_identity:
            if incoming.number is None or reached_target:
                return "uncertain"
            self.issues.add("uncertain_split")
            return None
        if reached_target and not same_identity and incoming.number is None:
            return "uncertain"
        return None

    def result(self, expected):
        if len(self.students) > 1:
            self.issues.add("identity_conflict")
        student_id = next(iter(self.students)) if len(self.students) == 1 else ""
        if not self.students:
            self.issues.add("unidentified_student")

        first = self.pages[0]
        if not first.starts_copy and not student_id:
            self.issues.update(("no_anchor", "uncertain_split"))
        if first.number is not None and first.number > 1:
            self.issues.add("uncertain_split")

        target = self.target(expected)
        if len(self.totals) > 1 or (expected and self.totals - {expected}):
            self.issues.update(("page_total_conflict", "uncertain_split"))
        if target and any(number > target for number in self.numbers):
            self.issues.update(("page_number_conflict", "uncertain_split"))

        last_number = target or max(self.numbers, default=0)
        numbered_in_range = sum(number <= last_number for number in self.numbers)
        possible_pages = min(self.distinct_images, numbered_in_range + self.unnumbered)
        if possible_pages < last_number:
            self.issues.add("missing_pages")

        if target and len(self.pages) > target:
            self.issues.update(("extra_pages", "uncertain_split"))
        return {
            "pages": [page.source for page in self.pages],
            "student_id": student_id,
            "issues": sorted(self.issues),
        }


def split_pages(pages, expected=0) -> list[dict]:
    """Propose reviewable groups in scan order, retaining every input page."""
    if type(expected) is not int or not 0 <= expected <= MAX_PDF_PAGES:
        raise ValueError("Expected pages per copy is outside the supported range.")

    groups = []
    duplicate_candidates = defaultdict(list)
    for source in pages:
        page = _PageHints.read(source)
        if not groups:
            groups.append(_ScanGroup())
        current = groups[-1]
        if current.pages:
            boundary = current.boundary(page, expected)
            if boundary:
                groups.append(_ScanGroup())
                if boundary == "uncertain":
                    current.issues.add("uncertain_split")
                    groups[-1].issues.add("uncertain_split")
                current = groups[-1]

        current.add(page)
        if page.fingerprint:
            duplicate_candidates[page.fingerprint].append(current)

    for candidates in duplicate_candidates.values():
        if len(candidates) > 1:
            for group in candidates:
                group.issues.add("duplicate_pages")

    results = [group.result(expected) for group in groups]
    identity_counts = Counter(group["student_id"] for group in results if group["student_id"])
    for group in results:
        if identity_counts[group["student_id"]] > 1:
            group["student_id"] = ""
            group["issues"] = sorted(set(group["issues"]) | {"identity_conflict"})
    return results
