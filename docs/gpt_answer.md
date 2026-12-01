# Human question:
let's say we need to develop a system to let user upload different kinds of documents: pdf, image, excel, word, markdown, any common format, the files are financial information, such as invoice, project plan, transaction history, any other real use cases,
to parse these different documents' useful information, maybe a value, a date, a yet/no based on content, etc, what's the best advanced parsing system with no-AI and AI assistance

# ChatGPT answer:
Yes. For financial documents, I would build this as a **cascaded document intelligence platform**, not as “upload file → send whole thing to an LLM.”

The strongest architecture is:

**native deterministic parsing → OCR/layout extraction → rule-based extraction → AI semantic extraction → validation/reconciliation → confidence + evidence → human review when necessary.**

That gives you the accuracy and auditability of conventional parsing while still handling messy real-world documents.

## 1. The architecture I would recommend

```text
                     ┌──────────────────────┐
                     │     Upload API       │
                     │ PDF/XLSX/DOCX/IMG... │
                     └──────────┬───────────┘
                                │
                     ┌──────────▼───────────┐
                     │ Security / Inspection│
                     │ MIME, AV, limits,    │
                     │ hash, encryption     │
                     └──────────┬───────────┘
                                │
                     ┌──────────▼───────────┐
                     │   File Type Router   │
                     └──────────┬───────────┘
                                │
          ┌─────────────────────┼──────────────────────┐
          │                     │                      │
      PDF/Image              Excel/CSV              Word/MD/HTML
          │                     │                      │
      PDF parser           Native cells           Native structure
          │                 formulas/types        paragraphs/tables
          │                     │                      │
    scanned pages?               └─────────┬────────────┘
       │     │                            │
      yes    no                           │
       │     │                            │
      OCR    text                         │
       └─────┴────────────────────────────┘
                     │
              Canonical Document
                     │
       ┌─────────────┴─────────────┐
       │                           │
 Deterministic extraction       AI extraction
 regex / anchors / tables       semantic/VLM/LLM
 calculations / rules           classification/Q&A
       │                           │
       └─────────────┬─────────────┘
                     │
             Candidate Resolver
                     │
              Validation Engine
                     │
            Confidence / Evidence
                     │
            ┌────────┴────────┐
            │                 │
       High confidence    Low/conflicting
            │                 │
           API           Human review
```

The important principle is that **AI is one extraction engine, not the foundation of the file parser**.

Apache Tika is a good example of the ingestion philosophy: its current parser ecosystem handles Office formats, PDF, Markdown, HTML, XML, archives and many other file types, while exposing a common interface. Its PDF path can also hand images/pages to OCR or vision models when needed. [tika.apache.org](https://tika.apache.org/docs/4.2.x/formats.html)

---

# 2. Do not normalize everything to PDF

This is one of the most common architecture mistakes.

Suppose someone uploads this Excel workbook:

| A | B | C |
|---|---|---|
| Invoice | INV-234 | |
| Subtotal | 1200 | |
| Tax | `=B2*0.07` | |
| Total | `=B2+B3` | |

If you render it to PDF and OCR it, you lose useful information:

- cell address
- cell type
- formula
- numeric value
- worksheet
- hidden rows/columns
- named ranges
- merged cells
- relationships between cells

Instead:

**XLS/XLSX → native spreadsheet parser**

**DOC/DOCX → native Word parser**

**CSV → CSV parser**

**JSON/XML → actual structured parser**

**Markdown/HTML → DOM/AST parser**

**PDF → PDF parser**

**scanned PDF/image → OCR/layout engine**

Apache Tika can be a good general-purpose router, but for important formats I would still use specialized libraries underneath it. Tika itself uses Apache POI for Microsoft Office extraction and PDFBox for PDF parsing. [tika.apache.org](https://tika.apache.org/docs/4.2.x/formats.html)

---

# 3. Create one Canonical Document Model

This is probably the most important component in the system.

Every parser should produce roughly the same internal representation:

```json
{
  "document_id": "doc_123",
  "mime_type": "application/pdf",
  "document_type": "invoice",
  "pages": [
    {
      "page": 1,
      "blocks": [
        {
          "id": "b14",
          "type": "text",
          "text": "Invoice Date: November 15, 2026",
          "bbox": [120, 210, 410, 240]
        }
      ],
      "tables": []
    }
  ],
  "metadata": {},
  "source": {}
}
```

For Excel, the same model might contain:

```json
{
  "type": "cell",
  "sheet": "Transactions",
  "address": "F23",
  "value": 1250.34,
  "formatted_value": "$1,250.34",
  "formula": "=SUM(F5:F22)"
}
```

For Word:

```json
{
  "type": "paragraph",
  "section": "Project Approval",
  "paragraph_id": "p54",
  "text": "The project was approved by the steering committee."
}
```

Now everything above the parsing layer can operate independently of the original format.

---

# 4. Then define an Extraction Schema

Don't tell the extraction engine:

> Find useful information.

Tell it exactly what your business needs.

For example:

```json
{
  "document_type": "invoice",
  "fields": {
    "invoice_number": {
      "type": "string",
      "required": true
    },
    "invoice_date": {
      "type": "date"
    },
    "due_date": {
      "type": "date"
    },
    "subtotal": {
      "type": "money"
    },
    "tax": {
      "type": "money"
    },
    "total": {
      "type": "money"
    },
    "purchase_order": {
      "type": "string"
    }
  }
}
```

The schema becomes a contract between parsing, AI, validation and downstream applications.

I would maintain a **schema registry** such as:

```text
invoice.v3
bank_statement.v2
transaction_history.v4
project_plan.v1
purchase_order.v2
receipt.v2
pay_stub.v3
tax_document.v2
contract.v5
```

That also lets you reprocess documents when your requirements change.

---

# 5. The no-AI extraction layer

You can get surprisingly far without generative AI.

I would use a deterministic engine capable of:

1. Exact structure extraction from Excel/CSV/JSON/XML, anchor/label matching such as `Invoice Date:` → value to the right, regex and typed parsing for dates/money/account numbers, table detection and column mapping, business rules and calculations, plus cross-field reconciliation and validation.

For example:

```text
Invoice Date: 11/15/2026
Due Date:     12/15/2026
Total Due:    $14,382.42
```

Rules:

```text
/invoice\s*(date|dt)/i
/due\s*(date|on)/i
/(amount|total)\s*(due)?/i
```

Then normalize:

```json
{
  "invoice_date": "2026-11-15",
  "due_date": "2026-12-15",
  "total": {
    "amount": 14382.42,
    "currency": "USD"
  }
}
```

The deterministic layer should be preferred whenever the source is inherently structured.

For example, a transaction-history XLSX should generally **not involve an LLM at all**.

---

# 6. But add a validation engine after extraction

Financial extraction should never be just:

```text
parser → value
```

It should be:

```text
parser
   ↓
candidate value
   ↓
normalization
   ↓
business validation
   ↓
cross-field validation
   ↓
confidence
```

For an invoice you can check:

```text
subtotal + tax + shipping - discounts ≈ invoice total
```

For a bank statement:

```text
opening balance
+ credits
- debits
≈ closing balance
```

For project dates:

```text
project_start <= milestone_date <= project_end
```

For transactions:

```text
transaction date <= posting date + allowed tolerance
```

These checks often catch errors that both OCR and LLMs miss.

---

# 7. AI becomes extremely useful for semantic extraction

Now consider this question:

> Has this project received executive approval?

There may be no field called:

```text
Executive Approval: Yes
```

Instead the document might say:

> Following the November 7 steering committee meeting, funding authorization was granted and implementation may proceed.

A regex system struggles here.

An LLM can infer:

```json
{
  "executive_approval": "yes"
}
```

But I strongly recommend **three states rather than a Boolean**:

```text
YES
NO
UNKNOWN
```

Otherwise models get pressured into inventing an answer.

An AI response should look more like:

```json
{
  "value": "YES",
  "confidence": 0.91,
  "evidence": [
    {
      "page": 4,
      "text": "funding authorization was granted and implementation may proceed"
    }
  ]
}
```

The evidence is more important than the answer itself.

---

# 8. AI should operate on evidence, not blindly on the whole file

I would generally avoid:

```text
100-page PDF
    ↓
LLM
    ↓
"tell me the invoice date"
```

Instead:

```text
100-page PDF
    ↓
layout/parser
    ↓
sections/pages/tables
    ↓
candidate retrieval
    ↓
3 relevant blocks
    ↓
LLM
```

For example:

```text
Question:
"Was the project approved?"

Candidate sections:

Page 13 — Project Status
Page 17 — Steering Committee Decision
Page 20 — Funding Authorization
```

Send those to the semantic extraction model.

You get better accuracy, substantially lower token usage and much better explainability.

---

# 9. Use Vision AI selectively

Vision-language models are useful when meaning depends on layout rather than text alone.

Examples include checkboxes, oddly structured invoices, scanned tables, handwriting, signatures, highlighted values, multi-column financial statements and documents where OCR reading order is wrong.

This is where modern document-AI services can sit behind your abstraction layer.

Azure Document Intelligence currently has prebuilt models for things such as invoices, bank statements, pay stubs, tax documents, contracts and credit cards, in addition to custom classification and extraction. [Microsoft Learn](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/model-overview?view=doc-intel-4.0.0)

Google Document AI similarly exposes OCR/layout processors and specialized processors for bank statements, invoices, expenses, pay stubs and W-2s, along with custom extraction, classification and splitting. [Google Cloud Documentation](https://docs.cloud.google.com/document-ai/docs/create-processor)

AWS Textract's core document analysis extracts text, forms, tables, query responses and signatures, with specialized processing for invoices and receipts. [AWS Documentation](https://docs.aws.amazon.com/textract/latest/dg/?utm_source=chatgpt.com)

I would hide any of these behind something like:

```text
DocumentIntelligenceProvider
    analyzeLayout()
    extractTables()
    extractKeyValues()
    analyzeInvoice()
    analyzeBankStatement()
```

That way you aren't married to one vendor.

---

# 10. What I would actually use for each file type

| Input | First choice | AI fallback |
|---|---|---|
| CSV | native parser | almost never |
| XLS/XLSX | Apache POI/openpyxl | semantic interpretation only |
| JSON | JSON parser | semantic mapping |
| XML | XML parser | semantic mapping |
| Markdown | AST/parser | semantic interpretation |
| HTML | DOM parser | semantic interpretation |
| DOCX | native OOXML parser | semantic fields |
| text PDF | PDFBox/PyMuPDF | complex layout/semantics |
| scanned PDF | OCR + layout | vision model |
| JPG/PNG/TIFF | OCR/layout | vision model |
| invoice | native/OCR + invoice parser | semantic fallback |
| bank statement | native/table parser | document AI |
| transaction history | structured table parser | anomaly/meaning analysis |
| project plan | native Word/Excel parser | semantic extraction |
| contract | native text/layout | semantic extraction |

---

# 11. The field result should contain provenance

Never return just:

```json
{
  "due_date": "2026-12-15"
}
```

Return:

```json
{
  "field": "due_date",
  "type": "date",

  "value": "2026-12-15",
  "raw_value": "December 15, 2026",

  "confidence": 0.982,

  "method": "anchor_rule",

  "evidence": {
    "document_id": "doc_391",
    "page": 1,
    "block_id": "block_42",
    "bbox": [120, 340, 350, 375],
    "text": "Payment Due: December 15, 2026"
  },

  "validation": {
    "valid_date": true,
    "after_invoice_date": true
  },

  "parser_version": "invoice-v4.2"
}
```

For Excel:

```json
"evidence": {
  "sheet": "Summary",
  "cell": "G17"
}
```

That makes your platform auditable.

For financial workflows, this matters enormously.

---

# 12. Confidence should not simply be “whatever the LLM says”

I would compute confidence from several signals.

For example:

```text
Final Confidence
 =
 extraction confidence
 × evidence quality
 × validation score
 × document quality
 × agreement score
```

Imagine:

```text
OCR candidate       $18,392.44
Rule candidate      $18,392.44
AI candidate        $18,392.44
Invoice math        checks out
```

Confidence should be extremely high.

But:

```text
OCR candidate       $18,392.44
AI candidate        $18,892.44
Invoice math        fails
```

should automatically trigger review.

This concept of **agreement between independent extractors** is very powerful.

---

# 13. Use an extraction cascade to control cost

The production pipeline I'd use is roughly:

```text
                   Document
                      │
            ┌─────────▼─────────┐
            │ Native extraction │
            └─────────┬─────────┘
                      │
                enough data?
                /          \
              yes           no
              │              │
           Rules        OCR/Layout
              │              │
           valid?         enough?
          /    \          /    \
        yes     no      yes     no
         │       │       │       │
      return     └───────┴──► LLM
                              │
                        validation
                              │
                   ┌──────────┴─────────┐
                   │                    │
               confident             uncertain
                   │                    │
                return             review queue
```

So an XLSX transaction file might cost essentially nothing in AI inference.

A clean invoice might require OCR but no LLM.

A weird 40-page project proposal might require an LLM for three semantic fields.

A poor photograph of an invoice may require a VLM.

That is much more economical than sending every upload to the most powerful model.

---

# 14. Separate classification from extraction

Another useful architectural pattern is:

```text
unknown document
       ↓
classifier
       ↓
┌───────────────┐
│ invoice       │
│ bank statement│
│ project plan  │
│ contract      │
│ receipt       │
│ tax document  │
│ unknown       │
└───────┬───────┘
        ↓
document-specific schema
        ↓
extractor
```

Classification can start deterministic:

```text
contains "INVOICE"
+ invoice number
+ amount due
→ likely invoice
```

Then AI can resolve ambiguous documents.

Current enterprise document-AI platforms explicitly support this extraction/classification pattern; Azure exposes custom classifiers/extractors and Google exposes custom classification, extraction and document splitting processors. [Microsoft Learn](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/model-overview?view=doc-intel-4.0.0)

---

# 15. A realistic technical stack

If I were building this today and wanted portability, I'd roughly choose:

| Layer | Possible implementation |
|---|---|
| Upload/API | Java/.NET/Python/Go service |
| Blob storage | S3 / Azure Blob / GCS |
| Workflow | Temporal or cloud queue/workers |
| File identification | libmagic + Apache Tika |
| Generic parsing | Apache Tika |
| PDF | PDFBox / PyMuPDF |
| Excel | Apache POI / openpyxl |
| Word | Apache POI / python-docx / OOXML |
| CSV | native/Polars |
| HTML | jsoup/BeautifulSoup |
| OCR | Tesseract or cloud OCR |
| Advanced layout | Azure DI / Google Document AI / Textract |
| AI semantic extraction | LLM/VLM behind an internal interface |
| Rules | CEL / JSONLogic / custom rules engine |
| Canonical data | JSON |
| Operational DB | PostgreSQL/JSONB |
| Full-text search | OpenSearch/Elasticsearch if needed |
| Raw files | Object storage |
| Human review | internal review application |

I would **not** require a vector database for basic document parsing. Add one only when you actually need semantic retrieval or document Q&A.

---

# 16. Financial document security needs to be part of the parser

Because you're dealing with potentially sensitive financial information, the ingestion boundary should also handle things such as malware scanning, MIME verification using file signatures rather than extensions, encrypted/password-protected files, decompression bombs, macro-containing Office documents, maximum pages/file sizes, tenant isolation, encryption, restricted logging and retention policies.

And importantly:

**never execute spreadsheet macros or arbitrary formulas from an uploaded workbook.**

You are inspecting documents, not trusting them.

---

# 17. Some realistic extraction use cases

| Document | Extracted fields / decisions |
|---|---|
| Invoice | vendor, invoice #, PO #, date, due date, subtotal, tax, total, line items |
| Bank statement | account, period, beginning balance, ending balance, transactions |
| Transaction export | date, merchant, amount, category, debit/credit |
| Project plan | owner, start/end dates, budget, milestones, status |
| Purchase order | PO number, vendor, items, quantities, total |
| Contract | effective date, expiration date, renewal terms, payment obligations |
| Receipt | merchant, date, tax, total |
| Pay stub | employer, pay period, gross/net pay |
| Financial statement | revenue, expenses, assets, liabilities |
| Approval document | “approved?” → YES/NO/UNKNOWN + evidence |
| Budget proposal | requested amount, approved amount, variance |
| Credit document | account details, limits, balances |
| Tax document | document type, year, wages/income, withholding |

Notice that some fields are **syntactic**:

> `Total = $17,394.20`

while others are **semantic**:

> “Has funding been approved?”

Those should go through different extraction paths.

---

# 18. The design principle I'd use

I would characterize the final system as:

> **Evidence-grounded hierarchical document parsing with deterministic-first extraction and AI escalation.**

Or conceptually:

```text
                 TRUST
                  ▲
                  │
       Native structured data
                  │
          deterministic rules
                  │
              OCR/layout
                  │
             Document AI
                  │
              LLM/VLM
                  │
             human review
                  ▼
             FLEXIBILITY
```

The higher you can answer the question in that stack, the better.

Don't ask an LLM to find `Sheet2!D14` when Excel can tell you exactly what is in `Sheet2!D14`.

But don't build 400 regexes to determine whether a project received executive approval when a semantic model can understand the paragraph.

## My recommended production architecture

If this were a system I expected to grow to millions of financial documents, I would make these five pieces first-class components:

**Canonical Document Model + Schema Registry + Extraction Engine + Validation/Confidence Engine + Evidence Store.**

Then underneath the Extraction Engine you plug in:

```text
NativeParser
RuleExtractor
OcrExtractor
DocumentAIExtractor
LLMExtractor
VisionExtractor
```

That architecture lets you start primarily **non-AI**, gradually add AI where it actually improves extraction, compare engines against each other, change model vendors without redesigning your application, and retain an auditable explanation of exactly where every value came from.

It is substantially safer and more scalable than treating an LLM itself as the document parser.