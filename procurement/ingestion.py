"""Registro cerrado de fuentes, sin interpretar las cotizaciones por el agente."""

import csv
import hashlib
import io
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

FILES = (
    "solicitud_compra.csv",
    "proveedores.csv",
    "cotizacion_proveedor_A.csv",
    "cotizacion_proveedor_B.csv",
    "cotizacion_proveedor_C.txt",
)


def load_case(folder: Path, policy: ProcurementPolicy | None = None) -> ProcurementCase:
    return case_from_bytes({name: (folder / name).read_bytes() for name in FILES}, policy)


def case_from_bytes(files: dict[str, bytes], policy=None) -> ProcurementCase:
    if set(files) != set(FILES):
        raise ValueError("Se requieren exactamente los cinco archivos originales del caso")
    if sum(map(len, files.values())) > 3 * 1024**2:
        raise ValueError("Fuentes exceden 3 MiB")
    sources = []
    for name, content in files.items():
        if not content or len(content) > 1024**2:
            raise ValueError(f"{name}: archivo vacío o mayor a 1 MiB")
        text = content.decode("utf-8-sig")
        supplier = (
            name.removeprefix("cotizacion_proveedor_").split(".")[0]
            if name.startswith("cotizacion_proveedor_")
            else None
        )
        items = []
        if supplier:
            if name.endswith(".csv"):
                try:
                    delimiter = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;").delimiter
                except csv.Error as exc:
                    raise ValueError(f"{name}: cabecera CSV inválida") from exc
                reader = csv.reader(io.StringIO(text), delimiter=delimiter, strict=True)
                header = next(reader)
                previous = reader.line_num
                for index, row in enumerate(reader, 1):
                    if len(row) != len(header) or not all(cell.strip() for cell in row):
                        raise ValueError(f"{name}: fila {index} incompleta")
                    items.append(
                        SourceItem(
                            item_id=str(index),
                            start_line=previous + 1,
                            end_line=reader.line_num,
                            text="\n".join(text.splitlines()[previous : reader.line_num]),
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
                sha256=hashlib.sha256(content).hexdigest(),
                content=text,
                supplier_id=supplier,
                items=items,
            )
        )
    by_name = {s.filename: s for s in sources}
    requests = []
    for row in csv.DictReader(io.StringIO(by_name[FILES[0]].content)):
        specs = [row["producto"], *[s.strip() for s in row["especificacion"].split(",")]]
        requests.append(
            PurchaseRequestLine(
                request_id=row["codigo"],
                description=row["producto"],
                demand=int(row["cantidad"]),
                base_unit=row["unidad"],
                requirements=[
                    Requirement(requirement_id=str(i), text=t) for i, t in enumerate(specs)
                ],
            )
        )
    suppliers = [
        Supplier(
            supplier_id=r["id"],
            name=r["razon_social"],
            contact=r["contacto"],
            email=r["correo"],
            delivery=r["plazo_entrega"],
            payment=r["forma_pago"],
        )
        for r in csv.DictReader(io.StringIO(by_name[FILES[1]].content))
    ]
    if not requests or len({r.request_id for r in requests}) != len(requests):
        raise ValueError("Solicitud vacía o códigos repetidos")
    if not suppliers or len({s.supplier_id for s in suppliers}) != len(suppliers):
        raise ValueError("Proveedores vacíos o repetidos")
    if any(s.supplier_id not in {p.supplier_id for p in suppliers} for s in sources if s.items):
        raise ValueError("Proveedor de cotización no registrado")
    return ProcurementCase(
        sources=sources,
        requests=requests,
        suppliers=suppliers,
        policy=policy or ProcurementPolicy(),
    )
