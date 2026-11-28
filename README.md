# IRIS: Intelligent Regulatory and Metrology Inspection System

<p align="center">
  <strong>Automated Multi-Modal Computer Vision and Deterministic Rule Evaluation System for Legal Metrology (Packaged Commodities) Rules, 2011 Enforcement</strong>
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

## Executive Summary

The Intelligent Regulatory and Metrology Inspection System (IRIS) is an automated regulatory enforcement platform engineered to verify compliance of pre-packaged commodities with the statutory mandates of the Legal Metrology Act, 2009 and the Legal Metrology (Packaged Commodities) Rules, 2011 (LMPC Rules).

Under the purview of the Department of Consumer Affairs, Ministry of Consumer Affairs, Food and Public Distribution, Government of India, all pre-packaged goods distributed across retail, wholesale, and e-commerce networks must display clear, non-deceptive, and standardized consumer protection declarations on their packaging.

IRIS eliminates subjective enforcement, inspection backlogs, and manual audit errors by deploying a 10-stage computer vision, cascade optical character recognition (OCR), spatial line clustering, and deterministic Abstract Syntax Tree (AST) rule evaluation architecture. The platform operates under a strict officer-in-the-loop review framework with tamper-evident audit logging.

---

## Statutory and Regulatory Framework

IRIS automates verification against the core provisions of the Legal Metrology (Packaged Commodities) Rules, 2011:

1. **Rule 6(1)(a) - Name and Address of Manufacturer, Packer, or Importer**: Identifies whether the manufacturer, packer, or importer declaration is present, complete, and legally attributed.
2. **Rule 6(1)(b) - Generic or Common Name of Commodity**: Validates the presence and legibility of the standard trade or generic description of the commodity.
3. **Rule 6(1)(c) - Net Quantity Declarations**: Enforces declarations of weight, volume, or count in statutory International System of Units (SI) measures (gram, kilogram, milliliter, liter) or unit count (N / units). Flags non-statutory symbols, non-metric units, or missing units.
4. **Rule 6(1)(d) - Date of Manufacture, Packing, or Import**: Evaluates month and year formats. Detects and flags post-dated packaging violations where printed dates exceed the current calendar period.
5. **Rule 6(1)(e) - Maximum Retail Price (MRP)**: Verifies the mandatory declaration of MRP inclusive of all taxes in Indian Rupees (INR).
6. **Rule 18(2) - Prevention of Dual MRP and Over-Stickering**: Implements visual overlay and multi-angle edge anomaly detection to identify fraudulent affixation of stickers with higher prices over the primary manufacturer print.
7. **Rule 6(1)(n) - Consumer Care Details**: Validates presence of designated consumer redressal contact information, including postal address, telephone number, and email.
8. **Rule 7 and Tables I and II - Area of Principal Display Panel (PDP) and Font Height Ratios**: Evaluates minimum character height requirements relative to the total area of the Principal Display Panel.

---

## System Architecture

IRIS integrates high-resolution multi-frame image ingestion, rigorous quality filtering, spatial extraction, cross-angle evidence fusion, and an immutable statutory decision engine:

```mermaid
flowchart TD
    A[Commodity Package: 1 to 8 Image Frames] --> B[Stage 1: Quality Gatekeeper]
    B -->|Blur, Glare, DPI, and Framing Analysis| C{6 of 8 Grace Protocol}
    C -->|Fails Threshold| D[REJECT: Insufficient Image Quality]
    C -->|Meets Threshold| E[Stage 2: Adaptive Preprocessing]
    E -->|Deskew, Upscaling, CLAHE, Sauvola| F[Stage 3: Cascade OCR Pipeline]
    F -->|Tier 1 Fast OCR + Tier 2 Fallback| G[Stage 4: Spatial Line Clustering and Semantic Extractor]
    G -->|Virtual 1000x1000 Grid, Anchor Matching, SI Normalization| H[Stage 5: Multi-Image Evidence Fusion]
    H -->|Over-Stickering Anomaly Detection and Hierarchy Waterfall| I[Stage 6: Evidence Quality Gate]
    I --> J[Stage 7: Product Classifier]
    J -->|GTIN Barcode Lookup and Lexicon Matching| K[Stage 8: Temporal Rule Version Selector]
    K -->|Immutable AST Rule Version Lock| L[Stage 9: Deterministic LMPC Rule Evaluator]
    L -->|PRESENCE, REGEX, RANGE, FONT_RATIO, VISUAL_OVERLAY| M[Stage 10: Final Decision Engine]
    M --> N{Safety Guard Evaluation}
    N -->|Statutory Violation Identified| O[NON_COMPLIANT]
    N -->|All Statutory Mandates Satisfied| P[COMPLIANT]
    N -->|Data Ambiguity or Guard Triggered| Q[REVIEW_REQUIRED]
    O & P & Q --> R[Legal Metrology Officer Review Portal and Inspection Reports]
```

---

## Inspection Pipeline Specification

| Stage | Designation | Functional Specification |
| :--- | :--- | :--- |
| **01** | **Quality Gatekeeper** | Measures Laplacian variance for blur detection, specular reflection ratio for glare estimation, minimum text resolution (DPI equivalent), and packaging boundary framing. Executes the 6-of-8 Partial Batch Grace Protocol, allowing inspection to proceed if at least 6 out of 8 submitted frames satisfy clarity thresholds. |
| **02** | **Adaptive Preprocessing** | Standardizes rotational skew via projection profiling, executes cubic resolution upscaling, applies LAB-space Contrast Limited Adaptive Histogram Equalization (CLAHE), applies bilateral smoothing to retain textual edges, and executes local Sauvola binarization for uneven illumination. |
| **03** | **Cascade OCR Pipeline** | Multi-tiered OCR inference engine. Executes ultra-fast Tier 1 inference for high-clarity packages (confidence >= 0.85). For sub-optimal crops, triggers region-of-interest variants (Variants A, B, and C) and falls back to high-recall Tier 2 extraction (confidence >= 0.70). |
| **04** | **Spatial and Semantic Extractor** | Normalizes token coordinates to a uniform 1000x1000 relative coordinate grid. Groups multi-word phrases using vertical Intersection-over-Union (IoU) line clustering. Matches statutory anchors using fuzzy multilingual dictionaries and K-Nearest-Neighbor (K-NN) spatial search. Converts quantities to standardized SI units, normalizes dates to ISO 8601, and flags post-dated declarations or illegal units immediately. |
| **05** | **Multi-Image Evidence Fusion** | Fuses textual observations across all packaging angles. Discovers over-stickering anomalies where multiple competing values exist for MRP. Enforces inner-unit versus outer-carton packaging hierarchy. Executes a 4-tier confidence waterfall when values conflict (Delta Confidence > 0.35). |
| **06** | **Evidence Quality Gate** | Validates aggregated field observations against Critical, Major, and Minor severity tiers before proceeding to legal assessment. |
| **07** | **Product Classifier** | Maps products to standard regulatory categories (FOOD_BEVERAGE_PACKAGED, COSMETICS, ELECTRONICS, GENERAL_PREPACKAGED) using GTIN-13/14 barcodes and categorized keyword lexicon dictionaries. |
| **08** | **Temporal Rule Selector** | Evaluates manufacture date stamps against legal effective dates to bind the exact statutory rule version in force at the time of manufacture. Rules are immutably locked to prevent retrospective misapplication. |
| **09** | **Deterministic LMPC Evaluator** | Executes a zero-hallucination Abstract Syntax Tree (AST) evaluator. Evaluates five core primitive types: PRESENCE, REGEX, RANGE, FONT_RATIO (Principal Display Panel character height), and VISUAL_OVERLAY (over-stickering). |
| **10** | **Final Decision Engine** | Generates an automated determination: COMPLIANT, NON_COMPLIANT, REVIEW_REQUIRED, or PROCESSING_FAILED. Enforces 4 hard-coded decision safety guards that forbid automated penalties whenever OCR confidence is marginal or critical fields remain ambiguous. |

---

## Project Structure

```
IRIS/
├── .env.example              # Production environment variable template
├── .gitignore                # Version control ignore definitions (secures .env and caches)
├── .dockerignore             # Docker build context exclusions
├── docker-compose.yml        # Multi-container service stack orchestration
├── README.md                 # Production system documentation
│
├── rules/                    # Statutory Legal Metrology Rule Definitions
│   └── lmpc_standard_v1.yaml # Declarative LMPC Rules AST specification
│
├── backend/                  # FastAPI Core Backend Service and Worker
│   ├── Dockerfile            # Container configuration for backend services
│   ├── requirements.txt      # Production Python dependencies
│   ├── alembic.ini           # Database schema migration configuration
│   ├── pytest.ini            # Pytest test execution configuration
│   ├── alembic/              # Relational database schema migrations
│   │   └── versions/         # 17-table schema (inspections, findings, rules, audit logs)
│   ├── app/                  # Application implementation
│   │   ├── main.py           # FastAPI application entrypoint and middleware
│   │   ├── worker.py         # Asynchronous Redis background worker
│   │   ├── api/              # RESTful API routing and dependencies
│   │   │   ├── deps.py       # Authentication dependencies and audit logger
│   │   │   └── routes/       # Auth, Inspections, and Admin endpoints
│   │   ├── core/             # Application configuration and security handlers
│   │   ├── db/               # SQLAlchemy engine, session management, and seed data
│   │   ├── models/           # Declarative ORM models
│   │   ├── schemas/          # Pydantic v2 data validation schemas
│   │   └── services/         # Stages 1 to 10 pipeline services and storage adapter
│   └── tests/                # Automated verification suites
│       ├── conftest.py       # Test fixtures and isolated database environments
│       └── test_phase[1-5].py# Phase-by-phase test suites
│
└── frontend/                 # Next.js 15 Legal Metrology Officer Portal
    ├── Dockerfile            # Production Node.js container
    ├── package.json          # Frontend dependencies and build scripts
    ├── tsconfig.json         # Strict TypeScript compiler options
    └── src/
        ├── app/              # Next.js App Router (Dashboard, Layout, CSS)
        └── lib/              # Strongly-typed API client
```

---

## Deployment and Quickstart

### Deployment Method 1: Docker Compose

Deploy the complete enterprise stack (PostgreSQL, Redis, MinIO S3, Backend API, Background Worker, and Next.js Frontend) using Docker Compose:

```bash
# 1. Clone the repository and switch to the test branch
git clone https://github.com/Karthik-Valmiki/IRIS.git -b test
cd IRIS

# 2. Instantiate the environment file
cp .env.example .env

# 3. Build and launch all containerized services
docker compose up --build
```

Access Points:
- Legal Metrology Officer Portal: http://localhost:3000
- Backend OpenAPI Swagger Documentation: http://localhost:8000/docs
- Backend ReDoc Specification: http://localhost:8000/redoc
- MinIO Object Storage Console: http://localhost:19001 (Default Access Key: minioadmin, Secret Key: minioadmin123)

---

### Deployment Method 2: Manual Local Development

#### 1. Backend Service Setup

```bash
cd backend

# Create and activate virtual environment
python -m venv .venv

# On Linux/macOS:
source .venv/bin/activate
# On Windows:
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run migrations and seed standard rule sets and accounts
alembic upgrade head
python -m app.db.seed

# Launch backend API service
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 2. Frontend Portal Setup

```bash
cd frontend

# Install package dependencies
npm install

# Run development server
npm run dev
```

---

## Authentication and Role-Based Access Control

The database includes two pre-seeded statutory administrative and inspection roles:

| Role | Email Identifier | Default Credentials | System Privileges |
| :--- | :--- | :--- | :--- |
| **OFFICER** | `officer@iris.gov.in` | `Officer@123` | Submit commodity packaging batches, inspect OCR tokens and spatial clusters, execute automated evaluations, accept or override system determinations, and issue signed compliance certificates. |
| **ADMIN** | `admin@iris.gov.in` | `Admin@123` | Compile and publish statutory YAML rule sets, review system-wide tamper-evident audit trails, manage enforcement personnel accounts, and supervise public complaints. |

---

## RESTful API Endpoints

| HTTP Method | Resource Path | Purpose | Authorization |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Issues signed JWT bearer access token | Public |
| `GET` | `/api/v1/auth/me` | Returns active user profile, assigned role, and scopes | Bearer Token |
| `POST` | `/api/v1/inspections` | Ingests 1 to 8 package image frames with PDP area metadata | OFFICER |
| `GET` | `/api/v1/inspections/{id}` | Retrieves inspection lifecycle state, frame scores, and images | OFFICER |
| `POST` | `/api/v1/inspections/{id}/ocr` | Triggers or ingests cascade OCR tokens per frame | OFFICER |
| `POST` | `/api/v1/inspections/{id}/evaluate` | Executes pipeline Stages 4 through 10 (Synchronous or Redis Queue) | OFFICER |
| `GET` | `/api/v1/inspections/{id}/results` | Returns statutory findings, fused observations, and verdict | OFFICER |
| `POST` | `/api/v1/inspections/{id}/review` | Records human officer determination (Accept, Override, Re-inspect) | OFFICER |
| `POST` | `/api/v1/inspections/{id}/report` | Generates official, downloadable compliance inspection report | OFFICER |
| `GET` | `/api/v1/admin/rules` | Enumerates active and historical compiled LMPC rule sets | ADMIN |
| `POST` | `/api/v1/admin/rules/compile` | Validates and compiles declarative YAML rule sets into execution AST | ADMIN |
| `GET` | `/api/v1/admin/audit-logs` | Extracts tamper-evident administrative and inspection audit trail | ADMIN |

---

## Verification and Automated Test Suites

IRIS incorporates test suites covering all five functional phases of the platform:
- Phase 1: Infrastructure initialization, PostgreSQL and SQLite sessions, Alembic migrations, JWT authentication, and YAML-to-AST compiler validation.
- Phase 2: Stage 1 Quality Gatekeeper, 6-of-8 Partial Batch Grace Protocol, Laplacian blur, glare detection, and adaptive preprocessing algorithms.
- Phase 3: Cascade OCR pipeline, virtual 1000x1000 coordinate normalization, vertical IoU line clustering, fuzzy anchor parsing, and statutory SI unit normalization.
- Phase 4: Cross-frame multi-image evidence fusion, over-stickering detection, deterministic LMPC AST rule evaluator, and decision engine safety guards.
- Phase 5: Legal Metrology Officer review workflows, inspection report issuance, and administrative rule compilation endpoints.

Execute the test suite from the backend directory:

```bash
cd backend
pytest -v
```

Execution Summary:
```
tests/test_phase1.py .... [ 21%]
tests/test_phase2.py .... [ 42%]
tests/test_phase3.py .... [ 63%]
tests/test_phase4.py .....[ 89%]
tests/test_phase5.py ..   [100%]
====================== 19 passed in 10.11s ======================
```

---

## Legal Metrology Standards and Gazette References

- **The Legal Metrology Act, 2009 (Act No. 1 of 2010)**
- **The Legal Metrology (Packaged Commodities) Rules, 2011 (Notification G.S.R. 202(E) as amended)**
- **Ministry of Consumer Affairs, Food and Public Distribution, Government of India, New Delhi**
- **Food Safety and Standards (Packaging and Labelling) Regulations, Food Safety and Standards Authority of India (FSSAI)**

---

## License and Compliance Notice

Distributed under the terms of the MIT License. Developed for regulatory compliance monitoring, automated statutory metrology verification, and consumer protection assurance.
