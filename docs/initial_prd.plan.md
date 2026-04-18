---
name: Sehhati PRD Document
overview: A complete Product Requirements Document for Sehhati covering actors, use cases, scenario walkthroughs, data models, sequence diagrams, AI pipeline architecture, model selection with data flow specifications, and system architecture diagrams.
todos:
  - id: prd-review
    content: Review PRD with stakeholders and validate model choices against Saudi data residency requirements
    status: pending
  - id: backend-scaffold
    content: Scaffold FastAPI backend with the defined data models and API endpoints
    status: pending
  - id: ai-pipeline
    content: Implement the document ingestion pipeline (VLM extraction + rule-based validation)
    status: pending
  - id: rag-system
    content: Implement the RAG conversational pipeline with pgvector and GPT-4o
    status: pending
  - id: insight-engine
    content: Implement the hybrid rule-based + LLM insight engine
    status: pending
  - id: frontend-integration
    content: Connect the existing React frontend to the backend APIs (replace mock data with live endpoints)
    status: pending
isProject: false
---

# 7e4r3reft54]\Sehhati (صحتي) — Product Requirements Document

---

## 1. Product Overview

Sehhati is an AI-powered personal health management system targeting Saudi Arabia under Vision 2030. It consolidates a user's scattered health data (lab reports, medications, diagnoses, symptoms, family history) into a single living record, then applies AI to surface what matters: abnormal results explained in Arabic, medication-lab interactions, inherited risk patterns, and proactive follow-up reminders. The system reduces mental load by telling users what needs attention *now*, not forcing them to search.

**Critical constraint: Sehhati provides insights, never diagnoses.** The AI observes trends, flags anomalies, and connects data points across time and family lines. It never tells a user they "have" a condition. It says "this pattern may warrant discussion with your doctor." This is a tool for awareness, not a replacement for clinical judgment.

**Primary language:** Arabic (RTL). **Secondary:** English (for medical terminology in parentheses).

---

## 1.1. Core AI Philosophy: LLMs + Time-Series Reasoning

The intelligence in Sehhati is not a chatbot bolted onto a health database. It is a **longitudinal reasoning system** that treats a patient's health records as a time series and uses LLMs to reason over sequences of structured evidence.

**Three pillars:**

**Pillar 1 — Temporal modeling.** Health data is inherently sequential. A single lab result means little; the *trajectory* across months and years is what matters. The system assembles time-ordered sequences of lab values, medication events, symptom logs, and diagnoses, then feeds these sequences to the LLM as structured temporal evidence. The LLM's job is to identify what changed, when, and what might be connected.

**Pillar 2 — Longitudinal cross-domain linkage.** The system does not analyze labs, medications, and family history in isolation. It links them across time: "Vitamin D dropped after starting Medication X," "Your mother's thyroid condition appeared at the same age you were diagnosed," "Adherence dropped in March, and the April lab values worsened." The LLM receives structured data from *all* domains simultaneously and is prompted to find cross-domain temporal connections.

**Pillar 3 — Evidence-constrained outputs only.** The LLM is never given free rein. Every response must cite the specific records it is drawing from. The system prompt enforces:
- Only reference data that exists in the retrieved context
- Never infer conditions that are not in the records
- Never use language like "you have" or "you are diagnosed with"
- Always frame findings as "based on [Record X], this value has [trend] — consider discussing with your doctor"
- Structured output schemas enforce citation fields; responses without citations are rejected

This is not a general-purpose medical AI. It is a **retrieval-augmented, evidence-constrained, time-series reasoning system** that happens to express its findings in natural Arabic.

---

## 2. Actors

- **Patient (primary user):** Uploads documents, logs symptoms, manages medications, builds family history, asks health questions.
- **AI Reasoning Engine:** Performs temporal analysis over time-series health data, links lab trends with medication timelines and family history, surfaces evidence-based insights (never diagnoses), explains results in Arabic with cited sources.
- **VLM Extraction Pipeline:** Converts uploaded PDFs and images into structured lab data via Vision-Language Model.
- **Notification Engine:** Triggers medication reminders, refill alerts, follow-up nudges, and abnormal-result alerts.
- **Physician (indirect):** Receives the generated summary report; never interacts with the system directly.

---

## 3. Use Cases

### UC-1: First-time Onboarding

- **Actor:** Patient
- **Precondition:** No account exists
- **Flow:** Patient provides name, age, gender, selects known chronic conditions, chooses tracking areas, optionally uploads a first lab report. System processes the report, extracts structured data, populates initial timeline and dashboard.
- **Postcondition:** User profile created; dashboard shows first data or guided empty state.

### UC-2: Upload and Analyze Lab Report

- **Actor:** Patient, OCR Pipeline, AI Assistant
- **Precondition:** User is authenticated
- **Flow:** Patient uploads a PDF/image. A Vision-Language Model (VLM) processes the document image directly, extracting parameters, values, units, and reference ranges as structured JSON in a single pass. A rule-based validator checks for physically impossible values and unit mismatches. Each value is classified as normal/borderline/abnormal. Results are stored as a structured Record. If abnormal values exist, an Attention Card is created on the Dashboard and a notification is fired. The Timeline gains a new "lab" event.
- **Postcondition:** Structured record stored; abnormal items flagged; timeline updated.

### UC-3: Daily Medication Adherence

- **Actor:** Patient, Notification Engine
- **Precondition:** At least one active medication exists
- **Flow:** At the configured reminder time, a notification fires. Patient opens the Medications page and taps the adherence dot for today (took / skipped). If the refill countdown reaches 3 days, an Attention Card appears on the Dashboard.
- **Postcondition:** Adherence record updated for today; refill warning surfaced if threshold crossed.

### UC-4: Log a Symptom

- **Actor:** Patient
- **Precondition:** None
- **Flow:** From Dashboard quick-action or Timeline FAB, patient opens the symptom logger. Selects symptom name, severity (1-5), duration, optional note. System saves it as a Timeline event with type "symptom". AI checks for correlation with recent medication changes or lab trends.
- **Postcondition:** Symptom event on timeline; potential insight generated asynchronously.

### UC-5: Build Family Health History

- **Actor:** Patient, AI Assistant
- **Precondition:** None
- **Flow:** Patient selects a family member node on the tree. Guided UI presents heritable condition cards. Patient taps applicable conditions, enters age of onset and status. When 2+ family members share a condition that overlaps with the patient's records, the AI Risk Assessment engine generates a risk card with a recommendation.
- **Postcondition:** Family member record updated; risk assessment recalculated.

### UC-6: Ask the AI a Health Question (RAG + Temporal Reasoning)

- **Actor:** Patient, AI Reasoning Engine
- **Precondition:** At least one record or medication exists
- **Flow:** Patient types or selects a suggested question (e.g., "What changed since last test?"). System retrieves relevant records via vector search, then assembles them into a **time-ordered evidence sequence** — labs sorted chronologically with deltas computed, medications with start/stop dates aligned to lab timelines, family conditions with age-of-onset context. This structured temporal context is sent to the LLM, which is constrained to reason only over the provided evidence. The LLM identifies trends, correlations across time, and cross-domain links (e.g., lab change coinciding with a medication start). The response is returned in Arabic with mandatory source citations. **Responses without citations are rejected by the output validator.**
- **Postcondition:** Chat message displayed with citations; conversation persisted. No diagnostic language used.

### UC-7: Generate Doctor-Visit Report

- **Actor:** Patient, AI Assistant
- **Precondition:** At least one record, one medication, or one condition exists
- **Flow:** Patient taps "Generate Doctor Report" in the AI panel. System compiles active conditions, current medications + dosages, recent lab results with abnormal flags, family history summary, and flagged concerns. LLM formats it into professional medical Arabic. Patient previews and downloads/prints a PDF.
- **Postcondition:** PDF generated and opened in new tab.

### UC-8: Receive Proactive Insight (Longitudinal Time-Series Analysis)

- **Actor:** AI Reasoning Engine (background), Patient (receives)
- **Precondition:** Sufficient longitudinal data (2+ lab reports or medication + lab combination)
- **Flow:** When new data arrives (or on a nightly schedule), the Insight Engine assembles the user's complete health timeline as a structured time series: all lab values across all reports ordered chronologically with computed deltas, all medication start/stop events overlaid on the lab timeline, all symptom logs with timestamps, and family conditions with inheritance patterns. This assembled time series is passed to the LLM with a constrained prompt: "Given ONLY the following evidence, identify any trends, temporal correlations, or cross-domain patterns. For each finding, cite the specific records. Frame all findings as observations, never diagnoses." The LLM performs longitudinal reasoning — detecting that a lab value has been declining across 3 reports, that the decline began after a medication was started, or that a condition matching family history has emerged at a similar age of onset. Each insight is stored with explicit references to the evidence that produced it.
- **Postcondition:** New insight stored with citations; surfaced on Dashboard and Timeline. All insights framed as observations for the patient to discuss with their doctor.

---

## 4. Scenario Walkthroughs

### Scenario A: "I just got my lab results back"

1. User navigates to **Records** page.
2. Drags a PDF onto the upload zone.
3. Sees pulsing animation while the VLM extraction pipeline runs (~3-8 seconds).
4. Record card appears in the list with a rose badge: "1 غير طبيعي".
5. User clicks the card. Detail panel shows extracted results table. Vitamin D row is highlighted rose.
6. User clicks **"اشرح لي هذا التقرير"**. AI panel slides open, pre-loaded with the report context.
7. AI responds: "Your Vitamin D dropped from 15 to 12 despite supplementation. This may be related to your newly diagnosed hypothyroidism, which can impair absorption. Recommend discussing with your doctor." Sources cited: [Report April 10] [Report Feb 10].
8. User clicks **"قارن مع السابق"**. Comparison view shows delta arrows.
9. Meanwhile, Dashboard now shows an Attention Card: "فيتامين د — 12 ng/mL (منخفض)".

### Scenario B: "My father was just diagnosed with diabetes"

1. User navigates to **Family History**.
2. Taps the "Father" node. Detail panel opens showing existing conditions (hypertension).
3. Taps "السكري" from the heritable conditions grid.
4. Sub-form appears: age of onset (55), status (active). Saves.
5. Risk Assessment section updates. A new card appears: "السكري - النوع الثاني — مخاطر مرتفعة" citing Father + Paternal Grandfather.
6. Recommendation: "HbA1c test every 6 months recommended."
7. Dashboard Attention Card also updates with the new risk insight.

### Scenario C: "Am I taking my medication correctly?"

1. User opens **Medications** page.
2. Sees Levothyroxine card. AI Insight badge reads: "Take on empty stomach, 30 minutes before breakfast."
3. Suggested test banner: "TSH test recommended - last test 5 months ago."
4. User opens AI panel from the Medications context.
5. Asks: "Does Levothyroxine affect my Vitamin D?"
6. AI responds with a grounded answer citing the medication record and lab trends, explaining that hypothyroidism can impair calcium/vitamin D metabolism.

---

## 5. Data Model

### Entity-Relationship Diagram

```mermaid
erDiagram
    USER ||--o{ RECORD : uploads
    USER ||--o{ MEDICATION : takes
    USER ||--o{ TIMELINE_EVENT : has
    USER ||--o{ FAMILY_MEMBER : related_to
    USER ||--o{ CHAT_MESSAGE : sends
    USER ||--|| USER_PROFILE : has
    RECORD ||--|{ LAB_RESULT : contains
    RECORD ||--o| DOCUMENT : attached_to
    MEDICATION ||--o{ ADHERENCE_LOG : tracked_by
    MEDICATION ||--o{ REFILL_EVENT : triggers
    FAMILY_MEMBER ||--o{ FAMILY_CONDITION : has
    FAMILY_CONDITION }o--o{ RISK_ASSESSMENT : contributes_to
    USER_PROFILE ||--o{ USER_CONDITION : has
    TIMELINE_EVENT ||--o| RECORD : linked_to
    TIMELINE_EVENT ||--o| MEDICATION : linked_to
    INSIGHT ||--o{ TIMELINE_EVENT : references
    INSIGHT ||--o| RECORD : references
    INSIGHT ||--o| MEDICATION : references
    RISK_ASSESSMENT ||--|| USER : belongs_to
    CHAT_MESSAGE }o--o{ RECORD : cites
```



### Entity Definitions

**USER_PROFILE**

- `id` (UUID, PK)
- `name` (string)
- `age` (int)
- `gender` (enum: male/female)
- `created_at` (timestamp)
- `tracking_preferences` (array of enum: labs/meds/family/symptoms)
- `language` (enum: ar/en, default: ar)
- `number_format` (enum: arabic/latin)

**USER_CONDITION**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `condition_name` (string, from standardized list)
- `diagnosed_date` (date, nullable)
- `status` (enum: active/managed/resolved)

**DOCUMENT**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `file_url` (string, S3/object-store path)
- `file_type` (enum: pdf/jpg/png)
- `file_size_bytes` (int)
- `uploaded_at` (timestamp)
- `vlm_raw_output` (JSON, raw VLM extraction result)
- `processing_status` (enum: pending/processing/completed/failed)

**RECORD** (structured extraction from a document)

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `document_id` (FK -> DOCUMENT, nullable for manually entered)
- `date` (date, the test date)
- `lab_name` (string)
- `test_type` (string, e.g., "CBC", "Thyroid panel")
- `abnormal_count` (int, computed)
- `created_at` (timestamp)

**LAB_RESULT** (one row per parameter in a report)

- `id` (UUID, PK)
- `record_id` (FK -> RECORD)
- `parameter_name` (string)
- `parameter_name_en` (string, standardized English)
- `value` (float)
- `unit` (string)
- `reference_range_low` (float)
- `reference_range_high` (float)
- `status` (enum: normal/borderline/abnormal, computed)

**MEDICATION**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `name_ar` (string)
- `name_en` (string)
- `dosage` (string)
- `frequency` (string)
- `start_date` (date)
- `end_date` (date, nullable)
- `refill_cycle_days` (int)
- `last_refill_date` (date)
- `prescribed_by` (string, nullable)
- `is_active` (boolean)
- `end_reason` (string, nullable)

**ADHERENCE_LOG**

- `id` (UUID, PK)
- `medication_id` (FK -> MEDICATION)
- `date` (date)
- `status` (enum: taken/skipped/missed)

**FAMILY_MEMBER**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `relationship` (enum: father/mother/paternal_grandfather/paternal_grandmother/maternal_grandfather/maternal_grandmother/sibling/other)
- `label` (string, display name)
- `is_completed` (boolean)

**FAMILY_CONDITION**

- `id` (UUID, PK)
- `family_member_id` (FK -> FAMILY_MEMBER)
- `condition_name` (string, from standardized heritable list)
- `age_of_onset` (int, nullable)
- `status` (enum: active/resolved/deceased_from)

**TIMELINE_EVENT**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `event_type` (enum: lab/medication/symptom/diagnosis/appointment)
- `title` (string)
- `summary` (string)
- `date` (date)
- `linked_record_id` (FK -> RECORD, nullable)
- `linked_medication_id` (FK -> MEDICATION, nullable)
- `has_abnormal` (boolean)
- `metadata` (JSON, e.g., symptom severity, appointment location)

**INSIGHT**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `insight_type` (enum: pattern/risk/interaction/recommendation)
- `text_ar` (string)
- `text_en` (string, nullable)
- `severity` (enum: info/warning/critical)
- `referenced_event_ids` (array of UUIDs)
- `referenced_record_ids` (array of UUIDs)
- `referenced_medication_ids` (array of UUIDs)
- `is_dismissed` (boolean)
- `created_at` (timestamp)

**RISK_ASSESSMENT**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `condition_name` (string)
- `risk_level` (enum: low/moderate/high)
- `contributing_members` (array of FK -> FAMILY_MEMBER)
- `matches_user_condition` (boolean)
- `recommendation_ar` (string)
- `last_calculated_at` (timestamp)

**CHAT_MESSAGE**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `session_id` (UUID, groups a conversation)
- `role` (enum: user/assistant)
- `text` (text)
- `cited_record_ids` (array of UUIDs, nullable)
- `context_page` (enum: dashboard/records/medications/timeline/family)
- `created_at` (timestamp)

**NOTIFICATION**

- `id` (UUID, PK)
- `user_id` (FK -> USER_PROFILE)
- `type` (enum: refill_due/abnormal_result/followup_overdue/insight_available/medication_reminder)
- `title` (string)
- `body` (string)
- `is_read` (boolean)
- `linked_entity_type` (string, nullable)
- `linked_entity_id` (UUID, nullable)
- `created_at` (timestamp)

---

## 6. AI Pipeline Architecture

```mermaid
flowchart TD
    subgraph ingestion [Document Ingestion Pipeline]
        Upload["User uploads PDF/Image"]
        Convert["Convert PDF pages to images"]
        VLM["VLM extracts structured JSON"]
        Validate["Rule-based validator"]
        Store["Store Record + Lab Results"]
    end

    subgraph rag [RAG + Temporal Reasoning Pipeline]
        UserQ["User asks a question"]
        Embed["Embed query"]
        Retrieve["Vector search over user records"]
        Assemble["Assemble time-ordered evidence"]
        ComputeDelta["Compute deltas and trends"]
        Augment["Build constrained temporal prompt"]
        LLM["LLM performs longitudinal reasoning"]
        ValidateOut["Validate citations + no-diagnosis check"]
        Respond["Return response to UI"]
    end

    subgraph insight [Insight Engine - LLM Time-Series Reasoning]
        Trigger["New data event OR nightly cron"]
        Gather["Gather full patient timeline"]
        BuildTS["Build time-series per parameter"]
        Overlay["Overlay meds + symptoms + family"]
        LLMInsight["LLM longitudinal reasoning"]
        ValidateInsight["Validate evidence + reject diagnoses"]
        InsightStore["Store Insights + Notifications"]
    end

    subgraph report [Doctor Report Generator]
        ReportTrigger["User requests report"]
        Compile["Compile: conditions + meds + labs + family + insights"]
        Format["LLM formats into clinical Arabic"]
        PDF["Render PDF"]
    end

    Upload --> Convert --> VLM --> Validate --> Store
    Store -->|triggers| Trigger
    UserQ --> Embed --> Retrieve --> Assemble --> ComputeDelta --> Augment --> LLM --> ValidateOut --> Respond
    Trigger --> Gather --> BuildTS --> Overlay --> LLMInsight --> ValidateInsight --> InsightStore
    ReportTrigger --> Compile --> Format --> PDF
```



---

## 7. AI Models: What They Are, What Data They Consume, What They Produce

### Model 1: Vision-Language Model (Document Extraction)

- **Purpose:** Extract structured lab data directly from document images in a single pass, replacing the traditional OCR + NER two-model pipeline
- **Why VLM over OCR+NER:** The traditional pipeline has a compounding error problem -- OCR misreads a character, that corrupted text feeds into NER, and errors multiply. A VLM sees the document *image* directly, understands table layouts visually (rows, columns, headers, values), and produces structured output in one shot. No intermediate text representation means no error propagation.
- **Candidate models (final choice deferred):**
  - `Qwen2-VL` — Open-source, strong Arabic+English bilingual, self-hostable for Saudi data residency (PDPL compliance), handles tabular layouts well
  - `GPT-4o Vision` — Highest accuracy, API-based, data leaves Saudi (may conflict with data residency requirements)
  - `Gemini 2.0 Flash` — Fast, cost-effective, good Arabic support, API-based
  - `InternVL2` — Open-source alternative, strong document understanding benchmarks
- **Input data:** Document image (PDF pages converted to PNG at 300 DPI, or direct image uploads)
- **Prompt structure:**

```
  Extract all lab test results from this medical report image.
  Return a JSON array where each element has:
  - parameter_name (Arabic, as shown in the report)
  - parameter_name_en (English standardized name)
  - value (numeric)
  - unit (as shown)
  - reference_range_low (numeric)
  - reference_range_high (numeric)
  Also extract: lab_name, test_date, test_type.
  

```

- **Output data:** JSON object with metadata (`lab_name`, `test_date`, `test_type`) and array of `{ parameter_name, parameter_name_en, value, unit, reference_range_low, reference_range_high }`
- **Post-processing — Rule-based validator (critical):** VLMs can hallucinate numbers, which is dangerous for lab values. A lightweight validator runs after extraction:
  1. **Range plausibility:** Is the value physically possible for this parameter? (e.g., hemoglobin of 1350 g/dL is clearly a decimal error — should be 13.5)
  2. **Unit consistency:** Does the unit match known units for this parameter?
  3. **Reference range sanity:** Is `range_low < range_high`? Are they within expected bounds for this test?
  4. **Status classification:** `value < range_low` -> abnormal-low; `value > range_high` -> abnormal-high; within 10% of boundary -> borderline; else normal
  5. **Confidence flag:** If any check fails, the result is flagged for manual user review before being committed
- **Why this architecture:** One model replaces two. Fewer moving parts, no error compounding, and VLMs natively understand the visual table structure that OCR linearizes and often corrupts. The validator catches the one weakness of VLMs (number hallucination) without requiring a second ML model.

### Model 2: Embedding Model (for RAG Retrieval)

- **Purpose:** Convert user health records and queries into vector representations for semantic search
- **Recommended model:** `intfloat/multilingual-e5-large` or `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`
- **Input data per document:** Each record is chunked into embeddings:
  - Lab results: "فحص [test_type] بتاريخ [date]: [param1]: [value1] [unit1] ([status1]), [param2]..."
  - Medications: "[name] [dosage] [frequency] بدأ [start_date]"
  - Symptoms: "[title] بتاريخ [date]: شدة [severity]"
  - Family history: "[member] — [conditions joined]"
  - Diagnoses: "[title] بتاريخ [date]: [summary]"
- **Input data per query:** User's Arabic question text
- **Output data:** 768-dimensional vector per chunk; top-K (K=5-8) most similar chunks retrieved for context
- **Storage:** Vector database (Qdrant, Pinecone, or pgvector in PostgreSQL)
- **Why this model:** Multilingual E5 handles Arabic-English mixed content well and produces high-quality embeddings for retrieval. pgvector is simplest for a single-tenant application.

### Model 3: Conversational LLM (RAG + Temporal Reasoning)

- **Purpose:** Perform evidence-constrained, time-series reasoning over a patient's health data and generate Arabic explanations grounded exclusively in retrieved records. This is not a general medical chatbot — it is a longitudinal reasoning engine that reads structured temporal evidence and identifies trends, correlations, and cross-domain links.
- **Recommended model:** `GPT-4o` via API (primary) or `Claude 3.5 Sonnet` (alternative). For on-premise: `ALLaM` (Saudi-developed Arabic LLM by SDAIA) or `Jais-30b` (Arabic-English bilingual from Inception/MBZUAI).
- **How time-series data is assembled for the LLM:** Before the prompt is constructed, the backend assembles a structured temporal context:
  1. Retrieved lab records are **sorted chronologically** and deltas are pre-computed (e.g., "Vitamin D: 15 -> 12, delta: -3, trend: declining over 2 months")
  2. Medication events are **aligned to the lab timeline** (e.g., "Levothyroxine started on April 5 — between Lab Report 2 and Lab Report 1")
  3. Symptom logs are **placed on the same timeline** with timestamps
  4. Family conditions are included with **age-of-onset** so the LLM can compare to the patient's current age
  5. Previous insights are included to avoid redundant findings
- **Input data (prompt structure):**

```
System: You are a health reasoning assistant for a Saudi patient.
STRICT RULES:
- You provide INSIGHTS, never DIAGNOSES.
- You may ONLY reference data provided in the context below. Do not use external medical knowledge to infer conditions.
- Every claim must cite a specific [Record ID] or [Source].
- Use language like "based on your records," "this trend suggests," "consider discussing with your doctor."
- NEVER say "you have," "you are diagnosed with," or "this means you suffer from."
- Respond in clear Arabic. Place technical terms in parentheses.
- If the evidence is insufficient to answer, say so.

TEMPORAL CONTEXT (time-ordered):
Timeline:
  [2026-01-05] Record #8: بدء فيتامين د 50,000 وحدة أسبوعياً
  [2026-02-10] Record #7: فحص دم — فيتامين د: 15 ng/mL (منخفض، المعدل: 30-100)
  [2026-03-15] Record #5: فحص غدة — TSH: 8.5 (مرتفع، المعدل: 0.4-4.0) · T4: 0.7 (منخفض)
  [2026-04-03] Record #3: تشخيص قصور الغدة الدرقية
  [2026-04-05] Record #2: بدء ثيروكسين 50mcg يومياً
  [2026-04-10] Record #1: فحص دم — فيتامين د: 12 ng/mL (منخفض، المعدل: 30-100)

Computed deltas:
  فيتامين د: 15 → 12 ng/mL (−3 over 2 months, trend: declining)
  TSH: single reading, no trend yet

Active medications:
  ثيروكسين 50mcg (since 2026-04-05) · فيتامين د 50,000 وحدة (since 2026-01-05)

Family history:
  الأم — قصور الغدة الدرقية (onset age: 38, status: active)
  الأب — السكري النوع الثاني (onset: 45), ارتفاع ضغط الدم (onset: 50)
  الجد (أب) — السكري النوع الثاني (onset: 55), أمراض القلب (onset: 60, توفي)

Patient age: 28

User: ما الذي تغير منذ آخر فحص؟
```

- **Output data (structured JSON enforced):**

```json
{
  "response_text": "بناءً على سجلاتك، لاحظت التالي:...",
  "cited_record_ids": ["record-7", "record-1", "record-2"],
  "findings": [
    {
      "type": "trend",
      "summary": "فيتامين د في انخفاض مستمر رغم المكملات",
      "evidence": ["record-7", "record-1"],
      "severity": "warning"
    },
    {
      "type": "temporal_correlation",
      "summary": "الانخفاض يتزامن مع تشخيص قصور الغدة الدرقية",
      "evidence": ["record-1", "record-3"],
      "severity": "info"
    }
  ]
}
```

- **Output validation:** Responses are parsed as structured JSON. If `cited_record_ids` is empty or any finding lacks evidence references, the response is rejected and regenerated. This guarantees no ungrounded claims reach the user.
- **Why this model:** GPT-4o excels at Arabic, follows constrained prompts reliably, and handles temporal reasoning well when evidence is pre-structured. ALLaM is preferred if data sovereignty requires Saudi-hosted inference. Jais-30b is the best open-source Arabic option if self-hosting is required.

### Model 4: Insight Engine (LLM + Time-Series Reasoning)

- **Purpose:** Perform longitudinal analysis over a patient's complete health timeline to detect trends, temporal correlations between medications and lab changes, inherited risk patterns linked to family history, and adherence-outcome relationships. This is the core intelligence of Sehhati.
- **Recommended approach:** Structured time-series assembly (deterministic) + LLM longitudinal reasoning (generative) + output validation (deterministic). The LLM does the *reasoning*; the surrounding system does the *data assembly* and *constraint enforcement*.
- **Input data:** The complete health timeline for one user, assembled as a structured time series:

**Step 1 — Time-Series Assembly (deterministic, no LLM):**

The backend constructs a structured temporal dataset before the LLM ever sees it:

- **Lab parameter time series:** For each tracked parameter (e.g., Vitamin D, TSH, HbA1c), extract all values across all reports, order by date, compute deltas between consecutive readings, compute overall trend direction (rising/falling/stable), and flag consistency of abnormality.
  ```
  vitamin_d_series: [
    { date: "2026-01-05", value: null, event: "Started Vitamin D 50,000 IU weekly" },
    { date: "2026-02-10", value: 15, status: "abnormal-low", delta: null },
    { date: "2026-04-10", value: 12, status: "abnormal-low", delta: -3 }
  ]
  trend: "declining despite supplementation"
  ```
- **Medication timeline overlay:** All medication start/stop events placed on the same temporal axis, so the LLM can see what was active when each lab was taken.
- **Symptom timeline:** All logged symptoms with dates, severity, duration — placed on the same axis.
- **Family history with age context:** Each family condition includes the relative's age of onset, allowing the LLM to compare with the patient's current age and flag approaching risk windows (e.g., "Father developed diabetes at 45; patient is now 42").
- **Adherence patterns:** Weekly adherence rates per medication, aligned with lab timelines.

**Step 2 — LLM Longitudinal Reasoning:**

The assembled time series is passed to the LLM with a constrained prompt:

```
System: You are analyzing a patient's health timeline for patterns.
RULES:
- You provide INSIGHTS, never DIAGNOSES.
- Only reference data in the provided timeline. No external knowledge for clinical claims.
- For each insight, cite specific records and explain the temporal relationship.
- Categories of insights to look for:
  (a) TRENDS: Lab values consistently rising/falling across 2+ data points
  (b) TEMPORAL CORRELATIONS: Lab changes that coincide with medication starts/stops
  (c) FAMILY LINKAGE: Patient conditions that match family history, especially if onset age is approaching
  (d) ADHERENCE IMPACT: Periods of low adherence correlated with worsening values
  (e) CROSS-DOMAIN CONNECTIONS: Symptoms that emerged around the same time as lab changes or medication events
- Output as structured JSON with mandatory evidence citations.
```

**Step 3 — Output Validation (deterministic):**

Each LLM-generated insight is validated:
- Does every `cited_record_id` actually exist in the database?
- Is the trend direction claimed by the LLM consistent with the pre-computed deltas?
- Are the temporal claims accurate (did Medication X actually start before Lab Y)?
- Does the insight use diagnostic language? If so, rewrite or reject.
- Deduplicate against existing insights to avoid repetition.

- **Output data (structured JSON):**

```json
[
  {
    "type": "trend",
    "text_ar": "مستوى فيتامين د في انخفاض مستمر (15 → 12) خلال شهرين رغم تناول المكملات — يُنصح بمناقشة الجرعة مع طبيبك",
    "severity": "warning",
    "evidence_record_ids": ["record-7", "record-1"],
    "evidence_medication_ids": ["med-vit-d"],
    "temporal_span": "2026-02-10 to 2026-04-10"
  },
  {
    "type": "temporal_correlation",
    "text_ar": "بدأ نقص فيتامين د بالتزامن مع تشخيص قصور الغدة الدرقية — قصور الغدة قد يؤثر على امتصاص الفيتامينات",
    "severity": "info",
    "evidence_record_ids": ["record-1", "record-3"],
    "evidence_medication_ids": ["med-levo"],
    "temporal_span": "2026-04-03 to 2026-04-10"
  },
  {
    "type": "family_linkage",
    "text_ar": "تم تشخيصك بقصور الغدة الدرقية وأمك مصابة بنفس الحالة (بدأت عند عمر 38) — هذا نمط وراثي معروف",
    "severity": "info",
    "evidence_record_ids": ["record-3"],
    "evidence_family_ids": ["mother"],
    "temporal_span": null
  },
  {
    "type": "family_linkage",
    "text_ar": "السكري النوع الثاني موجود عند الأب (عمر 45) والجد (عمر 55) — عمرك الحالي 28، يُنصح ببدء فحوصات HbA1c الدورية خلال السنوات القادمة",
    "severity": "warning",
    "evidence_record_ids": [],
    "evidence_family_ids": ["father", "patGrandfather"],
    "temporal_span": null
  }
]
```

- **Why LLM-driven reasoning over pure rules:** Rules can detect simple trends (value going up/down), but they cannot reason about *why*. Only an LLM can connect "Vitamin D declining" + "hypothyroidism diagnosed" + "mother has hypothyroidism" into a coherent narrative. The LLM performs the longitudinal, cross-domain reasoning that is the core value of Sehhati. The deterministic steps (assembly and validation) ensure the LLM's reasoning is grounded in real evidence and its output is factually constrained.

### Model 5: Doctor Report Generator

- **Purpose:** Compile a professional medical summary for physician consumption
- **Recommended model:** Same LLM as Model 4 (GPT-4o / ALLaM) with a different system prompt
- **Input data:**
  - All active conditions (USER_CONDITION)
  - All active medications with dosages
  - Last 3-5 lab records with full results
  - Family history summary
  - Active insights and risk assessments
  - Current symptoms
- **System prompt:** "You are generating a clinical summary for a physician. Use formal medical Arabic. Include ICD codes where applicable. Structure as: Chief Complaints, Active Conditions, Current Medications, Recent Lab Results (table format), Family History, Risk Factors, Recommendations."
- **Output data:** Structured markdown converted to PDF via a rendering engine (e.g., Puppeteer or WeasyPrint)
- **Why this model:** Same LLM but with a clinical prompt that restores formal medical terminology instead of the patient-friendly simplification used in the chatbot.

---

## 8. Sequence Diagrams

### Sequence 1: Upload and Analyze Lab Report

```mermaid
sequenceDiagram
    participant P as Patient
    participant UI as Frontend
    participant API as Backend API
    participant S3 as Object Store
    participant VLM as Vision-Language Model
    participant Val as Rule Validator
    participant DB as Database
    participant IE as Insight Engine
    participant WS as WebSocket

    P->>UI: Drops PDF on upload zone
    UI->>API: POST /documents (multipart file)
    API->>S3: Store raw file
    API->>DB: Create Document (status: processing)
    API-->>UI: 202 Accepted (document_id)
    UI->>UI: Show processing animation

    API->>API: Convert PDF pages to images (300 DPI)
    API->>VLM: Send image + structured extraction prompt
    VLM-->>API: JSON (lab_name, date, results array)

    API->>Val: Validate values, units, ranges
    Val-->>API: Validated results + confidence flags

    API->>DB: Create Record + LabResults
    API->>DB: Create TimelineEvent (type: lab)
    API->>DB: Update Document (status: completed)

    API->>IE: Trigger async insight check
    IE->>DB: Fetch user records + meds + family
    IE->>DB: Store new Insights if detected
    IE->>DB: Create Notifications

    API->>WS: Push "record_ready" event
    WS-->>UI: Record ready + abnormal count
    UI->>UI: Update record list + attention cards
```



### Sequence 2: RAG + Temporal Reasoning Conversation

```mermaid
sequenceDiagram
    participant P as Patient
    participant UI as Frontend
    participant API as Backend API
    participant VDB as Vector DB
    participant TSA as Time-Series Assembler
    participant LLM as LLM Reasoning Engine
    participant VAL as Output Validator
    participant DB as Database

    P->>UI: Types question or taps suggestion chip
    UI->>API: POST /chat (session_id, text, context_page)
    API->>DB: Store user ChatMessage

    API->>VDB: Embed query + similarity search
    VDB-->>API: Top-K relevant chunks with record_ids

    API->>TSA: Assemble temporal context from retrieved records
    TSA->>DB: Fetch full records + related meds + family
    TSA->>TSA: Sort chronologically
    TSA->>TSA: Compute deltas and trend directions
    TSA->>TSA: Overlay medication timeline
    TSA->>TSA: Attach family history with age context
    TSA-->>API: Structured temporal evidence package

    API->>LLM: Send constrained prompt + temporal evidence
    LLM-->>API: Structured JSON (response + findings + citations)

    API->>VAL: Validate citations exist, no diagnostic language
    VAL-->>API: Validated response (or reject + retry)

    API->>DB: Store assistant ChatMessage with citations

    API-->>UI: Response + cited_record_ids + findings
    UI->>UI: Render chat bubble + source pills
```



### Sequence 3: Medication Refill Alert Flow

```mermaid
sequenceDiagram
    participant CRON as Daily Scheduler
    participant DB as Database
    participant NE as Notification Engine
    participant WS as WebSocket
    participant UI as Frontend
    participant P as Patient

    CRON->>DB: Query medications WHERE refill_days_left <= 7
    DB-->>CRON: List of approaching refills

    loop Each medication
        CRON->>NE: Create notification (type: refill_due)
        NE->>DB: Store Notification
        NE->>WS: Push notification event
    end

    WS-->>UI: New notification
    UI->>UI: Update bell badge + Dashboard attention card
    P->>UI: Sees amber "3 days left" card
    P->>UI: Taps "Refill" -> marks medication as refilled
    UI->>API: PATCH /medications/:id/refill
    API->>DB: Update last_refill_date, reset countdown
```



### Sequence 4: Family Risk Assessment (Longitudinal Linkage)

```mermaid
sequenceDiagram
    participant P as Patient
    participant UI as Frontend
    participant API as Backend API
    participant DB as Database
    participant TSA as Time-Series Assembler
    participant LLM as LLM Reasoning Engine
    participant VAL as Output Validator

    P->>UI: Adds diabetes to Father's conditions
    UI->>API: POST /family-members/:id/conditions
    API->>DB: Store FamilyCondition

    API->>TSA: Assemble family + patient context
    TSA->>DB: Fetch all family conditions with age-of-onset
    TSA->>DB: Fetch patient conditions + lab history
    TSA->>TSA: Compare onset ages with patient current age
    TSA->>TSA: Identify condition overlap (family vs patient)
    TSA-->>API: Structured family-linkage evidence

    API->>LLM: Constrained prompt - find heritable patterns
    LLM-->>API: Structured JSON insights with citations

    API->>VAL: Verify evidence refs exist, no diagnostic language
    VAL-->>API: Validated insights

    API->>DB: Upsert RiskAssessment
    API->>DB: Create Insight (type: family_linkage)
    API->>DB: Create Notification

    API-->>UI: Updated risk assessments
    UI->>UI: Render new risk card + highlight tree connections
```

### Sequence 5: Longitudinal Insight Generation (Background)

```mermaid
sequenceDiagram
    participant CRON as New Data Trigger / Nightly Cron
    participant DB as Database
    participant TSA as Time-Series Assembler
    participant LLM as LLM Reasoning Engine
    participant VAL as Output Validator
    participant WS as WebSocket
    participant UI as Frontend

    CRON->>DB: Fetch user's complete health data
    DB-->>CRON: Records + Meds + Symptoms + Family + Adherence

    CRON->>TSA: Build full temporal dataset
    TSA->>TSA: Create per-parameter time series with deltas
    TSA->>TSA: Overlay medication start/stop on lab timeline
    TSA->>TSA: Align symptoms with lab/med events
    TSA->>TSA: Compute adherence rates per medication window
    TSA->>TSA: Map family conditions to patient age windows
    TSA-->>CRON: Complete structured time series

    CRON->>DB: Fetch existing insights (to avoid duplicates)

    CRON->>LLM: Send time series + constrained insight prompt
    LLM-->>CRON: Array of structured insight objects with citations

    CRON->>VAL: Validate each insight
    VAL->>VAL: Check cited records exist in DB
    VAL->>VAL: Verify trend claims match computed deltas
    VAL->>VAL: Reject any diagnostic language
    VAL->>VAL: Deduplicate against existing insights
    VAL-->>CRON: Validated new insights only

    loop Each new insight
        CRON->>DB: Store Insight with evidence references
        CRON->>DB: Create Notification
        CRON->>WS: Push insight event
    end

    WS-->>UI: New insights available
    UI->>UI: Update Dashboard attention cards + Timeline annotations
```

---

## 9. System Architecture

```mermaid
flowchart TB
    subgraph client [Client - React SPA]
        Browser["React + Tailwind + Framer Motion"]
    end

    subgraph gateway [API Gateway]
        NGINX["NGINX / Cloud Load Balancer"]
    end

    subgraph backend [Backend Services]
        FastAPI["FastAPI Application Server"]
        Celery["Celery Worker - Async Tasks"]
        WSServer["WebSocket Server"]
    end

    subgraph ai [AI Services]
        VLMSvc["VLM Extraction Service"]
        TSASvc["Time-Series Assembler"]
        RAGSvc["RAG + Temporal Reasoning"]
        InsightSvc["Longitudinal Insight Engine"]
        ReportSvc["Report Generator"]
    end

    subgraph storage [Data Stores]
        Postgres["PostgreSQL - Primary DB"]
        PGVector["pgvector Extension - Embeddings"]
        Redis["Redis - Cache + Task Queue"]
        S3Bucket["S3 - Document Storage"]
    end

    subgraph external [External APIs]
        GPT4["OpenAI GPT-4o API"]
    end

    Browser -->|HTTPS| NGINX
    NGINX --> FastAPI
    NGINX --> WSServer
    Browser <-->|WSS| WSServer

    FastAPI --> Postgres
    FastAPI --> Redis
    FastAPI --> S3Bucket
    FastAPI --> Celery

    Celery --> VLMSvc
    Celery --> TSASvc
    TSASvc --> InsightSvc
    Celery --> ReportSvc
    FastAPI --> TSASvc
    TSASvc --> RAGSvc

    RAGSvc --> PGVector
    RAGSvc --> GPT4
    InsightSvc --> GPT4
    ReportSvc --> GPT4
    VLMSvc --> Postgres
```



---

## 10. API Endpoints Summary

**Auth and Profile**

- `POST /auth/register` — Create account
- `POST /auth/login` — Authenticate
- `GET /profile` — Get user profile
- `PATCH /profile` — Update profile
- `POST /profile/onboarding` — Complete onboarding (sets conditions, preferences)

**Documents and Records**

- `POST /documents` — Upload a document (multipart)
- `GET /documents/:id` — Get document metadata + file URL
- `GET /records` — List all records (filterable by type, date, abnormal status)
- `GET /records/:id` — Get record detail with lab results
- `GET /records/:id/compare/:otherId` — Compare two records

**Medications**

- `GET /medications` — List active and past medications
- `POST /medications` — Add a medication
- `PATCH /medications/:id` — Update medication
- `PATCH /medications/:id/refill` — Mark a refill
- `POST /medications/:id/adherence` — Log adherence for a date
- `DELETE /medications/:id` — Deactivate (soft delete)

**Timeline**

- `GET /timeline` — List all events (filterable by type, date range)
- `POST /timeline/symptom` — Log a symptom
- `POST /timeline/condition` — Add a condition
- `POST /timeline/appointment` — Log an appointment

**Family History**

- `GET /family-members` — List all family members with conditions
- `POST /family-members` — Add a family member
- `POST /family-members/:id/conditions` — Add a condition to a member
- `GET /risk-assessments` — Get current risk assessment cards

**AI and Chat**

- `POST /chat` — Send a message, get AI response (RAG)
- `GET /chat/history` — Get conversation history
- `GET /chat/suggestions` — Get contextual suggestion chips
- `POST /reports/doctor` — Generate a doctor-visit PDF

**Notifications**

- `GET /notifications` — List notifications
- `PATCH /notifications/:id/read` — Mark as read

**Insights**

- `GET /insights` — List active insights
- `PATCH /insights/:id/dismiss` — Dismiss an insight

---

## 11. Non-Functional Requirements

- **Language:** All user-facing text in Arabic; medical terms include English in parentheses
- **RTL:** Full right-to-left layout; sidebar on right, AI panel slides from left
- **Performance:** Document upload-to-structured-data via VLM pipeline under 10 seconds for a standard lab report
- **AI Response Time:** RAG chatbot responses under 5 seconds
- **Data Privacy:** All health data encrypted at rest (AES-256) and in transit (TLS 1.3). Compliant with Saudi NDMO regulations and PDPL (Personal Data Protection Law)
- **Hosting:** Preference for Saudi-region cloud (STC Cloud, AWS Bahrain me-south-1, or Azure UAE North) for data residency
- **Accessibility:** WCAG 2.1 AA compliance; screen reader support for Arabic

---

## 12. Tech Stack Recommendation

- **Frontend:** React 19 + Tailwind CSS v4 + Framer Motion + React Router (already built)
- **Backend:** FastAPI (Python) — async, fast, excellent for ML integration
- **Database:** PostgreSQL 16 with pgvector extension
- **Task Queue:** Celery + Redis
- **Object Storage:** AWS S3 (or MinIO for on-premise)
- **Real-time:** WebSocket via FastAPI
- **AI Orchestration:** LangChain or LlamaIndex for RAG pipeline
- **PDF Generation:** WeasyPrint (supports Arabic/RTL natively)
- **Deployment:** Docker + Kubernetes on Saudi-region cloud
- **Monitoring:** Prometheus + Grafana; LLM observability via LangSmith or Helicone

