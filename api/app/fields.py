"""Single source of truth for canonical field keys and per-doc-type required fields."""

FIELD_KEYS = [
    "po_no", "invoice_no", "invoice_date", "buyer_name", "buyer_address", "seller_name",
    "seller_iec", "consignee", "product_description", "hs_code", "quantity", "unit",
    "unit_price", "total_value", "currency", "incoterm", "fob_value", "net_weight_kg",
    "gross_weight_kg", "package_count", "port_of_loading", "port_of_discharge",
    "destination_country",
]

DOC_TYPES = ["PO", "CI", "PL", "SI", "SB", "DRUG_EXPORT_LICENCE", "MSDS", "HEALTH_CERT", "OTHER"]
SOURCE_FORMATS = ["pdf", "image", "xlsx", "csv", "email"]

NUMERIC_FIELDS = {"quantity", "unit_price", "total_value", "fob_value", "net_weight_kg",
                  "gross_weight_kg", "package_count"}
DATE_FIELDS = {"invoice_date"}

# Transcribed from the table in docs/04_DATA_SCHEMA.md ("invoice_no / date" = both keys, etc.)
REQUIRED_FIELDS: dict[str, list[str]] = {
    "PO": ["po_no", "buyer_name", "seller_name", "seller_iec", "product_description",
           "quantity", "unit", "unit_price", "total_value", "currency", "incoterm"],
    "CI": ["po_no", "invoice_no", "invoice_date", "buyer_name", "seller_name", "seller_iec",
           "consignee", "product_description", "hs_code", "quantity", "unit", "unit_price",
           "total_value", "currency", "incoterm", "fob_value", "port_of_loading",
           "port_of_discharge", "destination_country"],
    "PL": ["invoice_no", "invoice_date", "buyer_name", "consignee", "product_description",
           "quantity", "unit", "net_weight_kg", "gross_weight_kg", "package_count"],
    "SI": ["buyer_name", "seller_name", "seller_iec", "consignee", "product_description",
           "hs_code", "incoterm", "net_weight_kg", "gross_weight_kg", "package_count",
           "port_of_loading", "port_of_discharge", "destination_country"],
    "SB": ["invoice_no", "invoice_date", "buyer_name", "seller_name", "seller_iec", "consignee",
           "product_description", "hs_code", "quantity", "unit", "total_value", "currency",
           "fob_value", "net_weight_kg", "gross_weight_kg", "package_count",
           "port_of_loading", "port_of_discharge", "destination_country"],
}

assert all(k in FIELD_KEYS for ks in REQUIRED_FIELDS.values() for k in ks)


_ACRONYMS = {word.lower(): word for word in ("PO", "HS", "IEC", "FOB", "CI", "PL", "SI", "SB", "INR", "USD")}
_DOCUMENT_NAMES = {
    "PO": "Purchase Order", "CI": "Commercial Invoice", "PL": "Packing List",
    "SI": "Shipping Instructions", "SB": "Shipping Bill", "MSDS": "MSDS",
}


def field_label(key: str) -> str:
    words = key.split("_")
    labels = [_ACRONYMS.get(word.lower(), word.capitalize() if i == 0 else word)
              for i, word in enumerate(words)]
    if len(labels) > 1 and labels[-1] == "kg":
        labels[-1] = "(kg)"
    return " ".join(labels)


def document_label(doc_type: str) -> str:
    return _DOCUMENT_NAMES.get(doc_type, doc_type.replace("_", " ").title())
