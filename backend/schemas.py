import re
from typing import Optional, Dict, Any
from pydantic import BaseModel, field_validator


def _clean_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = re.sub(r"[^\d.\-]", "", str(val))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


class CommercialInvoiceSchema(BaseModel):
    invoice_no: str = ""
    invoice_date: str = ""
    seller: str = ""
    buyer: str = ""
    hs_code: str = ""
    description: str = ""
    quantity: Optional[float] = None
    gross_weight: Optional[float] = None
    total_amount: Optional[float] = None
    currency: str = "USD"

    @field_validator("quantity", "gross_weight", "total_amount", mode="before")
    @classmethod
    def parse_numbers(cls, v):
        return _clean_float(v)


class BillOfLadingSchema(BaseModel):
    bl_no: str = ""
    shipper: str = ""
    consignee: str = ""
    port_of_loading: str = ""
    port_of_discharge: str = ""
    shipped_date: str = ""
    hs_code: str = ""
    gross_weight: Optional[float] = None
    container_no: str = ""

    @field_validator("gross_weight", mode="before")
    @classmethod
    def parse_numbers(cls, v):
        return _clean_float(v)


class PackingListSchema(BaseModel):
    packing_list_no: str = ""
    packages: Optional[int] = None
    net_weight: Optional[float] = None
    gross_weight: Optional[float] = None
    hs_code: str = ""
    description: str = ""

    @field_validator("net_weight", "gross_weight", mode="before")
    @classmethod
    def parse_numbers(cls, v):
        return _clean_float(v)

    @field_validator("packages", mode="before")
    @classmethod
    def parse_int(cls, v):
        f = _clean_float(v)
        return int(f) if f is not None else None


class CertificateOfOriginSchema(BaseModel):
    certificate_no: str = ""
    exporter: str = ""
    country_of_origin: str = ""
    hs_code: str = ""
    issue_date: str = ""


class LCTermsInput(BaseModel):
    lc_number: Optional[str] = None
    latest_shipment_date: Optional[str] = None
    port_of_loading: Optional[str] = None
    country_of_origin: Optional[str] = None
    lc_amount: Optional[float] = None
    currency: str = "USD"