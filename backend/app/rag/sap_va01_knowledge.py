from app.rag.models import Document


SAP_VA01_KNOWLEDGE: list[Document] = [
    Document(
        text=(
            "SAP VA01 is used to create a sales order. "
            "A sales order records customer demand for products or services "
            "and contains information such as order type, organizational data, "
            "business partners, materials, quantities, dates, pricing and other "
            "relevant order information."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="VA01 Overview",
    ),

    Document(
        text=(
            "VA01 Order Type: The order type controls the business process "
            "used when creating the sales order. The selected order type must "
            "be valid for the sales order creation scenario."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Order Type",
    ),

    Document(
        text=(
            "VA01 Sales Organization: Sales organization is part of the "
            "organizational data used for the sales order. The entered value "
            "must be valid for the relevant sales process."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Organizational Data",
    ),

    Document(
        text=(
            "VA01 Distribution Channel and Division: Distribution channel "
            "and division form part of the sales area used by the sales order. "
            "The combination must be valid for the business scenario."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Organizational Data",
    ),

    Document(
        text=(
            "VA01 Sold-to Party: The sold-to party identifies the customer "
            "placing the order. Customer-related master data and validity can "
            "affect whether the customer can be used in the sales order."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Business Partner",
    ),

    Document(
        text=(
            "VA01 Ship-to Party: The ship-to party identifies the customer "
            "or location to which goods are delivered. Relevant customer "
            "master data and partner determination can affect the value."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Business Partner",
    ),

    Document(
        text=(
            "VA01 Material: A material entered in a sales order must be "
            "valid for the relevant sales scenario. Material master data, "
            "sales-area data, status and other business rules can affect "
            "whether the material can be entered."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Material",
    ),

    Document(
        text=(
            "VA01 Quantity: Quantity specifies how much of a material is "
            "requested. The quantity must be entered using a valid unit of "
            "entry. A quantity-related failure should not automatically be "
            "interpreted as an out-of-stock condition unless the report or "
            "retrieved evidence explicitly indicates a stock or availability "
            "problem."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Quantity",
    ),

    Document(
        text=(
            "VA01 Unit of Entry: The unit of entry specifies the unit in "
            "which the quantity is entered. The unit should be valid for the "
            "material and the transaction context. A mismatch or invalid unit "
            "can require checking the material's relevant units and the "
            "entered quantity."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Quantity and Unit",
    ),

    Document(
        text=(
            "VA01 Requested Delivery Date: The requested delivery date "
            "represents the date requested for delivery. SAP may perform "
            "date-related checks based on the transaction and configured "
            "business rules. An error at this stage should be investigated "
            "using the actual system message and relevant order data."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Delivery Date",
    ),

    Document(
        text=(
            "VA01 Availability Check: Depending on the scenario and system "
            "configuration, SAP may perform availability-related checks "
            "for requested quantities and dates. A quantity error alone does "
            "not prove that stock is unavailable. The actual SAP message and "
            "availability result should be checked."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Availability",
    ),

    Document(
        text=(
            "VA01 Pricing: Sales order processing can include pricing "
            "determination. If pricing fails or is incomplete, investigate "
            "the actual message and relevant pricing conditions or master "
            "data rather than assuming a specific configuration problem."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Pricing",
    ),

    Document(
        text=(
            "VA01 Save Sales Order: Saving the sales order causes SAP to "
            "validate the order and persist it if all required checks are "
            "successful. If saving fails, the actual SAP message should be "
            "reviewed before determining the root cause."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Save",
    ),

    Document(
        text=(
            "VA01 Troubleshooting: When a VA01 step fails, first identify "
            "the exact action, field and entered value. Then inspect the "
            "actual SAP response or error message. Next check relevant "
            "master data, organizational data, units, dates, availability, "
            "pricing or configuration only when supported by the error and "
            "retrieved knowledge. Do not infer a specific root cause from "
            "the action alone."
        ),
        source="sap_knowledge",
        document_name="SAP VA01 Built-in Knowledge",
        report_id=None,
        section="Troubleshooting",
    ),
]