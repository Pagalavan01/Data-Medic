**DataMedic**  
**Product Requirements Document**  
*Diagnose. Clean. Trust your data.*  
| | |  
|-|-|  
| **Field** | **Value** |   
| Project | DataMedic |   
| Document | Product Requirements Document (PRD) |   
| Version | 0.1 — MVP Definition |   
| Status | Planning / Ready for Prototype |   
| Primary User | Students, analysts, developers, researchers, data teams |   
| Initial Input | CSV files |   
| Core Modules | Doctor (diagnose) + Janitor (clean) |   
   
| |  
|-|  
| **Product promise**DataMedic should make messy datasets understandable and cleanable without requiring the user to be a data-engineering expert. The product recommends changes, explains why they are recommended, lets the user review them, and never silently mutates the original dataset. |   
   
   
# **1. Product Overview**  
DataMedic is a lightweight web application for diagnosing and cleaning tabular datasets. A user uploads a dataset, DataMedic profiles it, highlights data-quality problems, recommends safe cleaning actions, previews the effect of each action, and exports a cleaned copy together with a transparent cleaning report.  
| | |  
|-|-|  
| **Concept** | **Definition** |   
| Doctor | Diagnoses dataset health: missing values, duplicates, type problems, inconsistent categories, outliers, empty columns, and other quality signals. |   
| Janitor | Applies controlled cleaning actions: remove duplicates, fill missing values, standardize categories, convert types, and other MVP-safe transformations. |   
| Health Score | A simple 0–100 quality indicator derived from detected issues and their severity. |   
| Cleaning History | A reversible, ordered record of operations applied to the working copy. |   
| Cleaning Report | A human-readable summary of issues found, actions taken, rows affected, and export details. |   
   
# **2. Problem Statement**  
Messy data is often the first blocker in analysis and machine-learning work. Beginners may not know what to inspect; experienced users may know what to inspect but still spend repetitive time writing one-off scripts for duplicates, nulls, data types, spelling inconsistencies, and suspicious values.  
| |  
|-|  
| **The gap**Most lightweight data tools either expose raw statistics without guidance or perform opaque automatic cleaning. DataMedic sits between those extremes: diagnose first, explain the issue, recommend a treatment, show the impact, then let the user approve it. |   
   
# **3. Product Goals**  
- Turn a raw dataset into an understandable health report in seconds or minutes, depending on file size.  
- Make common cleaning tasks approachable for beginners while remaining useful to experienced analysts.  
- Make every cleaning action explainable, previewable, and reversible within a session.  
- Preserve the original upload and create a distinct cleaned version.  
- Produce a compact report that can be used as evidence of what was changed.  
- Build the MVP in a way that leaves room for AI-assisted recommendations without making AI a hidden dependency.  
# **4. Non-Goals for MVP**  
- Full enterprise data governance, catalogs, lineage, permissions, or team collaboration.  
- Heavy ETL pipelines, scheduled jobs, warehouse connectors, or distributed processing.  
- Automatic machine-learning model training as a core feature.  
- Silent AI edits to production or uploaded data.  
- Support for every spreadsheet/database format from day one.  
# **5. Target Users**  
| | | |  
|-|-|-|  
| **Persona** | **Need** | **Why DataMedic** |   
| Student / Learner | Wants to know what is wrong with a dataset before an assignment or ML project. | Guided diagnosis and plain-language explanations. |   
| Data Analyst | Needs a quick quality pass before EDA or dashboarding. | Fast profiling plus practical cleaning operations. |   
| ML Practitioner | Needs a clean, documented dataset for modeling. | Cleaning history and model-readiness signals. |   
| Developer | Receives messy CSV exports from another system. | Schema/type checks and repeatable transformations. |   
| Researcher | Needs reproducibility around preprocessing. | Explicit operations and downloadable cleaning report. |   
   
# **6. Primary User Journey**  
1. Open DataMedic and upload a CSV.  
2. DataMedic profiles the dataset: size, columns, inferred types, missingness, duplicates, categories, and numerical distributions.  
3. Doctor generates a health score and prioritized issue list.  
4. User opens an issue to see evidence, affected columns/rows, explanation, and recommended action.  
5. User sends selected issues to Janitor.  
6. Janitor proposes a cleaning operation and shows an estimated before/after impact.  
7. User previews the transformation and applies or skips it.  
8. Each applied operation is recorded in Cleaning History and can be undone.  
9. User exports the cleaned dataset and optional cleaning report.  
# **7. UX / UI Requirements**  
The initial UI direction is a clean, modern dashboard with a clinical-but-friendly visual language. The screenshot below is the visual reference for the product direction.  
*UI concept reference — DataMedic dashboard*  
## **Core screens**  
| | | |  
|-|-|-|  
| **Screen** | **Purpose** | **Primary actions** |   
| Dashboard | Overview of the active dataset and health. | Upload dataset, run Doctor, open issues, open Janitor. |   
| Doctor | Detailed diagnosis. | Filter by severity, inspect issue evidence, accept recommendation. |   
| Janitor | Controlled cleaning workspace. | Choose operation, configure parameters, preview, apply, undo. |   
| History | See changes made to the working copy. | Review, undo, redo, inspect affected rows. |   
| Datasets | Manage current/recent datasets. | Open, rename, delete local session copy, export. |   
| Report | Summarize dataset health and cleaning work. | View and download report. |   
| Settings | User preferences and privacy options. | Theme, local-storage behavior, defaults. |   
   
# **8. Functional Requirements — MVP**  
## **8.1 Upload & Profiling**  
- Accept CSV upload through drag-and-drop and file picker.  
- Display filename, size, row count, and column count after parsing.  
- Infer basic column types: numeric, categorical, text, date/time, boolean, mixed/unknown.  
- Provide sample rows and summary statistics appropriate to each type.  
- Detect blank columns and nearly constant columns.  
- Handle malformed rows with a clear error report instead of failing silently.  
## **8.2 Doctor: Diagnosis Engine**  
| | | |  
|-|-|-|  
| **Check** | **Detection** | **Output** |   
| Missing values | Null/blank counts and percentages by column. | Severity + count + affected columns. |   
| Duplicate rows | Exact duplicate records. | Duplicate count + sample. |   
| Data types | Mixed or suspicious types. | Inferred type + conflict examples. |   
| Category consistency | Whitespace/case/near-duplicate labels. | Suggested canonical labels. |   
| Outliers | Basic statistical rules for numeric fields. | Candidate outlier rows/columns. |   
| Empty columns | 100% missing or blank. | Columns recommended for removal. |   
| Constant / near-constant | Very low variation. | Potentially uninformative columns. |   
   
## **8.3 Janitor: Cleaning Engine**  
| | | |  
|-|-|-|  
| **Operation** | **Default behavior** | **Safety requirement** |   
| Remove duplicates | Keep first occurrence. | Show rows removed before applying. |   
| Missing values | Offer mean/median/mode or remove-row options based on type. | Never auto-select without showing the choice. |   
| Category standardization | Map obvious casing/whitespace variants to one value. | Show proposed mapping table. |   
| Type conversion | Convert compatible values to inferred target type. | Show conversion failures. |   
| Drop empty columns | Remove columns with no usable values. | Require confirmation. |   
| Outlier handling | Offer flag, cap, or remove options in a later MVP iteration. | Prefer flag/preview before deletion. |   
   
## **8.4 Preview & History**  
- Show a row-count and column-count delta before applying a transformation.  
- Show before/after examples for modified cells when feasible.  
- Keep a chronological operation log with timestamp, operation, parameters, affected rows, and result.  
- Allow undo for each operation during the active session.  
- Maintain original data separately from the cleaned working copy.  
## **8.5 Export**  
- Export cleaned CSV in MVP.  
- Export cleaning report as a human-readable document or text file in MVP.  
- Use explicit filenames such as cleaned_<original>.csv and cleaning_report_<original>.txt.  
- Never overwrite the original upload by default.  
# **9. Dataset Health Score**  
The Health Score is primarily a communication device, not a scientific measure of dataset quality. It should help users prioritize work rather than imply that a score of 82 guarantees a usable dataset.  
| | | |  
|-|-|-|  
| **Signal** | **Example weight** | **Notes** |   
| Critical issues | High | Severe type failures, corrupted parsing, or large integrity problems. |   
| Warnings | Medium | Missingness, duplicates, inconsistent categories, outliers. |   
| Passed checks | Positive | Expected structure and integrity checks that pass. |   
| Suggestions | Low | Optimization opportunities that are not necessarily errors. |   
   
| |  
|-|  
| **Scoring rule for MVP**Use a deterministic rules-based score first. Keep the calculation visible in the code and document the factors. AI may explain or prioritize issues later, but the base score should remain reproducible. |   
   
# **1** **0** **. Technical Requirements**  
| | | |  
|-|-|-|  
| **Layer** | **MVP direction** | **Reason** |   
| Frontend | Next.js + TypeScript + Tailwind CSS | Fast UI iteration and strong fit for the builder ecosystem. |   
| Data engine | Python service using Pandas initially | Simple, familiar, strong CSV/data-manipulation support. |   
| Visualization | Lightweight charting library | Needed for distributions, missingness, and issue summaries. |   
| File handling | Temporary/session-scoped storage | Avoid unnecessary persistence of uploaded data. |   
| AI | Optional LLM API integration | Use for explanations and suggestions, not core transformations. |   
| Testing | Unit tests for detection/cleaning + UI smoke tests | Data transformations must be deterministic and safe. |   
   
## **Suggested MVP architecture**  
- Browser UI uploads the file and requests a profiling job.  
- Backend parses the file into a working dataframe and creates a dataset profile.  
- Doctor rules run against the profile and return structured issues.  
- Janitor operations run against a copy of the working dataset.  
- Operation results are stored as a history stack for undo/redo.  
- Frontend renders health, issues, previews, and history from structured JSON responses.  
- Export service returns the cleaned file and report.  
# **1** **1** ** ** **Core Data Model**  
| | |  
|-|-|  
| **Entity** | **Key fields** |   
| DatasetSession | id, filename, size, rowCount, columnCount, createdAt, status |   
| ColumnProfile | datasetId, name, inferredType, nullCount, uniqueCount, statistics |   
| Issue | id, datasetId, type, severity, columns, count, evidence, recommendation |   
| CleaningOperation | id, datasetId, type, parameters, rowsAffected, columnsAffected, timestamp |   
| Export | id, datasetId, format, filename, createdAt |   
   
# **1** **2** **. Success Metrics**  
| | | |  
|-|-|-|  
| **Metric** | **Target for early beta** | **Why it matters** |   
| Successful first diagnosis | >95% of valid CSV uploads | Core reliability. |   
| Median diagnosis time | <10 seconds for a 100k-row sample/local benchmark | Perceived speed. |   
| Cleaning action success | >99% without data corruption in test suite | Trustworthiness. |   
| Undo reliability | 100% for supported operations | Safety of experimentation. |   
| Export integrity | 100% of exported files readable and row/column counts consistent | User confidence. |   
| User can understand report | >80% positive in early usability testing | The product is about clarity, not just computation. |   
   
# **1** **3** **. MVP Acceptance Criteria**  
- A user can upload a valid CSV and see row count, column count, inferred column types, and preview rows.  
- Doctor detects missing values and duplicate rows correctly on a controlled test dataset.  
- Doctor reports severity, affected columns, counts, and a clear explanation for each MVP issue type.  
- Janitor can remove duplicates, handle missing values, standardize categories, and perform type conversions with user confirmation.  
- Every cleaning action produces a preview and a history record.  
- Undo restores the dataset to the previous working state.  
- The original uploaded data remains unchanged.  
- Cleaned CSV export matches the final working state.  
- The product remains usable when AI features are disabled.  
- No critical secrets or raw dataset contents are exposed in client-side logs.  
# **1** **4** **. Roadmap**  
| | |  
|-|-|  
| **Phase** | **Scope** |   
| V0.1 — Prototype | CSV upload, profile, Doctor issue list, basic UI, five-row preview. |   
| V0.2 — Janitor | Duplicate removal, missing-value actions, category normalization, type conversion, preview, undo. |   
| V0.3 — Trust Layer | Cleaning history, report export, validation tests, improved error handling, privacy controls. |   
| V0.4 — AI Assist | Plain-language explanations, recommendation engine, category mapping suggestions. |   
| V0.5 — Analyst Edition | Excel support, richer charts, anomaly detection, dataset comparison, reusable cleaning recipes. |   
| V1.0 — Public Beta | Polish, onboarding, performance hardening, documentation, telemetry with privacy controls. |   
   
# **1** **5** **. Risks and Mitigations**  
| | | |  
|-|-|-|  
| **Risk** | **Impact** | **Mitigation** |   
| Users assume the health score is authoritative. | High | Label it as a heuristic; show underlying checks. |   
| Aggressive cleaning deletes meaningful data. | High | Preview + confirmation + undo + original-file protection. |   
| AI gives bad recommendations. | High | AI stays advisory; deterministic rules remain the source of truth. |   
| Large files make the UI slow. | Medium | Start with sensible size limits; sample/stream later. |   
| Sensitive data is uploaded. | High | Local/session-first processing; disclose external AI transmission clearly and default it off. |   
| Cleaning logic becomes hard to maintain. | Medium | Keep each operation modular, deterministic, and unit-tested. |   
   
# **1** **6** **. Codex Build Brief**  
The first Codex task should be framed as a constrained product build, not as “build the whole app.” Start with the smallest vertical slice and verify each piece.  
1. Create the project shell and dashboard using the approved DataMedic visual direction.  
2. Implement CSV upload and local parsing.  
3. Implement Doctor profiling and the initial five to seven checks.  
4. Implement issue cards with severity, evidence, and recommendations.  
5. Implement one Janitor operation end-to-end: duplicate removal.  
6. Add preview + apply + undo for that operation.  
7. Add export of the cleaned CSV.  
8. Add automated tests for the detection and cleaning engine.  
9. Only after the vertical slice is stable, add more cleaning operations and AI assistance.  
| |  
|-|  
| **Definition of a successful first Codex session**At the end of the first build iteration, a real CSV should go from Upload → Doctor → Issue detected → Janitor → Preview → Apply → Undo → Export without manual code changes. |   
   
# **1** **7** **. Product North Star**  
**“Make messy data feel fixable.”**  
DataMedic should reduce the fear and friction of working with imperfect datasets while keeping users in control of every meaningful change.  
