"""Registro de fuentes clasificadas por contenido (columnas/formato), no por nombre fijo."""

import csv
import hashlib
import io
import re
import unicodedata
from pathlib import Path

from procurement.models import (
    ProcurementCase,
    ProcurementPolicy,
    PurchaseRequestLine,
    Requirement,
    SourceDocument,
    SourceItem,
    Supplier,
)

# Los cinco archivos originales del caso: siguen funcionando (son un caso más del
# formato general de abajo), pero ya no son obligatorios ni se exigen por nombre.
FILES = (
    "solicitud_compra.csv",
    "proveedores.csv",
    "cotizacion_proveedor_A.csv",
    "cotizacion_proveedor_B.csv",
    "cotizacion_proveedor_C.txt",
)

REQUEST_KEYWORDS = ("codigo", "producto", "cantidad", "unidad")
SUPPLIER_KEYWORDS = ("razon", "contacto", "correo")


class UnresolvedSupplierError(ValueError):
    """Una cotización no se pudo asociar a un proveedor registrado sin ambigüedad."""

    def __init__(self, filename: str, candidates: list[str], options: list[str]):
        self.filename = filename
        self.candidates = candidates
        self.options = options  # todos los supplier_id registrados, para elegir en la UI
        detail = "varios coinciden: " + ", ".join(candidates) if candidates else "ninguno coincide"
        super().__init__(f"{filename}: no se pudo determinar el proveedor ({detail})")


def load_case(folder: Path, policy: ProcurementPolicy | None = None) -> ProcurementCase:
    return case_from_bytes({name: (folder / name).read_bytes() for name in FILES}, policy)


def _sniff_csv(name: str, text: str):
    if not name.casefold().endswith(".csv"):
        return None, None
    try:
        delimiter = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;").delimiter
        header = next(csv.reader(io.StringIO(text), delimiter=delimiter, strict=True))
    except (csv.Error, IndexError, StopIteration) as exc:
        raise ValueError(f"{name}: cabecera CSV inválida") from exc
    return header, delimiter


def _has_keywords(header, keywords) -> bool:
    return header is not None and all(
        any(keyword in _fold(column) for column in header) for keyword in keywords
    )


def _column(name, header, *keywords) -> str:
    matches = [c for c in header if any(k in _fold(c) for k in keywords)]
    if len(matches) != 1:
        raise ValueError(f"{name}: columna ambigua o ausente para {'/'.join(keywords)}")
    return matches[0]


def _fold(text: str) -> str:
    """Casefold sin tildes/diacríticos: nombres y nombres de archivo no siempre los usan igual."""
    stripped = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )
    return stripped.casefold()


def _tokens(text: str) -> set[str]:
    return set(re.split(r"[^a-z0-9]+", _fold(text))) - {""}


def _match_supplier(filename: str, text: str, suppliers: list[Supplier]) -> str:
    haystack_content = _fold(text[:2000])
    filename_tokens = _tokens(filename.rsplit(".", 1)[0])
    # El nombre completo del proveedor es más específico que su código corto (p. ej.
    # "A"), así que se prueba primero en el contenido para evitar falsos positivos.
    # El código corto se compara por TOKEN completo (nunca subcadena): "A" no debe
    # coincidir con la "a" de "cotizacion", ni "C" con la de "cotizacion_proveedor".
    by_name_in_content = [s.supplier_id for s in suppliers if _fold(s.name) in haystack_content]
    if len(by_name_in_content) == 1:
        return by_name_in_content[0]
    by_id_in_content = [
        s.supplier_id for s in suppliers if _fold(s.supplier_id) in _tokens(haystack_content)
    ]
    if len(by_id_in_content) == 1:
        return by_id_in_content[0]
    # Tokens de 1 letra ("S.A.C.", "E.I.R.L.") son ruido de la razón social, no una
    # palabra del nombre: se ignoran para no exigir que el archivo también los tenga.
    by_name_in_filename = [
        s.supplier_id
        for s in suppliers
        if (meaningful := {t for t in _tokens(s.name) if len(t) > 1})
        and meaningful <= filename_tokens
    ]
    if len(by_name_in_filename) == 1:
        return by_name_in_filename[0]
    by_id_in_filename = [
        s.supplier_id for s in suppliers if _fold(s.supplier_id) in filename_tokens
    ]
    if len(by_id_in_filename) == 1:
        return by_id_in_filename[0]
    candidates = sorted(
        {*by_name_in_content, *by_id_in_content, *by_name_in_filename, *by_id_in_filename}
    )
    raise UnresolvedSupplierError(filename, candidates, [s.supplier_id for s in suppliers])


def case_from_bytes(
    files: dict[str, bytes],
    policy: ProcurementPolicy | None = None,
    supplier_overrides: dict[str, str] | None = None,
) -> ProcurementCase:
    supplier_overrides = supplier_overrides or {}
    if len(files) < 3:
        raise ValueError("Se requieren al menos solicitud, proveedores y una cotización")
    if sum(map(len, files.values())) > 3 * 1024**2:
        raise ValueError("Fuentes exceden 3 MiB")
    parsed = {}
    for name, content in files.items():
        if name.rsplit(".", 1)[-1].casefold() not in {"csv", "txt"}:
            raise ValueError(f"{name}: solo se aceptan archivos .csv o .txt")
        if not content or len(content) > 1024**2:
            raise ValueError(f"{name}: archivo vacío o mayor a 1 MiB")
        text = content.decode("utf-8-sig")
        header, delimiter = _sniff_csv(name, text)
        parsed[name] = (text, header, delimiter)

    request_names = [n for n, (_, h, _) in parsed.items() if _has_keywords(h, REQUEST_KEYWORDS)]
    supplier_names = [n for n, (_, h, _) in parsed.items() if _has_keywords(h, SUPPLIER_KEYWORDS)]
    if len(request_names) != 1:
        raise ValueError(
            "Se requiere exactamente un archivo de solicitud "
            "(columnas tipo codigo/producto/cantidad/unidad)"
        )
    if len(supplier_names) != 1:
        raise ValueError(
            "Se requiere exactamente un archivo de proveedores "
            "(columnas tipo razon_social/contacto/correo)"
        )
    request_name, supplier_name = request_names[0], supplier_names[0]
    quotation_names = [n for n in parsed if n not in {request_name, supplier_name}]
    if not quotation_names:
        raise ValueError("Se requiere al menos una cotización además de solicitud y proveedores")

    supplier_text, supplier_header, supplier_delim = parsed[supplier_name]
    col_id = _column(supplier_name, supplier_header, "id")
    col_name = _column(supplier_name, supplier_header, "razon", "nombre")
    col_contact = _column(supplier_name, supplier_header, "contacto")
    col_email = _column(supplier_name, supplier_header, "correo", "email")
    col_delivery = _column(supplier_name, supplier_header, "plazo", "entrega")
    col_payment = _column(supplier_name, supplier_header, "forma", "pago")
    suppliers = [
        Supplier(
            supplier_id=row[col_id],
            name=row[col_name],
            contact=row[col_contact],
            email=row[col_email],
            delivery=row[col_delivery],
            payment=row[col_payment],
        )
        for row in csv.DictReader(io.StringIO(supplier_text), delimiter=supplier_delim)
    ]
    if not suppliers or len({s.supplier_id for s in suppliers}) != len(suppliers):
        raise ValueError("Proveedores vacíos o repetidos")

    sources = [
        SourceDocument(
            source_id=request_name,
            filename=request_name,
            sha256=hashlib.sha256(files[request_name]).hexdigest(),
            content=parsed[request_name][0],
            supplier_id=None,
            items=[],
        ),
        SourceDocument(
            source_id=supplier_name,
            filename=supplier_name,
            sha256=hashlib.sha256(files[supplier_name]).hexdigest(),
            content=supplier_text,
            supplier_id=None,
            items=[],
        ),
    ]
    for name in quotation_names:
        text, header, delimiter = parsed[name]
        supplier_id = supplier_overrides.get(name) or _match_supplier(name, text, suppliers)
        if supplier_id not in {s.supplier_id for s in suppliers}:
            raise ValueError(f"{name}: proveedor asignado no está registrado")
        items = []
        if header is not None:
            reader = csv.reader(io.StringIO(text), delimiter=delimiter, strict=True)
            header_row = next(reader)
            previous = reader.line_num
            lines = text.splitlines()
            for index, row in enumerate(reader, 1):
                if len(row) != len(header_row) or not all(cell.strip() for cell in row):
                    raise ValueError(f"{name}: fila {index} incompleta")
                items.append(
                    SourceItem(
                        item_id=str(index),
                        start_line=previous + 1,
                        end_line=reader.line_num,
                        text="\n".join(lines[previous : reader.line_num]),
                    )
                )
                previous = reader.line_num
        else:
            for number, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith("- "):
                    items.append(
                        SourceItem(
                            item_id=str(len(items) + 1),
                            start_line=number,
                            end_line=number,
                            text=line,
                        )
                    )
        if not items:
            raise ValueError(f"{name}: no se identificaron artículos")
        sources.append(
            SourceDocument(
                source_id=name,
                filename=name,
                sha256=hashlib.sha256(files[name]).hexdigest(),
                content=text,
                supplier_id=supplier_id,
                items=items,
            )
        )

    req_header, req_delim = parsed[request_name][1], parsed[request_name][2]
    col_codigo = _column(request_name, req_header, "codigo")
    col_producto = _column(request_name, req_header, "producto")
    col_cantidad = _column(request_name, req_header, "cantidad")
    col_unidad = _column(request_name, req_header, "unidad")
    col_especificacion = _column(request_name, req_header, "especificacion")
    requests = []
    for row in csv.DictReader(io.StringIO(parsed[request_name][0]), delimiter=req_delim):
        specs = [row[col_producto], *[s.strip() for s in row[col_especificacion].split(",")]]
        requests.append(
            PurchaseRequestLine(
                request_id=row[col_codigo],
                description=row[col_producto],
                demand=int(row[col_cantidad]),
                base_unit=row[col_unidad],
                requirements=[
                    Requirement(requirement_id=str(i), text=t) for i, t in enumerate(specs)
                ],
            )
        )
    if not requests or len({r.request_id for r in requests}) != len(requests):
        raise ValueError("Solicitud vacía o códigos repetidos")

    return ProcurementCase(
        sources=sources,
        requests=requests,
        suppliers=suppliers,
        policy=policy or ProcurementPolicy(),
    )
