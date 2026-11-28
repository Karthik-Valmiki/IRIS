# IRIS — Intelligent Regulatory & Metrology Inspection System

<p align="center">
  <strong>Automated Multi-Modal Computer Vision & Deterministic Rule Engine for Legal Metrology (Packaged Commodities) Rules, 2011 Compliance Verification</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%20%7C%203.13-blue.svg?logo=python" alt="Python Version" />
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-15.1-black.svg?logo=next.js" alt="Next.js" />
  <img src="https://img.shields.io/badge/PostgreSQL-16-336791.svg?logo=postgresql" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/Redis-7-DC382D.svg?logo=redis" alt="Redis" />
  <img src="https://img.shields.io/badge/MinIO-S3_Compatible-C72C48.svg?logo=minio" alt="MinIO" />
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED.svg?logo=docker" alt="Docker" />
  <img src="https://img.shields.io/badge/Tests-19%2F19%20Passing-brightgreen.svg" alt="Tests" />
  <img src="https://img.shields.io/badge/Compliance-LMPC_2011-orange.svg" alt="LMPC Compliance" />
</p>

---

## 📋 Executive Overview

**IRIS (Intelligent Regulatory & Metrology Inspection System)** is an enterprise-grade compliance inspection platform engineered to enforce statutory declarations mandated by the **Legal Metrology (Packaged Commodities) Rules, 2011 (LMPC)** under the Department of Consumer Affairs, Government of India.

Pre-packaged commodities sold across e-commerce, retail, and manufacturing hubs must explicitly declare critical consumer safeguards including Maximum Retail Price (MRP inclusive of all taxes), Net Quantity in standard SI units, Manufacturer/Packer/Importer identities, Month/Year of Manufacture, Common/Generic Names, and Consumer Care contacts. Manual enforcement suffers from high latency, human subjectivity, and vulnerability to fraudulent practices like MRP over-stickering.

IRIS addresses this through an **automated 10-stage computer vision, cascade OCR, spatial reasoning, and deterministic AST rule evaluation pipeline**, coupled with an **officer-in-the-loop review portal** and immutable audit logs.

---

## 🏛️ System Architecture

IRIS orchestrates ingestion, image quality gating, text extraction, spatial grouping, evidence fusion, and statutory rule evaluation:

```mermaid
flowchart TD
    A[Package Frames: 1-8 Images] --> B[Stage 1: Quality Gatekeeper]
    B -->|Blur / Glare / DPI Checks| C{6-of-8 Grace?}
    C -->|Fail| D[REJECT: Quality Insufficient]
    C -->|Pass| E[Stage 2: Adaptive Preprocessing]
    E -->|Deskew, CLAHE, Sauvola| F[Stage 3: Cascade OCR]
    F -->|Tier 1 + Fallback Tier 2| G[Stage 4: Spatial & Field Extractor]
    G -->|Anchor BBoxes, SI Normalization| H[Stage 5: Multi-Image Evidence Fusion]
    H -->|Over-stickering Detection & Waterfall| I[Stage 6: Evidence Quality Gate]
    I --> J[Stage 7: Product Classifier]
    J -->|GTIN / Lexicon Matching| K[Stage 8: Temporal Rule Selector]
    K -->|Immutable Rule Version Lock| L[Stage 9: Deterministic LMPC Evaluator]
    L -->|PRESENCE, REGEX, RANGE, FONT| M[Stage 10: Final Decision Engine]
    M --> N{Auto Guards Safe?}
    N -->|Violation Detected| O[NON_COMPLIANT]
    N -->|All Strict Rules Met| P[COMPLIANT]
    N -->|Ambiguity / Guard Triggered| Q[REVIEW_REQUIRED]
    O & P & Q --> R[Officer Review Portal & PDF Report Generator]
```

---

## 🔬 The 10-Stage Inspection Pipeline

| Stage | Name | Description & Capabilities |
| :--- | :--- | :--- |
| **01** | **Quality Gatekeeper** | Assesses Laplacian blur, specular glare ratio, DPI / minimum text resolution, and framing boundaries. Enforces the **6-of-8 Partial Batch Grace Protocol** to accommodate difficult packaging angles. |
| **02** | **Adaptive Preprocessing** | Auto-deskews orientation, applies cubic upscaling, LAB CLAHE contrast normalization, bilateral edge-preserving smoothing, and Sauvola local binarization. |
| **03** | **Cascade OCR** | Hierarchical OCR pipeline: executes ultra-fast Tier 1 inference ($\ge 0.85$ confidence). On sub-optimal crops, triggers ROI-specialized variants (A/B/C) and Tier 2 high-recall fallback ($\ge 0.70$). |
| **04** | **Spatial & Semantic Extractor** | Normalizes bounding boxes to a virtual $1000 \times 1000$ canvas, clusters lines via vertical IoU overlap, performs fuzzy multilingual anchor matching, K-NN spatial neighbor searches, and strict SI/ISO unit normalization. Flags post-dated packaging and non-statutory units immediately. |
| **05** | **Multi-Image Evidence Fusion** | Resolves observations across 8 camera angles. Detects **illegal MRP over-stickering**, cross-validates packaging hierarchies (inner vs. outer carton), and executes a 4-tier confidence resolution waterfall ($\Delta\text{Conf} > 0.35$). |
| **06** | **Evidence Quality Gate** | Evaluates aggregated evidence against CRITICAL, MAJOR, and MINOR severity tiers prior to statutory appraisal. |
| **07** | **Product Classifier** | Matches packages to statutory categories (`FOOD_BEVERAGE_PACKAGED`, `COSMETICS`, `ELECTRONICS`, `GENERAL_PREPACKAGED`) using GTIN-13/14 barcodes and tokenized keyword lexicons. |
| **08** | **Temporal Rule Selector** | Evaluates effective date boundaries to select the exact rule version active at the time of manufacture, immutably locking the rule AST to the inspection record. |
| **09** | **Deterministic LMPC Evaluator** | Executes a zero-hallucination AST evaluator supporting `PRESENCE`, `REGEX`, `RANGE`, `FONT_RATIO` (Principal Display Panel area ratios), and `VISUAL_OVERLAY` primitives. |
| **10** | **Final Decision Engine** | Produces `COMPLIANT`, `NON_COMPLIANT`, `REVIEW_REQUIRED`, or `PROCESSING_FAILED`. Enforces **4 hard-coded auto-decision safety guards** to prevent wrongful automated penalization. |

---

## 📂 Project Directory Layout

```
IRIS/
├── .env.example              # Documented environment template
├── .gitignore                # Production ignore rules (caches, .env, *.db)
├── .dockerignore             # Docker build context optimizations
├── docker-compose.yml        # Multi-container orchestration (Stack)
├── README.md                 # Project architecture & developer documentation
│
├── rules/                    # Statutory Metrology Rule Specifications
│   └── lmpc_standard_v1.yaml # Declarative LMPC Rules 2011 AST definition
│
├── backend/                  # FastAPI Core Backend & Background Workers
│   ├── Dockerfile            # Container configuration for backend services
│   ├── requirements.txt      # Production Python dependencies
│   ├── alembic.ini           # Alembic database migration config
│   ├── pytest.ini            # Pytest test-runner configuration
│   ├── alembic/              # Database migration versions
│   │   └── versions/         # 17-table schema (inspections, rules, audits)
│   ├── app/                  # Application source
│   │   ├── main.py           # FastAPI entrypoint & middleware setup
│   │   ├── worker.py         # Asynchronous Redis background worker
│   │   ├── api/              # RESTful API routing & dependency injection
│   │   │   ├── deps.py       # Auth dependencies & audit logger
│   │   │   └── routes/       # Auth, Inspections, and Admin endpoints
│   │   ├── core/             # Configuration & JWT/Bcrypt security
│   │   ├── db/               # SQLAlchemy engine, session & idempotent seed
│   │   ├── models/           # Declarative ORM models
│   │   ├── schemas/          # Pydantic v2 validation contracts
│   │   └── services/         # Stages 1–10 pipeline implementations & storage
│   └── tests/                # Automated verification test suites
│       ├── conftest.py       # Isolated test database & client fixtures
│       └── test_phase[1-5].py# End-to-end phase verification tests
│
└── frontend/                 # Next.js 15 Modern Inspection Portal
    ├── Dockerfile            # Production Node container
    ├── package.json          # Dependencies & scripts
    ├── tsconfig.json         # TypeScript strict configuration
    └── src/
        ├── app/              # Next.js App Router (Dashboard, Layout, Styles)
        └── lib/              # Typed API communication client
```

---

## ⚡ Quickstart Guide

### Option 1: Docker Compose (Recommended)

Run the full end-to-end stack (Postgres, Redis, MinIO, API, Worker, and Next.js Frontend) with a single command:

```bash
# 1. Clone the repository and switch to test branch
git clone https://github.com/Karthik-Valmiki/IRIS.git -b test
cd IRIS

# 2. Setup your environment
cp .env.example .env

# 3. Build and launch all services
docker compose up --build
```

Access services:
- **Officer Inspection Portal**: [http://localhost:3000](http://localhost:3000)
- **FastAPI OpenAPI Interactive Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **MinIO Console**: [http://localhost:19001](http://localhost:19001) (User: `minioadmin` / Pass: `minioadmin123`)

---

### Option 2: Local Development Setup

#### 1. Backend Service

```bash
cd backend

# Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run migrations and seed default LMPC rule sets & test users
alembic upgrade head
python -m app.db.seed

# Start the API server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 2. Frontend Service

```bash
cd frontend

# Install dependencies
npm install

# Start Next.js development server
npm run dev
```

---

## 🔐 Default Credentials & RBAC

The database seeds two default roles (`ADMIN`, `OFFICER`) and accounts for evaluation:

| Role | Email | Password | Permissions |
| :--- | :--- | :--- | :--- |
| **Officer** | `officer@iris.gov.in` | `Officer@123` | Upload packaging batches, inspect OCR tokens, trigger evaluations, review findings, and download PDF reports. |
| **Admin** | `admin@iris.gov.in` | `Admin@123` | Manage statutory YAML rule sets, view system-wide audit logs, manage user accounts, and review complaints. |

---

## 📡 RESTful API Overview

| Method | Endpoint | Description | Role |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Authenticate and obtain JWT Bearer Token | Public |
| `GET` | `/api/v1/auth/me` | Fetch active user profile and permissions | Authenticated |
| `POST` | `/api/v1/inspections` | Upload 1–8 packaging frames with PDP metadata | Officer |
| `GET` | `/api/v1/inspections/{id}` | Retrieve inspection status, images & quality scores | Officer |
| `POST` | `/api/v1/inspections/{id}/ocr` | Run / ingest cascade OCR tokens per frame | Officer |
| `POST` | `/api/v1/inspections/{id}/evaluate` | Execute stages 4–10 pipeline (sync or via Redis) | Officer |
| `GET` | `/api/v1/inspections/{id}/results` | Access findings, fused evidence & decision verdict | Officer |
| `POST` | `/api/v1/inspections/{id}/review` | Submit human officer decision (Accept / Override) | Officer |
| `POST` | `/api/v1/inspections/{id}/report` | Generate structured, downloadable compliance report | Officer |
| `GET` | `/api/v1/admin/rules` | List all compiled LMPC statutory rule sets | Admin |
| `POST` | `/api/v1/admin/rules/compile` | Validate & compile declarative YAML rules into AST | Admin |
| `GET` | `/api/v1/admin/audit-logs` | Retrieve tamper-evident administrative audit trail | Admin |

---

## 🧪 Automated Test Suite

IRIS maintains comprehensive test suites spanning all 5 implementation phases:
- **Phase 1**: Infrastructure, SQLite/Postgres DB session, Alembic schema, JWT auth & YAML rule compiler.
- **Phase 2**: Quality gatekeeper, 6-of-8 grace protocol, blur/glare filters, and image preprocessing.
- **Phase 3**: OCR token parsing, bounding-box line clustering, SI/ISO unit normalization, and spatial neighbor extraction.
- **Phase 4**: Multi-image evidence fusion, over-stickering detection, rule AST evaluator, and decision engine guards.
- **Phase 5**: Officer review workflows, report generation, and admin endpoints.

Run the test suite locally:

```bash
cd backend
pytest -v
```

All 19 test suites run cleanly with zero deprecation warnings:
```
tests/test_phase1.py .... [ 21%]
tests/test_phase2.py .... [ 42%]
tests/test_phase3.py .... [ 63%]
tests/test_phase4.py .....[ 89%]
tests/test_phase5.py ..   [100%]
====================== 19 passed in 10.11s ======================
```

---

## 📜 Regulatory Standards Reference

- **The Legal Metrology Act, 2009 (No. 1 of 2010)**
- **The Legal Metrology (Packaged Commodities) Rules, 2011** (as amended)
- **Ministry of Consumer Affairs, Food & Public Distribution, New Delhi, India**
- **FSSAI Food Safety and Standards (Packaging and Labelling) Regulations**

---

## ⚖️ License & Intellectual Property

Licensed under the **MIT License**. Developed for regulatory compliance monitoring and automated quality assurance.
