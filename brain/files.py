"""Foydalanuvchi yuborgan fayllarni AI ko'ra oladigan ko'rinishga o'tkazadi:
rasm -> ko'rish, PDF -> hujjat, matn/CSV/kod -> matn, Word/Excel/PowerPoint -> ichidagi matn."""
import base64
import html
import io
import re
import zipfile

IMAGE_EXT = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
TEXT_EXT = {"txt", "md", "csv", "tsv", "json", "xml", "html", "htm", "css", "js", "ts", "py", "java", "c", "cpp",
            "h", "cs", "go", "rs", "php", "rb", "sql", "yml", "yaml", "ini", "cfg", "log", "srt", "tex", "sh", "bat", "kt", "swift"}
OFFICE_EXT = {"docx", "xlsx", "pptx"}
MAX_TEXT_CHARS = 60000
MAX_IMAGE_RAW = 4_500_000      # Pillow bo'lmasa, shundan katta rasm yuborilmaydi (API chegarasi 5 MB)
MAX_PDF = 20 * 1024 * 1024


def ext_of(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def kind_of(name):
    e = ext_of(name)
    if e in IMAGE_EXT:
        return "image"
    if e == "pdf":
        return "pdf"
    if e in TEXT_EXT:
        return "text"
    if e in OFFICE_EXT:
        return "office"
    return "other"


def _image_block(data, media):
    try:
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.thumbnail((1568, 1568))
        if img.mode not in ("RGB", "L"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
            img = bg
        out = io.BytesIO()
        img.convert("RGB").save(out, "JPEG", quality=85)
        data, media = out.getvalue(), "image/jpeg"
    except ImportError:
        if len(data) > MAX_IMAGE_RAW:
            return None
    except Exception:
        return None
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.b64encode(data).decode()}}


def _strip_xml(xml):
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def _docx_text(z):
    xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    return _strip_xml(xml)


def _pptx_text(z):
    slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                    key=lambda n: int(re.findall(r"\d+", n)[-1]))
    parts = []
    for i, n in enumerate(slides, 1):
        xml = z.read(n).decode("utf-8", "replace")
        xml = re.sub(r"</a:p>", "\n", xml)
        parts.append(f"--- Slayd {i} ---\n" + _strip_xml(xml).strip())
    return "\n".join(parts)


def _xlsx_text(z):
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        xml = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
        for si in re.findall(r"<si>(.*?)</si>", xml, re.S):
            shared.append(_strip_xml(si))
    sheets = sorted((n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                    key=lambda n: int(re.findall(r"\d+", n)[-1]))
    out = []
    for si, n in enumerate(sheets[:5], 1):
        xml = z.read(n).decode("utf-8", "replace")
        out.append(f"--- Varaq {si} ---")
        for r, row in enumerate(re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S)):
            if r >= 500:
                out.append("... (qatorlar qisqartirildi)")
                break
            cells = []
            for attrs, inner in re.findall(r"<c([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
                v = re.search(r"<v>(.*?)</v>", inner or "", re.S)
                if "t=\"s\"" in attrs and v:
                    try:
                        cells.append(shared[int(v.group(1))])
                    except (ValueError, IndexError):
                        cells.append("")
                elif "t=\"inlineStr\"" in attrs:
                    cells.append(_strip_xml(inner or ""))
                else:
                    cells.append(html.unescape(v.group(1)) if v else "")
            out.append("\t".join(cells))
    return "\n".join(out)


def _office_text(data, ext):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {"docx": _docx_text, "pptx": _pptx_text, "xlsx": _xlsx_text}[ext](z)


def describe_file(sf):
    """SharedFile -> AI uchun kontent bloklari ro'yxati."""
    label = {"type": "text", "text": f"[Foydalanuvchi fayl yubordi: {sf.name} (fayl id {sf.id})]"}
    try:
        data = sf.path.read_bytes()
    except OSError:
        return [label, {"type": "text", "text": "(Fayl serverdan o'chib ketgan.)"}]

    k, ext = kind_of(sf.name), ext_of(sf.name)
    if k == "image":
        block = _image_block(data, IMAGE_EXT[ext])
        if block:
            return [label, block]
        return [label, {"type": "text", "text": "(Rasm juda katta yoki buzilgan, ko'rib bo'lmadi.)"}]
    if k == "pdf":
        if len(data) > MAX_PDF:
            return [label, {"type": "text", "text": "(PDF juda katta, ko'rib bo'lmadi.)"}]
        return [label, {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                       "data": base64.b64encode(data).decode()}}]
    try:
        if k == "text":
            text = data.decode("utf-8", "replace")
        elif k == "office":
            text = _office_text(data, ext)
        else:
            return [label, {"type": "text", "text": f"(Bu turdagi fayl (.{ext or '?'}) ichini o'qib bo'lmaydi.)"}]
    except Exception as e:
        return [label, {"type": "text", "text": f"(Faylni o'qib bo'lmadi: {e})"}]
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "\n... (matn qisqartirildi)"
    return [label, {"type": "text", "text": "<fayl_mazmuni>\n" + text + "\n</fayl_mazmuni>"}]
