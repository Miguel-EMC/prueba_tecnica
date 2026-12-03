"""Contratos sin autoridad de aprobación para el modelo de lenguaje."""

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PositiveInt = Annotated[int, Field(strict=True, gt=0)]
NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]
BaseUnit = Literal["paquete", "unidad", "kg"]
AssessmentState = Literal["confirmed", "unconfirmed", "incompatible"]


def utcnow() -> datetime:
    return datetime.now(UTC)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Evidence(Contract):
    start_line: PositiveInt
    end_line: PositiveInt
    quote: str = Field(min_length=1)

    @model_validator(mode="after")
    def ordered(self):
        if self.end_line < self.start_line:
            raise ValueError("Intervalo de evidencia inválido")
        return self


class SourceItem(Contract):
    item_id: str
    start_line: PositiveInt
    end_line: PositiveInt
    text: str


class SourceDocument(Contract):
    source_id: str
    filename: str
    sha256: str
    content: str
    supplier_id: str | None
    items: list[SourceItem]


class Requirement(Contract):
    requirement_id: str
    text: str


class PurchaseRequestLine(Contract):
    request_id: str
    description: str
    requirements: list[Requirement]
    demand: PositiveInt
    base_unit: BaseUnit


class Supplier(Contract):
    supplier_id: str
    name: str
    contact: str
    email: str
    delivery: str
    payment: str


class ProcurementPolicy(Contract):
    tax_rate: Decimal = Decimal("0.18")

    @field_validator("tax_rate", mode="before")
    @classmethod
    def rate(cls, value):
        if isinstance(value, float):
            raise ValueError("Usar cadena decimal, no float")
        rate = Decimal(value)
        if not rate.is_finite() or not 0 <= rate <= 1 or rate.as_tuple().exponent < -4:
            raise ValueError("IGV debe estar entre 0 y 1, con hasta cuatro decimales")
        return rate


class ProcurementCase(Contract):
    sources: list[SourceDocument]
    requests: list[PurchaseRequestLine]
    suppliers: list[Supplier]
    policy: ProcurementPolicy


class RequirementAssessment(Contract):
    requirement_id: str
    state: AssessmentState
    reason: str = Field(min_length=1)
    evidence: Evidence | None


class OfferCandidate(Contract):
    source_id: str
    item_id: str
    supplier_id: str
    request_id: str
    description: str
    presentation: str
    units_per_sale: PositiveInt
    base_unit: BaseUnit
    sale_price: str
    currency: Literal["PEN"]
    tax_basis: Literal["includes_tax", "excludes_tax", "unknown"]
    stock_sales: NonNegativeInt | None
    stock_evidence: Evidence | None
    price_evidence: Evidence
    presentation_evidence: Evidence
    tax_evidence: Evidence
    assessments: list[RequirementAssessment]
    validity_days: PositiveInt | None
    valid_until: str | None
    validity_evidence: Evidence | None

    @field_validator("sale_price")
    @classmethod
    def price(cls, value: str) -> str:
        try:
            price = Decimal(value)
        except Exception as exc:
            raise ValueError("Precio decimal inválido") from exc
        if not price.is_finite() or price <= 0 or price.as_tuple().exponent < -2:
            raise ValueError("Precio positivo finito con hasta dos decimales requerido")
        return str(price)

    @property
    def offer_id(self) -> str:
        return f"{self.source_id}:{self.item_id}"


class OfferMatch(Contract):
    """Lo único que el agente decide por artículo: equivalencia y cumplimiento semántico.

    Precio, stock, base fiscal, presentación y sus evidencias son deterministas
    (procurement.validation.derive_offer_fields); el agente nunca los genera.
    """

    # Sin valores por defecto (igual que OfferCandidate): el esquema estricto de OpenAI
    # exige que TODAS las propiedades estén en "required"; la opcionalidad se expresa
    # con el tipo (`| None`), nunca omitiendo el campo.
    source_id: str
    item_id: str
    request_id: str | None  # None = no corresponde a ningún producto solicitado
    exclusion_reason: str | None
    exclusion_evidence: Evidence | None
    assessments: list[RequirementAssessment]
    validity_days: PositiveInt | None
    valid_until: str | None
    validity_evidence: Evidence | None

    @model_validator(mode="after")
    def exclusion_consistent(self):
        if self.request_id is None:
            if not self.exclusion_reason or not self.exclusion_evidence:
                raise ValueError("Exclusión requiere motivo y evidencia")
            if self.assessments:
                raise ValueError("Un artículo excluido no lleva evaluaciones de requisitos")
        elif self.exclusion_reason or self.exclusion_evidence:
            raise ValueError("Motivo de exclusión solo aplica si no hay producto correspondiente")
        return self


class ExcludedItem(Contract):
    """Artículo que el agente determinó que no corresponde a ningún producto solicitado."""

    source_id: str
    item_id: str
    reason: str = Field(min_length=1)
    evidence: Evidence


class Uncertainty(Contract):
    uncertainty_id: str
    kind: Literal["stock", "specification", "validity"]
    source_id: str
    offer_id: str | None
    requirement_id: str | None
    message: str


class ValidatedOffer(Contract):
    candidate: OfferCandidate
    excluded: bool
    reasons: list[str]
    uncertainties: list[Uncertainty]


class Money(Contract):
    net: Decimal
    tax: Decimal
    gross: Decimal


def line_money(offer: OfferCandidate, sales: int, policy: ProcurementPolicy) -> Money:
    if type(sales) is not int or sales < 0:
        raise ValueError("Cantidad de venta entera no negativa requerida")
    price = Decimal(offer.sale_price)
    rounded = lambda value: value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)  # noqa: E731
    if offer.tax_basis == "excludes_tax":
        net = price * sales
        tax = rounded(net * policy.tax_rate)
        return Money(net=net, tax=tax, gross=net + tax)
    if offer.tax_basis == "includes_tax":
        gross = price * sales
        net = rounded(gross / (1 + policy.tax_rate))
        return Money(net=net, tax=gross - net, gross=gross)
    raise ValueError("Base fiscal desconocida")


class Allocation(Contract):
    offer_id: str
    request_id: str
    supplier_id: str
    sales: PositiveInt
    base_quantity: PositiveInt
    money: Money


class OptimizationResult(Contract):
    result_id: str
    validation_id: str
    phase1: str
    phase2: str
    allocations: list[Allocation]
    excess: dict[str, int]
    total: Money
    solver_version: str
    elapsed_seconds: float
    savings_without_offer: dict[str, Decimal | None] = Field(default_factory=dict)

    @property
    def optimal(self) -> bool:
        return self.phase1 == self.phase2 == "OPTIMAL"


class Explanation(Contract):
    offer_id: str
    explanation: str


class ProcurementAnalysis(Contract):
    validation_id: str
    result_id: str
    summary: str
    explanations: list[Explanation]


class HumanVerification(Contract):
    uncertainty_id: str
    source_sha256: str
    positive: bool
    stock_sales: NonNegativeInt | None = None
    valid_until: datetime | None = None
    operator: str = Field(min_length=1)
    note: str = Field(min_length=1)
    timestamp: datetime = Field(default_factory=utcnow)

    @field_validator("operator", "note")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Operador y nota no pueden estar vacíos")
        return value.strip()

    @field_validator("valid_until", "timestamp")
    @classmethod
    def timezone(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("Fecha con zona horaria requerida")
        return value


class PurchaseOrder(Contract):
    order_id: str
    revision_id: str
    supplier: Supplier
    lines: list[Allocation]
    offers: list[OfferCandidate]
    total: Money
    blockers: list[Uncertainty]
    state: Literal["PROVISIONAL", "READY_FOR_APPROVAL", "APPROVED", "REJECTED", "SUPERSEDED"]


def sum_money(lines: list[Money]) -> Money:
    return Money(
        **{
            key: sum((getattr(m, key) for m in lines), Decimal(0))
            for key in ("net", "tax", "gross")
        }
    )


class Revision(Contract):
    revision_id: str
    execution_id: str
    case: ProcurementCase
    candidates: list[OfferCandidate]
    excluded_items: list[ExcludedItem] = Field(default_factory=list)
    verifications: list[HumanVerification]
    result: OptimizationResult
    analysis: ProcurementAnalysis | None
    created_at: datetime
