# IRIS: Intelligent Regulatory and Metrology Inspection System

Automated Regulatory Compliance and Packaging Verification Platform for the Legal Metrology (Packaged Commodities) Rules, 2011.

---

## Executive Summary

The pre-packaged commodities sector in India processes billions of consumer packages annually across fast-moving consumer goods (FMCG), pharmaceuticals, electronics, food products, and e-commerce retail networks. Under the Legal Metrology Act, 2009 and the Legal Metrology (Packaged Commodities) Rules, 2011, the Department of Consumer Affairs mandates strict statutory declarations on all pre-packaged goods to protect consumers from unfair trade practices, misleading labeling, and deceptive pricing.

Enforcement of these regulations currently relies on manual field inspections conducted by Legal Metrology Officers. This manual approach is unscalable across modern e-commerce warehouses, distribution centers, and high-volume retail hubs, resulting in systemic compliance gaps, consumer detriment, and delayed regulatory action.

IRIS is an enterprise regulatory technology platform designed to automate the ingestion, visual analysis, multi-frame evidence verification, and statutory determination of pre-packaged commodities. By combining computer vision, cascade optical character recognition, and deterministic rule evaluation, IRIS transforms manual, error-prone packaging inspections into an auditable, objective, and high-throughput regulatory workflow.

---

## The Regulatory and Business Problem

### 1. Enforcement Scalability in E-Commerce and Rapid Retail
The explosion of online marketplaces, dark stores, and third-party merchant networks has decentralized retail distribution. Millions of unique Stock Keeping Units (SKUs) enter circulation daily without standardized regulatory verification. State enforcement directorates lack the manual personnel required to physically sample, measure, and audit this volume, creating massive blind spots in consumer protection.

### 2. Fraudulent Over-Stickering and Dual Pricing (Rule 18(2))
A pervasive market malpractice involves affixing supplementary price stickers over the original manufacturer-printed Maximum Retail Price (MRP). Distributing goods at prices higher than the original declared MRP constitutes a direct violation of Rule 18(2) of the LMPC Rules. Manual visual inspection struggles to detect micro-layering, transparent adhesive overlays, and price tampering across high-volume transit packages.

### 3. Post-Dated Packaging and Predatory Dating (Rule 6(1)(d))
Statutory provisions require unambiguous declaration of the month and year of manufacture or packing. Manufacturers and packers occasionally circulate goods with future dates (post-dating) to artificially extend perceived shelf life or manipulate inventory turnover. Identifying discrepancies between current calendar thresholds, batch identifiers, and declared dates requires rigorous validation that manual spot-checks frequently miss.

### 4. Non-Standard Units and Deceptive Packaging (Rule 6(1)(c) and Rule 7)
Net quantity declarations must conform strictly to International System of Units (SI) standards (kilograms, grams, liters, milliliters) or numeric unit count. Unscrupulous packaging frequently utilizes non-statutory abbreviations, unconventional metric representations, or disproportionately small font sizes placed away from the Principal Display Panel (PDP) to mislead consumers regarding product volume and price-per-unit value.

### 5. Absence of Tamper-Evident Audit Trails
Traditional field seizures and penalty notices often suffer from procedural challenges in judicial or appellate forums due to fragmented evidentiary custody, non-standardized measurement techniques, and subjective inspector determinations. Regulatory authorities require a deterministic, tamper-evident digital record linking original high-resolution packaging imagery to the exact legal statute violated.

---

## How IRIS Resolves the Regulatory Challenge

### 1. Multi-Frame Packaging Inspection
Packaged goods present statutory text across non-planar surfaces (curved bottles, pouches, folded cartons, and multi-sided boxes). IRIS ingests 1 to 8 high-resolution camera angles per commodity unit, assessing image clarity, specular glare, and minimum resolution thresholds through an automated quality gatekeeper before processing.

### 2. Cross-Angle Evidence Fusion
Statutory declarations are rarely confined to a single package face. The IRIS evidence fusion engine resolves text observations across all submitted angles, detecting conflicting values, verifying inner versus outer packaging hierarchies, and isolating over-stickering anomalies where a secondary price sticker obscures the base package.

### 3. Zero-Hallucination Deterministic Rule Engine
Generative artificial intelligence models cannot be entrusted with legal and punitive determinations due to the risk of hallucination and non-deterministic behavior. IRIS strictly decouples image extraction from legal evaluation. Text fields extracted from packages are evaluated by an Abstract Syntax Tree (AST) rule engine that executes mathematical range checks, regex pattern validations, presence verifications, and font-to-display-area ratios in strict accordance with the text of the LMPC Rules.

### 4. Objective Officer-in-the-Loop Review
IRIS does not issue automated penalties. The platform categorizes each unit into COMPLIANT, NON_COMPLIANT, or REVIEW_REQUIRED, flagging detected anomalies with precise bounding-box coordinates and statutory citations. Authorized Legal Metrology Officers retain final authority to review findings, accept or override determinations, and generate signed legal inspection reports.

---

## Deployment and Setup Guide

### Prerequisites
- Docker Engine version 24.0 or higher
- Docker Compose version 2.20 or higher
- Git version 2.30 or higher

For local host development without Docker:
- Python 3.12 or 3.13
- Node.js 20 LTS or higher with npm
- PostgreSQL 16
- Redis 7
- MinIO or S3-compatible object storage service

---

### Method 1: Docker Compose Deployment (Production Stack)

The Docker Compose configuration orchestrates the complete production environment, including the PostgreSQL database, Redis message broker, MinIO object storage, FastAPI backend API, background queue worker, and Next.js officer portal.

```bash
# 1. Clone the repository
git clone https://github.com/Karthik-Valmiki/IRIS.git
cd IRIS

# 2. Switch to the test branch
git checkout test

# 3. Configure the environment variables
cp .env.example .env

# 4. Build and start all services
docker compose up --build -d
```

#### Verification
Check that all containers are healthy:
```bash
docker compose ps
```

#### Service Access
- Legal Metrology Officer Portal: http://localhost:3000
- Backend REST API and Interactive Documentation: http://localhost:8000/docs
- MinIO Object Storage Console: http://localhost:19001 (User: minioadmin, Password: minioadmin123)

---

### Method 2: Local Host Development Setup

#### 1. Backend Service Setup

```bash
cd backend

# Create and activate virtual environment
python -m venv .venv

# On Linux or macOS:
source .venv/bin/activate
# On Windows:
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run database migrations
alembic upgrade head

# Seed statutory rule sets and initial officer accounts
python -m app.db.seed

# Start the API server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 2. Background Queue Worker Setup (Optional for asynchronous batching)

In a separate terminal session with the virtual environment activated:
```bash
cd backend
python -m app.worker
```

#### 3. Frontend Portal Setup

In a separate terminal session:
```bash
cd frontend

# Install dependencies
npm install

# Start Next.js development server
npm run dev
```

The portal will be accessible at http://localhost:3000.

---

### Initial Credentials for Verification

The database seeding script provisions two default evaluation accounts:

- **Enforcement Officer Account**:
  - Email: `officer@iris.gov.in`
  - Password: `Officer@123`
  - Privileges: Batch upload, quality review, evaluation execution, finding override, certificate generation.

- **Directorate Administrator Account**:
  - Email: `admin@iris.gov.in`
  - Password: `Admin@123`
  - Privileges: Statutory YAML rule authoring and publishing, audit log inspection, personnel management.

---

### Executing the Verification Test Suite

The platform includes automated end-to-end test suites covering database transactions, image preprocessing filters, cascade OCR parsing, spatial line clustering, evidence fusion, rule compilation, and officer decision workflows.

Execute tests using pytest:

```bash
cd backend
pytest -v
```

All 19 test suites must pass without warnings:
```
tests/test_phase1.py .... [ 21%]
tests/test_phase2.py .... [ 42%]
tests/test_phase3.py .... [ 63%]
tests/test_phase4.py .....[ 89%]
tests/test_phase5.py ..   [100%]
====================== 19 passed in 10.11s ======================
```

---

## Statutory References

- **The Legal Metrology Act, 2009 (Act No. 1 of 2010)**
- **The Legal Metrology (Packaged Commodities) Rules, 2011 (Notification G.S.R. 202(E))**
- **Department of Consumer Affairs, Ministry of Consumer Affairs, Food and Public Distribution, Government of India**
- **Food Safety and Standards Act, 2006 and Packaging and Labelling Regulations (FSSAI)**

---

## License

Distributed under the terms of the MIT License. Developed for automated statutory metrology compliance verification and consumer protection enforcement.
