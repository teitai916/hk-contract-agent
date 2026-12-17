"""Template-v0.6 Particulars labels and value types."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ParticularField:
    item: int
    name_zh: str
    name_en: str
    value_type: str
    source: str


_FIELDS = [
    ("項目名稱", "Project Name", "text", "blank"), ("項目地址", "Project Address", "text", "blank"),
    ("最終委託方", "Ultimate Employer", "text", "blank"), ("總承包商", "Main Contractor", "text", "blank"),
    ("上家承包工程簡要說明", "Brief Description of Main Contract Works", "text", "blank"),
    ("分包合同簽訂日", "Date of Sub-Contract", "date", "blank"), ("分包定標日", "Date of Award", "date", "blank"),
    ("分包合同名稱", "Sub-Contract Name", "text", "blank"), ("分包工程簡要說明", "Brief Description of Sub-Contract Works", "text", "blank"),
    ("工地位置", "Location of Site", "text", "blank"), ("上家承包商名稱", "Main Contractor Name", "text", "blank"),
    ("上家承包商註冊地址", "Main Contractor Registered Address", "text", "blank"), ("分判商名稱", "Sub-Contractor Name", "text", "blank"),
    ("分判商註冊地址", "Sub-Contractor Registered Address", "text", "blank"), ("合同監理名稱", "Contract Administrator", "text", "blank"),
    ("工料測量師名稱", "Quantity Surveyor", "text", "blank"), ("計價合約類型", "Pricing Contract Type", "choice", "blank"),
    ("分包合同價", "Sub-Contract Sum", "money", "blank"), ("暫定物料單價偏離處理", "Provisional Material Rates", "text", "blank"),
    ("利潤和管理費附加百分率", "Profit and Attendance Percentages", "percent", "blank"), ("代付行政費百分率", "Administrative Charge Percentage", "percent", "blank"),
    ("進入工地日期及部分", "Possession Date and Section", "list", "blank"), ("分包工程分部名稱", "Sub-Contract Sections", "list", "blank"),
    ("分部工期、開工、竣工、誤期賠償率", "Section Period, Commencement, Completion and Liquidated Damages", "list", "blank"),
    ("正常每天工作時間", "Normal Working Hours", "text", "default"), ("保修期", "Defects Liability Period", "text", "default"),
    ("招標文件清單", "Tender Documents", "list", "blank"), ("投標來往函件清單", "Tender Correspondence", "list", "blank"),
    ("文件釋義優先次序", "Order of Precedence", "list", "blank"), ("保修金百分率", "Retention Percentage", "percent", "default"),
    ("保修金上限", "Retention Cap", "money", "blank"), ("請款到期日", "Application Due Date", "date", "blank"),
    ("批款到期日", "Certification Due Date", "date", "blank"), ("入發票到期日", "Invoice Submission Due Date", "date", "blank"),
    ("付款到期日", "Payment Due Date", "text", "default"), ("可延期／可賠償事件", "Relevant Events", "choice", "blank"),
    ("其他條件及條款", "Other Conditions and Terms", "text", "blank"),
]
PARTICULARS_SCHEMA = tuple(ParticularField(i, *row) for i, row in enumerate(_FIELDS, 1))
