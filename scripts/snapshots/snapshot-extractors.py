import io
import json
import xml.etree.ElementTree as ET  # nosec B405
from collections.abc import Callable, Iterator

import pdfplumber
from bs4 import BeautifulSoup
from markdownify import markdownify

FEDERAL_REGISTER_API_PREFIX = "https://www.federalregister.gov/api/"
ECFR_API_PREFIX = "https://www.ecfr.gov/api/versioner/"
PDF_MAGIC = b"%PDF-"
XML_BLOCK_TAGS = frozenset({"HEAD", "P", "FP", "NOTE"})
XML_SPLIT_TAGS = XML_BLOCK_TAGS | {"HED"}
FOOTNOTE_SIZE_RATIO = 0.9
FOOTNOTE_MAX_GAP_PT = 0.2
CHALLENGE_TITLE_MARKERS = (
    "just a moment",
    "attention required",
    "cloudflare",
    "access denied",
    "checking your browser",
    "enable javascript and cookies",
    "verify you are human",
    "ddos protection",
    "please stand by",
)


class TitleRejected(Exception):
    pass


def choose_extractor(raw: bytes, fetch_url: str = "") -> str:
    if fetch_url.startswith(FEDERAL_REGISTER_API_PREFIX):
        return "json"
    if fetch_url.startswith(ECFR_API_PREFIX):
        return "xml"
    if raw.startswith(PDF_MAGIC):
        return "pdf"
    return "html"


def parse_federal_register_body_url(raw: bytes) -> str:
    data = json.loads(raw.decode("utf-8"))
    body_url = data.get("body_html_url")
    if not isinstance(body_url, str) or not body_url:
        raise ValueError("Federal Register JSON missing body_html_url")
    return body_url


def _document_title(soup: BeautifulSoup) -> str:
    for title in soup.find_all("title"):
        if title.find_parent("svg") is None:
            return " ".join(title.get_text().split())
    return ""


def check_document_title(raw: bytes, reject_missing: bool) -> None:
    title = _document_title(BeautifulSoup(raw, "html.parser"))
    if not title:
        if reject_missing:
            raise TitleRejected("missing title")
        return
    if any(marker in title.casefold() for marker in CHALLENGE_TITLE_MARKERS):
        raise TitleRejected(f"challenge page: {title}")


def extract_html(raw: bytes) -> str:
    soup = BeautifulSoup(raw, "html.parser")
    target = soup.find("main") or soup.find("body") or soup
    for tag in target.find_all(["script", "style"]):
        tag.decompose()
    return str(markdownify(str(target))).strip()


def _attached_footnote_ids(chars: list[dict[str, object]]) -> set[int]:
    dropped: set[int] = set()
    prev: tuple[float, float, float, float] | None = None
    for ch in chars:
        text = str(ch.get("text", ""))
        if not text.isdigit():
            prev = None
            continue
        size = float(str(ch.get("size", 0.0)))
        x0, x1 = float(str(ch.get("x0", 0.0))), float(str(ch.get("x1", 0.0)))
        top, bottom = float(str(ch.get("top", 0.0))), float(str(ch.get("bottom", 0.0)))
        if (
            prev is not None
            and size < prev[0] * FOOTNOTE_SIZE_RATIO
            and abs(x0 - prev[1]) <= FOOTNOTE_MAX_GAP_PT
            and top < prev[3]
            and bottom > prev[2]
        ):
            dropped.add(id(ch))
            prev = (prev[0], x1, prev[2], prev[3])
        else:
            prev = (size, x1, top, bottom)
    return dropped


def extract_pdf(raw: bytes) -> str:
    pages: list[str] = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for page in pdf.pages:
            dropped = _attached_footnote_ids(page.chars)

            def keep_object(obj: object, drop: set[int] = dropped) -> bool:
                return id(obj) not in drop

            page_text = (page.filter(keep_object).extract_text() or "").strip()
            if page_text:
                pages.append(page_text)
    return "\n\n".join(pages)


def _xml_block_texts(elem: ET.Element, inside: bool = False) -> Iterator[str | None]:
    inside = inside or elem.tag in XML_BLOCK_TAGS
    if any(node.tag in XML_SPLIT_TAGS for child in elem for node in child.iter()):
        yield elem.text if inside else None
        for child in elem:
            yield from _xml_block_texts(child, inside)
            yield child.tail if inside else None
    elif inside:
        yield "".join(elem.itertext())


def extract_ecfr_xml(raw: bytes) -> str:
    root = ET.fromstring(raw)  # nosec B314
    texts = (" ".join((text or "").split()) for text in _xml_block_texts(root))
    if blocks := [text for text in texts if text]:
        return "\n\n".join(blocks)
    return " ".join("".join(root.itertext()).split())


def extract_by_bytes(raw: bytes) -> str:
    if choose_extractor(raw) == "pdf":
        return extract_pdf(raw)
    check_document_title(raw, reject_missing=True)
    return extract_html(raw)


def extract_content(
    raw: bytes,
    fetch_url: str = "",
    fetch_body: Callable[[str], tuple[bytes, str]] | None = None,
) -> tuple[str, str]:
    kind = choose_extractor(raw, fetch_url)
    if kind == "json":
        if fetch_body is None:
            raise ValueError("fetch_body callback is required for Federal Register JSON")
        body_url = parse_federal_register_body_url(raw)
        body_raw, final_url = fetch_body(body_url)
        check_document_title(body_raw, reject_missing=False)
        return extract_html(body_raw), final_url
    if kind == "xml":
        return extract_ecfr_xml(raw), fetch_url
    if kind == "pdf":
        return extract_pdf(raw), fetch_url
    check_document_title(raw, reject_missing=True)
    return extract_html(raw), fetch_url
