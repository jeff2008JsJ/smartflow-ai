import re
import unicodedata
from datetime import datetime
from typing import Any


_ACCESS_KEY = re.compile(r"(?<!\d)(?:\d{44}|\d{4}(?:\s+\d{4}){10})(?!\d)")
_CNPJ = re.compile(r"(?:\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14})")
_NUMBER = r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?"
_ITEM = re.compile(
    r"^\s*(?P<code>\S+) {2,}(?P<description>\S.*?) {2,}"
    r"(?:(?P<ncm>\d{8})\s+)?(?:(?P<cst>\d{2,4})\s+)?"
    r"(?P<cfop>\d{4})\s+\S+\s+(?P<values>" + _NUMBER + r"(?:\s+" + _NUMBER + r"){2,8})\s*$"
)
_COMPACT_ITEM = re.compile(_ITEM.pattern.replace(" {2,}", r"\s+").replace(r"\s+\S+\s+", r"\s+[A-Za-z][A-Za-z0-9./-]*\s+"))
_RECIPIENT = r"destinatario\s*/\s*remetente\s*"
_TAX = r"calculo\s+dos?\s+impostos?\s*"
_CARRIER = r"transportador(?:a)?\s*/\s*volumes\s+transportados\s*"
_PRODUCTS = r"dados\s+dos?\s+produtos?\s*/\s*servicos?\s*"
_ADDITIONAL = r"dados\s+adicionais\s*"


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def _section(lines: list[str], heading: str, *end_headings: str) -> list[str]:
    start = next((i for i, line in enumerate(lines) if re.fullmatch(heading, _fold(line).strip())), None)
    if start is None:
        return []
    end = next((i for i in range(start + 1, len(lines))
                if any(re.fullmatch(end, _fold(lines[i]).strip()) for end in end_headings)), len(lines))
    return lines[start + 1:end]


def _field(lines: list[str], label: str) -> str:
    for i, line in enumerate(lines[:-1]):
        columns = list(re.finditer(r"\S.*?(?= {2,}|\s*$)", _fold(line)))
        for j, cell in enumerate(columns):
            if re.fullmatch(label, cell[0]):
                value = next((row for row in lines[i + 1:] if row.strip()), "")
                end = columns[j + 1].start() if j + 1 < len(columns) else None
                return value[cell.start():end].strip()
    return ""


def _cnpj(value: str) -> str:
    return re.sub(r"\D", "", value) if _CNPJ.fullmatch(value) else ""


def _number(value: str) -> float | None:
    if re.fullmatch(_NUMBER, value):
        return float(value.replace(".", "").replace(",", "."))
    return None


def _date(value: str, fmt: str) -> str:
    try:
        parsed = datetime.strptime(value, fmt)
    except ValueError:
        return ""
    return parsed.isoformat() if "%H" in fmt else parsed.date().isoformat()


def _item(line: str, pattern: re.Pattern[str] = _ITEM) -> dict[str, Any] | None:
    match = pattern.fullmatch(line)
    if not match:
        return None
    item = {field: match[field] or "" for field in ("code", "description", "ncm", "cst", "cfop")}
    values = [_number(value) for value in match["values"].split()]
    item.update(zip(("qty", "unit_value", "total_value"), values))
    if len(values) in (8, 9):
        item.update(zip(("icms_value", "ipi_value", "icms_rate", "ipi_rate"), values[-4:]))
    return item


def parse_danfe_layout(text: str) -> dict[str, Any] | None:
    pages = [page.splitlines() for page in text.split("\f")]
    lines = pages[0]
    if not re.search(r"\bDANFE\b", "\n".join(lines), re.I):
        return None
    recipient = _section(lines, _RECIPIENT, _TAX, _CARRIER, _PRODUCTS, _ADDITIONAL)
    tax = _section(lines, _TAX, _CARRIER, _PRODUCTS, _ADDITIONAL)
    carrier = _section(lines, _CARRIER, _PRODUCTS, _ADDITIONAL)
    products = [line for page in pages for line in _section(page, _PRODUCTS, _ADDITIONAL)]
    items = []
    pending_items = []
    for line in products:
        if item := _item(line):
            items.append(item)
        elif item := _item(line, _COMPACT_ITEM):
            pending_items.append(item)
        else:
            columns = line.split()
            if len(columns) >= 5 and all(re.fullmatch(_NUMBER, value) for value in columns[-3:]):
                pending_items.append({"code": columns[0]})
    header = lines[:next((i for i, line in enumerate(lines)
                         if any(re.fullmatch(label, _fold(line).strip())
                                for label in (_RECIPIENT, _TAX, _CARRIER, _PRODUCTS, _ADDITIONAL))), len(lines))]
    header_text = "\n".join(header)
    key_match = _ACCESS_KEY.search(header_text)
    key = re.sub(r"\D", "", key_match[0]) if key_match else ""
    number = re.search(r"\bN\s*[º°.]\s*([\d.]+)", header_text, re.I)
    series = re.search(r"\bserie\s+(\d{1,3})\b", _fold(header_text))
    folded = _fold(text)
    is_preview = "sem valor fiscal" in folded or "pre-visualizacao" in folded
    homologation = "ambiente de homologacao" in folded
    protocol = re.fullmatch(
        r"(\d{15})(?:\s+(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}(?::\d{2})?))?",
        _field(header, r"protocolo de autorizacao(?: de uso)?"),
    )
    sefaz_protocol = None
    if recipient and protocol and (not is_preview or homologation):
        received_at = ""
        if protocol[2] and protocol[3]:
            time = protocol[3] if protocol[3].count(":") == 2 else protocol[3] + ":00"
            received_at = _date(f"{protocol[2]} {time}", "%d/%m/%Y %H:%M:%S")
        sefaz_protocol = {
            "number": protocol[1], "received_at": received_at,
            "environment": "homologation" if homologation else "production", "source": "danfe",
        }
    issuer = _field(header, r"identificacao do emitente")
    return {
        "nf_number": (number[1].replace(".", "").lstrip("0") or "0") if number else (key[25:34].lstrip("0") if key else ""),
        "series": series[1] if series else (key[22:25] if key else ""),
        "issue_date": _date(_field(recipient, r"data da emissao"), "%d/%m/%Y"),
        "access_key": key,
        "is_preview": is_preview,
        "sefaz_protocol": sefaz_protocol,
        "natureza_operacao": _field(header, r"natureza d[ae] operacao"),
        "emitter_name": re.split(r" {2,}", issuer, maxsplit=1)[0],
        "emitter_cnpj": key[6:20] if key else _cnpj(_field(header, r"cnpj(?:\s*/\s*cpf)?")),
        "recipient_name": _field(recipient, r"(?:nome\s*/\s*)?razao social"),
        "recipient_cnpj": _cnpj(_field(recipient, r"cnpj(?:\s*/\s*cpf)?")),
        "carrier_name": _field(carrier, r"(?:nome\s*/\s*)?razao social"),
        "carrier_cnpj": _cnpj(_field(carrier, r"cnpj(?:\s*/\s*cpf)?")),
        "freight_mode": _field(carrier, r"frete por conta"),
        "volumes_qty": _number(_field(carrier, r"quantidade")),
        "gross_weight": _number(_field(carrier, r"peso bruto(?:\s*\(kg\))?")),
        "net_weight": _number(_field(carrier, r"peso liquido(?:\s*\(kg\))?")),
        "products_total": _number(_field(tax, r"valor total dos produtos")),
        "ipi_total": _number(_field(tax, r"valor do ipi")),
        "icms_base": _number(_field(tax, r"base de calc(?:ulo|\.)? do icms")),
        "icms_total": _number(_field(tax, r"valor do icms")),
        "other_expenses": _number(_field(tax, r"outras desp(?:esas|\.)? acess(?:orias|\.)?")),
        "freight_value": _number(_field(tax, r"valor do frete")),
        "insurance_value": _number(_field(tax, r"valor do seguro")),
        "discount_value": _number(_field(tax, r"desconto")),
        "invoice_total": _number(_field(tax, r"valor total da (?:nota|nf-e)")),
        "complementary_info": "\n".join(_section(lines, _ADDITIONAL)),
        "items": items,
        "pending_danfe_items": pending_items,
    }
