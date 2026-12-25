from decimal import Decimal
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6, max_length=128)
    fullName: str
    organizationName: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refreshToken: str


class LogoutRequest(BaseModel):
    refreshToken: Optional[str] = None


class OrganizationCreateRequest(BaseModel):
    name: str
    state: str = "Gujarat"
    gstin: str = ""


class MemberInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    role: Literal["Owner", "Admin", "Staff", "Viewer"] = "Staff"


class MemberRoleUpdateRequest(BaseModel):
    role: Literal["Owner", "Admin", "Staff", "Viewer"]


class InvitationAcceptRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)


class BusinessProfileUpdateRequest(BaseModel):
    businessName: Optional[str] = None
    legalName: Optional[str] = None
    tradeName: Optional[str] = None
    businessType: Optional[str] = None
    gstin: Optional[str] = None
    pan: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    stateCode: Optional[str] = None
    pincode: Optional[str] = None
    defaultPlaceOfSupply: Optional[str] = None
    logoUrl: Optional[str] = None
    upiId: Optional[str] = None
    bankDetails: Optional[str] = None
    defaultTerms: Optional[str] = None
    authorizedSignatoryName: Optional[str] = None
    authorizedSignatoryDesignation: Optional[str] = None
    signatureUrl: Optional[str] = None


class OrganizationSettingsInput(BaseModel):
    organizationName: Optional[str] = None
    currency: Optional[str] = None
    invoicePrefix: Optional[str] = None
    invoiceSuffix: Optional[str] = Field(default=None, max_length=32)
    invoiceNumberPattern: Optional[str] = Field(default=None, max_length=128)
    invoiceStartNumber: Optional[int] = Field(default=None, ge=1, le=999999)
    invoicePadding: Optional[int] = Field(default=None, ge=1, le=12)
    quotationPrefix: Optional[str] = None
    quotationSuffix: Optional[str] = Field(default=None, max_length=32)
    quotationNumberPattern: Optional[str] = Field(default=None, max_length=128)
    quotationStartNumber: Optional[int] = Field(default=None, ge=1, le=999999)
    quotationPadding: Optional[int] = Field(default=None, ge=1, le=12)
    fiscalYearLabel: Optional[str] = None
    defaultPaymentTerms: Optional[str] = None
    defaultPaymentTermsDays: Optional[int] = Field(default=None, ge=0, le=365)
    defaultGstEnabled: Optional[bool] = None
    defaultGstRate: Optional[Decimal] = Field(default=None, ge=0, le=28)
    taxInclusiveDefault: Optional[bool] = None
    roundOffEnabled: Optional[bool] = None
    whatsappCountryCode: Optional[str] = None
    defaultDocumentNotes: Optional[str] = None
    showBankDetails: Optional[bool] = None
    showUpiQr: Optional[bool] = None
    showSignature: Optional[bool] = None


class OrgSettingsUpdateRequest(BaseModel):
    businessProfile: Optional[BusinessProfileUpdateRequest] = None
    settings: Optional[OrganizationSettingsInput] = None


class TaxLineInput(BaseModel):
    productId: Optional[str] = None
    name: str
    code: Optional[str] = ""
    hsnSac: Optional[str] = ""
    unit: Optional[str] = "Nos"
    quantity: Decimal = Field(gt=0)
    unitPrice: Decimal = Field(ge=0)
    discountPercent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    gstRate: Decimal = Field(default=Decimal("18"), ge=0, le=100)
    taxInclusive: bool = False


class TaxCalculationRequest(BaseModel):
    isGst: bool = True
    placeOfSupply: str = "Gujarat"
    documentDiscountAmount: Decimal = Field(default=Decimal("0"), ge=0)
    items: list[TaxLineInput] = Field(default_factory=list)


class TemplateCreateRequest(BaseModel):
    name: str
    description: Optional[str] = ""
    documentType: str
    paperSize: Optional[str] = None
    paperConfig: dict[str, Any] = Field(default_factory=dict)
    formFields: list[dict[str, Any]] = Field(default_factory=list)
    documentElements: list[dict[str, Any]] = Field(default_factory=list)
    bindings: list[dict[str, Any]] = Field(default_factory=list)
    styling: dict[str, Any] = Field(default_factory=dict)


class TemplateUpdateRequest(BaseModel):
    archive: Optional[bool] = None
    name: Optional[str] = None
    description: Optional[str] = None
    documentType: Optional[str] = None
    paperSize: Optional[str] = None
    paperConfig: Optional[dict[str, Any]] = None
    formFields: Optional[list[dict[str, Any]]] = None
    documentElements: Optional[list[dict[str, Any]]] = None
    bindings: Optional[list[dict[str, Any]]] = None
    styling: Optional[dict[str, Any]] = None


class TemplatePreviewRequest(BaseModel):
    documentNumber: Optional[str] = "INV-2026-0001"
    documentType: Optional[str] = "gst_invoice"
    paperConfig: dict[str, Any] = Field(default_factory=dict)
    formFields: list[dict[str, Any]] = Field(default_factory=list)
    documentElements: list[dict[str, Any]] = Field(default_factory=list)
    bindings: list[dict[str, Any]] = Field(default_factory=list)
    styling: dict[str, Any] = Field(default_factory=dict)
    customFields: dict[str, Any] = Field(default_factory=dict)


class CustomerAddressInput(BaseModel):
    id: Optional[str] = None
    addressType: Literal["Billing", "Shipping", "Branch", "Warehouse"] = "Billing"
    label: Optional[str] = ""
    line1: str
    city: Optional[str] = ""
    state: Optional[str] = "Gujarat"
    stateCode: Optional[str] = None
    pincode: Optional[str] = ""
    contactPerson: Optional[str] = ""
    phone: Optional[str] = ""
    isDefault: bool = False


class CustomerCreateRequest(BaseModel):
    customerName: str
    businessName: Optional[str] = None
    customerType: Literal["Business", "Individual"] = "Business"
    gstRegistrationType: Literal["Regular", "Composition", "Unregistered", "Consumer", "SEZ", "Overseas"] = "Unregistered"
    phone: str
    alternatePhone: Optional[str] = ""
    email: Optional[str] = ""
    alternateEmail: Optional[str] = ""
    gstin: Optional[str] = ""
    pan: Optional[str] = ""
    billingAddress: Optional[str] = ""
    shippingAddress: Optional[str] = ""
    state: str = "Gujarat"
    stateCode: Optional[str] = None
    pincode: Optional[str] = ""
    notes: Optional[str] = ""
    addresses: Optional[list[CustomerAddressInput]] = None


class CustomerUpdateRequest(BaseModel):
    customerName: Optional[str] = None
    businessName: Optional[str] = None
    customerType: Optional[Literal["Business", "Individual"]] = None
    gstRegistrationType: Optional[Literal["Regular", "Composition", "Unregistered", "Consumer", "SEZ", "Overseas"]] = None
    phone: Optional[str] = None
    alternatePhone: Optional[str] = None
    email: Optional[str] = None
    alternateEmail: Optional[str] = None
    gstin: Optional[str] = None
    pan: Optional[str] = None
    billingAddress: Optional[str] = None
    shippingAddress: Optional[str] = None
    state: Optional[str] = None
    stateCode: Optional[str] = None
    pincode: Optional[str] = None
    notes: Optional[str] = None
    isArchived: Optional[bool] = None
    addresses: Optional[list[CustomerAddressInput]] = None


class ProductCategoryCreateRequest(BaseModel):
    name: str
    description: Optional[str] = ""


class ProductCategoryUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class ProductCreateRequest(BaseModel):
    productName: str
    productCode: str
    itemType: Literal["product", "service"] = "product"
    description: Optional[str] = ""
    hsnSac: Optional[str] = ""
    unit: str = "Nos"
    price: Decimal = Field(ge=0)
    purchasePrice: Optional[Decimal] = Field(default=None, ge=0)
    gstRate: Decimal = Field(default=Decimal("18"), ge=0, le=100)
    category: str = "General"
    taxInclusive: bool = False


class ProductUpdateRequest(BaseModel):
    productName: Optional[str] = None
    productCode: Optional[str] = None
    itemType: Optional[Literal["product", "service"]] = None
    description: Optional[str] = None
    hsnSac: Optional[str] = None
    unit: Optional[str] = None
    price: Optional[Decimal] = Field(default=None, ge=0)
    purchasePrice: Optional[Decimal] = Field(default=None, ge=0)
    gstRate: Optional[Decimal] = Field(default=None, ge=0, le=100)
    category: Optional[str] = None
    taxInclusive: Optional[bool] = None
    isArchived: Optional[bool] = None


class InvoiceCreateRequest(BaseModel):
    customerId: str
    templateId: str
    issueDate: Optional[str] = None
    dueDate: Optional[str] = None
    placeOfSupply: Optional[str] = None
    isGst: Optional[bool] = None
    documentDiscountAmount: Decimal = Field(default=Decimal("0"), ge=0)
    customFields: dict[str, Any] = Field(default_factory=dict)
    items: list[TaxLineInput]
    notes: str = ""
    paymentMode: Optional[str] = None
    paymentTerms: Optional[str] = None
    issueImmediately: bool = False
    clientRequestId: Optional[str] = None


class InvoiceUpdateRequest(BaseModel):
    customerId: Optional[str] = None
    templateId: Optional[str] = None
    issueDate: Optional[str] = None
    dueDate: Optional[str] = None
    placeOfSupply: Optional[str] = None
    isGst: Optional[bool] = None
    documentDiscountAmount: Optional[Decimal] = Field(default=None, ge=0)
    customFields: Optional[dict[str, Any]] = None
    items: Optional[list[TaxLineInput]] = None
    notes: Optional[str] = None
    paymentMode: Optional[str] = None
    paymentTerms: Optional[str] = None
    issueImmediately: bool = False


class PaymentCreateRequest(BaseModel):
    amount: Decimal = Field(gt=0)
    paymentDate: Optional[str] = None
    paymentMethod: str = Field(default="Bank Transfer", max_length=48)
    referenceNumber: Optional[str] = Field(default=None, max_length=128)
    notes: Optional[str] = Field(default=None, max_length=1000)


class PaymentReverseRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class QuotationCreateRequest(BaseModel):
    customerId: str
    templateId: str
    issueDate: Optional[str] = None
    validUntil: Optional[str] = None
    placeOfSupply: Optional[str] = None
    isGst: Optional[bool] = None
    documentDiscountAmount: Decimal = Field(default=Decimal("0"), ge=0)
    customFields: dict[str, Any] = Field(default_factory=dict)
    items: list[TaxLineInput] = Field(default_factory=list)
    bodyContent: str = Field(default="", max_length=20000)
    notes: str = ""
    paymentMode: Optional[str] = None
    paymentTerms: Optional[str] = None
    status: Optional[str] = "Draft"
    clientRequestId: Optional[str] = None


class QuotationUpdateRequest(BaseModel):
    customerId: Optional[str] = None
    templateId: Optional[str] = None
    issueDate: Optional[str] = None
    validUntil: Optional[str] = None
    placeOfSupply: Optional[str] = None
    isGst: Optional[bool] = None
    documentDiscountAmount: Optional[Decimal] = Field(default=None, ge=0)
    customFields: Optional[dict[str, Any]] = None
    items: Optional[list[TaxLineInput]] = None
    bodyContent: Optional[str] = Field(default=None, max_length=20000)
    notes: Optional[str] = None
    paymentMode: Optional[str] = None
    paymentTerms: Optional[str] = None
    status: Optional[Literal["Draft", "Sent", "Accepted", "Rejected", "Expired"]] = None


class QuotationIssueRequest(BaseModel):
    status: Literal["Sent", "Accepted", "Rejected", "Expired", "Cancelled"] = "Sent"
    reason: Optional[str] = None


class QuotationTransitionRequest(BaseModel):
    status: Literal["Sent", "Accepted", "Rejected", "Expired", "Cancelled"]
    reason: Optional[str] = None


class QuotationFollowUpRequest(BaseModel):
    followUpDate: Optional[str] = None
    followUpNotes: Optional[str] = None
    markFollowedUp: bool = False
    clearFollowUp: bool = False


class QuotationShareLinkCreateRequest(BaseModel):
    expiresInDays: Optional[int] = Field(default=14, ge=1, le=365)
    allowPdfDownload: bool = True


class PublicQuotationResponseRequest(BaseModel):
    responseType: Literal["Accepted", "Rejected", "ChangesRequested"]
    responderName: str = Field(min_length=1, max_length=255)
    responderEmail: Optional[str] = Field(default=None, max_length=255)
    comment: Optional[str] = Field(default=None, max_length=2000)


class DocumentGenerateRequest(BaseModel):
    kind: Optional[Literal["invoice", "quotation"]] = None


class DocumentShareRequest(BaseModel):
    phone: Optional[str] = None
    kind: Optional[Literal["invoice", "quotation"]] = None
