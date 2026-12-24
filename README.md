# Kirloskar Resource Optimizer

**Project Title:** AI-Driven Resource Allocation for Chiller Design Engineering

## Introduction

Kirloskar Resource Optimizer is a modular Python scheduling and resource allocation system for chiller design engineering workflows, powered by **Google OR-Tools CP-SAT**. It models sequential engineering stages, primary/secondary skill speeds, capacity restrictions, baseline optimal scheduling (Scenario 1), and disruption rescheduling with frozen work (Scenario 2).

## Business Problem

Chiller design engineering orders vary in tonnage capacity, priority, and due dates, while each order must pass through five sequential engineering stages. Engineers possess distinct primary and secondary skills with different execution speeds and capacity restrictions. Effective resource allocation requires accurate modeling of task sequences, skill eligibility, and effective durations before applying scheduling optimization.

## Technology Stack

- **Language:** Python 3.11+ (verified on Python 3.11.9 and 3.13.2)
- **Optimization:** Google OR-Tools CP-SAT (`ortools>=9.11.4210`)
- **Data & Reporting:** Pandas (`pandas>=2.2.0`), JSON (`data/sample_data.json`)
- **Visualization:** Matplotlib (`matplotlib>=3.9.0`)
- **Testing:** Pytest (`pytest>=8.0.0`)
- **Architecture:** Typed dataclasses, modular constraint/objective builders, integer half-day time representation

## Project Structure

```text
Kirloskar_ResourceOptimizer/
│
├── data/
│   └── sample_data.json
│
├── src/
│   └── resource_optimizer/
│       ├── __init__.py
│       ├── constraints.py
│       ├── data_loader.py
│       ├── disruption.py
│       ├── metrics.py
│       ├── models.py
│       ├── objective.py
│       ├── scenario1.py
│       ├── scenario2.py
│       ├── scheduler.py
│       ├── skill_manager.py
│       └── validators.py
│
├── tests/
│   ├── __init__.py
│   ├── test_constraints.py
│   ├── test_data_loader.py
│   ├── test_metrics.py
│   ├── test_objective.py
│   ├── test_scenario2.py
│   ├── test_scheduler.py
│   ├── test_skill_manager.py
│   └── test_validators.py
│
├── outputs/
│   ├── scenario1_schedule.csv
│   ├── scenario1_gantt.png
│   ├── scenario2_schedule.csv
│   ├── scenario2_gantt.png
│   ├── scenario_comparison.csv
│   └── scenario2_metrics.json
│
├── requirements.txt
├── .gitignore
└── README.md
```

## Input Data Description

Planning starts on **Day 1**.

### Customer Orders (`data/sample_data.json`)

| Order ID | Chiller Capacity | Priority | Weight | Due Day |
|---|---:|---|---:|---:|
| ORD-101 | 50 TR | Medium | 1 | 10 |
| ORD-102 | 200 TR | High | 2 | 12 |
| ORD-103 | 500 TR | Critical | 4 | 16 |
| ORD-104 | 100 TR | Medium | 1 | 15 |

### Sequential Task Workflow & Durations (Working Days)

Required task sequence:
`Thermal Sizing → 3D CAD Modeling → Sheet Metal & Piping → Electrical & PLC → 2D Manufacturing Drawings`

| Task | ORD-101 | ORD-102 | ORD-103 | ORD-104 |
|---|---:|---:|---:|---:|
| Thermal Sizing | 1 | 2 | 3 | 2 |
| 3D CAD Modeling | 2 | 3 | 4 | 2 |
| Sheet Metal & Piping | 2 | 3 | 4 | 2 |
| Electrical & PLC | 1 | 2 | 3 | 2 |
| 2D Manufacturing Drawings | 1 | 2 | 3 | 1 |

## Engineering Team and Competency Rules

| ID | Name | Role | Primary Skills | Secondary Skills | Restrictions / Notes |
|---|---|---|---|---|---|
| E1 | Anil | Senior Thermal Engineer | Thermal Sizing | None | Only thermal specialist for chillers > 200 TR |
| E2 | Priya | Mid CAD Engineer | 3D CAD Modeling, Sheet Metal & Piping | 2D Manufacturing Drawings (0.8x) | — |
| E3 | Rohan | Mid CAD Engineer | 3D CAD Modeling, Sheet Metal & Piping | Thermal Sizing (0.8x) | Thermal Sizing restricted to `<= 200 TR` |
| E4 | Sneha | Junior Draughtsman | 2D Manufacturing Drawings | Sheet Metal & Piping (0.8x) | — |
| E5 | Vikram | Electrical Designer | Electrical & PLC | None | — |

### Duration & Half-Day Rules

- **Primary skill duration:** `Original duration`
- **Secondary skill duration:** `Original duration × 1.25`, rounded **UP** to the nearest `0.5` working day
- **Internal representation:** Integer half-days (`1 working day = 2 half-days`) to avoid floating-point rounding issues:
  - `1 day → 1.5 days` (3 half-days)
  - `2 days → 2.5 days` (5 half-days)
  - `3 days → 4.0 days` (8 half-days)
  - `4 days → 5.0 days` (10 half-days)

## Installation

```bash
pip install -r requirements.txt
```

Run the unit test suite:

```bash
pytest -v
```

## Current Status

### Phase 1 (Complete)
- [x] Project directory structure and configuration
- [x] Customer order and engineering team input data (`data/sample_data.json`)
- [x] Typed domain models (`models.py`) and JSON loader (`data_loader.py`)
- [x] Skill eligibility, capacity restrictions, and half-day duration logic (`skill_manager.py`)
- [x] Comprehensive input and workflow validation (`validators.py`)
- [x] Unit test suite (`tests/`)

### Phase 2 – Scenario 1: Baseline Optimal Scheduling (Complete)
- [x] OR-Tools CP-SAT constraint & objective modeling (`constraints.py`, `objective.py`, `scheduler.py`)
- [x] Utilization, multi-factor bottleneck analysis, CSV export, and Gantt chart (`metrics.py`)
- [x] Executable Scenario 1 entry point (`scenario1.py`)
- [x] Expanded unit test suite (38 passing tests)

### Phase 3 – Scenario 2: Disruption Handling (Complete)
- [x] Day 3 rescheduling cutoff with frozen/partial task preservation (`disruption.py`)
- [x] Engineer E1 (Anil) Days 3–5 unavailability constraint and urgent `ORD-105` (`Critical`, `80 TR`, Due Day 11)
- [x] CP-SAT rescheduling, Scenario 1 vs Scenario 2 comparison, metrics JSON, and Gantt chart (`scenario2.py`)
- [x] Expanded unit test suite (47 passing tests)

### Phase 4 – Final Validation & Demonstration Readiness (Complete)
- [x] Project structure, output files, and reproducibility audited
- [x] Complete regression suite (`47 passed`) and end-to-end CLI verification
- [x] Finalized documentation and demonstration guide

---

## Phase 2: Scenario 1 – Baseline Optimal Scheduling

### Why Google OR-Tools CP-SAT?
- Handles disjunctive resource scheduling (`AddNoOverlap` over optional intervals), sequential precedence constraints, and integer tardiness objectives natively.
- Guarantees global optimality (`OPTIMAL` vs `FEASIBLE`) with exact integer half-day arithmetic, eliminating floating-point rounding errors.

### Constraint & Objective Modeling
- **Time Representation:** Internal integer half-days (`1 working day = 2 half-days`, `t = 0` corresponds to start of Day 1).
- **Task Precedence:** Within each order, `start(task_k+1) >= end(task_k)` following `Thermal Sizing → 3D CAD Modeling → Sheet Metal & Piping → Electrical & PLC → 2D Manufacturing Drawings`.
- **Skill Eligibility & Effective Durations:** Only qualified engineers are given optional assignment intervals (`AddExactlyOne` per task). Primary skills run at `1.0x` duration; secondary skills run at `1.25x` rounded up to the nearest `0.5` day. Rohan (`E3`) is restricted to `<= 200 TR` for Thermal Sizing.
- **No-Overlap:** `AddNoOverlap` ensures each engineer executes at most one task at a time.
- **Objective Function:** Minimize total weighted tardiness:
  $$\text{Total Weighted Tardiness} = \sum_{i} w_i \cdot \max(0, \text{CompletionDay}_i - \text{DueDay}_i)$$
  using priority weights `Medium = 1`, `High = 2`, `Critical = 4`, evaluated at the final `2D Manufacturing Drawings` task.

### Scheduling Assumptions
- Planning starts at the beginning of Day 1 (`Start_Day = 1.0`).
- Intervals in CSV/Gantt use `[Start_Day, End_Day)` where `End_Day - Start_Day = Duration_Days`.
- Order completion day for due-date comparison is elapsed working days (`End_Day - 1.0`), so 12 days of sequential work starting Day 1 finishes on Day 12.0 (on time for `Due Day 12`).
- Engineers have 100% availability across the common schedule makespan (no leave/disruptions in Scenario 1).

### Executing Scenario 1

In Windows CMD:
```cmd
set PYTHONPATH=src
python -m resource_optimizer.scenario1
```

In PowerShell:
```powershell
$env:PYTHONPATH = "src"
python -m resource_optimizer.scenario1
```

In Bash / macOS / Linux:
```bash
PYTHONPATH=src python -m resource_optimizer.scenario1
```

### Interpreting Outputs
- **`outputs/scenario1_schedule.csv`**: Exact column schema `Order_ID,Task_Name,Assigned_Engineer,Start_Day,End_Day,Duration_Days,Is_Secondary_Skill`.
- **`outputs/scenario1_gantt.png`**: Color-coded by customer order, hatched bars (`//`) indicate secondary-skill assignments (`0.8x` speed), arrows show sequential stage dependencies, and bar labels identify the assigned engineer.

### Scenario 1 Results Summary
- **Solver Status:** `OPTIMAL` (0.00% gap, `18.5` working-day makespan)
- **Total Weighted Tardiness:** `12.50` days (`ORD-101`: 0.0d, `ORD-102`: 0.5d, `ORD-103`: 2.0d, `ORD-104`: 3.5d)
- **Engineer Utilization (18.5d horizon):** `E1` Anil `32.43%` (6.0d), `E2` Priya `62.16%` (11.5d), `E3` Rohan `67.57%` (12.5d, highest utilization), `E4` Sneha `45.95%` (8.5d), `E5` Vikram `43.24%` (8.0d).
- **Primary Bottleneck:** `E5` (Vikram, Electrical Designer) — sole qualified engineer for all 4 `Electrical & PLC` tasks (`43.24%` utilization, zero backup coverage across the team).

---

## Phase 3: Scenario 2 – Disruption Handling

### Disruption Scenario
- **Rescheduling Cutoff:** Planning starts on Day 1; all work completed during Days 1–2 (`End_Day <= 3.0`) is frozen. Rescheduling begins on **Day 3**.
- **Partially Completed Work:** Tasks started before Day 3 and ending after Day 3 are split into a frozen completed segment `[Start_Day, 3.0)` and a remaining-duration segment `[>= 3.0, End_Day)` pinned to the in-progress engineer:
  - `ORD-102 | Thermal Sizing` (`E3` Rohan, secondary): `2.0d` frozen (`1.0 -> 3.0`), `0.5d` remaining (`3.0 -> 3.5`).
  - `ORD-103 | Thermal Sizing` (`E1` Anil): `1.0d` frozen (`2.0 -> 3.0`), `2.0d` remaining (`6.0 -> 8.0`).
  - (`ORD-101 | Thermal Sizing` on `E1` Anil is `100%` completed and frozen at `1.0 -> 2.0`.)
- **Engineer Unavailability:** `E1` (Anil) is unavailable throughout **Days 3–5** (`[3.0, 6.0)`) via a fixed CP-SAT no-overlap interval and returns on **Day 6**.
- **Urgent New Order (`ORD-105`):** Process Chiller, `80 TR`, `Critical` (weight `4`), Due Day `11`, 5 sequential tasks (`1d, 2d, 1d, 1d, 1d`).
- **Optimization Objective:** Minimize total weighted tardiness across all 5 orders using the same half-day integer convention as Scenario 1.

### Executing Scenario 2

In Windows CMD:
```cmd
set PYTHONPATH=src
python -m resource_optimizer.scenario2
```

In PowerShell:
```powershell
$env:PYTHONPATH = "src"
python -m resource_optimizer.scenario2
```

In Bash / macOS / Linux:
```bash
PYTHONPATH=src python -m resource_optimizer.scenario2
```

### Interpreting Outputs
- **`outputs/scenario2_schedule.csv`**: Columns `Order_ID,Task_Name,Assigned_Engineer,Start_Day,End_Day,Duration_Days,Is_Secondary_Skill,Is_Frozen`.
- **`outputs/scenario_comparison.csv`**: Order-level comparison of Scenario 1 vs Scenario 2 completion days, tardiness, weighted tardiness, completion delta, and slip indicator (`N/A` for new order `ORD-105`).
- **`outputs/scenario2_metrics.json`**: Solver status, weighted tardiness, utilization, secondary-skill assignments, delayed orders, Anil impact, bottleneck distinction, and mitigation recommendations.
- **`outputs/scenario2_gantt.png`**: Shows all 5 orders, dotted frozen segments, hatched secondary-skill bars, and shaded red band for Anil's Days 3–5 absence.

### Scenario 2 Bottlenecks & Mitigation Recommendations
- **Highest Utilization:** `E2` (Priya) and `E3` (Rohan) tied at `60.47%` (`13.0 / 21.5` days); `E4` (Sneha) at `55.81%` (`12.0d`), `E5` (Vikram) at `41.86%` (`9.0d`), `E1` (Anil) at `27.91%` (`6.0d`).
- **Single-Point-of-Failure Risks:** `E5` (Vikram) for all 5 `Electrical & PLC` tasks (`0` backup); `E1` (Anil) for `> 200 TR` Thermal Sizing (`ORD-103` paused during Days 3–5).
- **Mitigation Proposals (requiring separate CP-SAT simulation to quantify):**
  1. **Subcontracting:** Non-proprietary `2D Manufacturing Drawings` on lower-priority orders (e.g., `ORD-104`).
  2. **Cross-training:** Cross-train `E2`/`E3` on `Electrical & PLC` and upskill `E3` (Rohan) for `> 200 TR` Thermal Sizing review.
  3. **Selective Overtime:** Targeted post-Day-5 overtime on `E1`/`E5` critical-path tasks.

### Scenario Comparison Results

| Order ID | Priority | Due Day | S1 Completion | S2 Completion | Delta | Slipped | S1 Weighted Tardiness | S2 Weighted Tardiness |
|---|---|---:|---:|---:|---:|---|---:|---:|
| ORD-101 | Medium | 10 | 8.5 | 14.0 | +5.5 | True | 0.0 | 4.0 |
| ORD-102 | High | 12 | 12.5 | 13.0 | +0.5 | True | 1.0 | 2.0 |
| ORD-103 | Critical | 16 | 18.0 | 21.5 | +3.5 | True | 8.0 | 22.0 |
| ORD-104 | Medium | 15 | 18.5 | 16.0 | -2.5 | False | 3.5 | 1.0 |
| ORD-105 | Critical | 11 | N/A | 11.0 | N/A | N/A (New Order) | N/A | 0.0 |

- **Scenario 1 (Original 4 Orders):** `12.5` weighted tardiness days
- **Scenario 2 (Original 4 Orders Only):** `29.0` weighted tardiness days
- **Scenario 2 (All 5 Orders incl. `ORD-105`):** `29.0` weighted tardiness days *(includes additional order `ORD-105` and is not directly comparable with Scenario 1's 4-order total)*

---

## Limitations and Assumptions

- **Deterministic Reproducibility:** Both Scenario 1 (`scheduler.py`) and Scenario 2 (`scenario2.py`) configure CP-SAT with `num_search_workers = 1` and `random_seed = 42` without altering constraints or the weighted tardiness objective. Scenario 2 also reads `outputs/scenario1_schedule.csv` directly via `load_baseline_schedule_csv`, ensuring repeated runs produce byte-for-byte identical CSV schedules and comparison totals.
- **Working-Calendar Assumption:** Days are continuous working days starting on Day 1 (no weekends/holidays modeled).
- **Single-Tasking & Uninterrupted Remaining Work:** Each engineer works on at most one task at a time; partially completed tasks at Day 3 continue with the in-progress engineer for their remaining half-day duration.
- **Unsimulated Mitigations:** Subcontracting, cross-training, and overtime recommendations are engineering proposals and are not numerically claimed without separate CP-SAT simulation runs.

---

## How to Demonstrate This Project

Run all commands from the project root (`D:\Kirloskar_ResourceOptimizer`):

1. **Set Python source path:**
   - Windows CMD:
     ```cmd
     set PYTHONPATH=src
     ```
   - PowerShell:
     ```powershell
     $env:PYTHONPATH = "src"
     ```
2. **Verify all 47 automated unit & integration tests:**
   ```cmd
   python -m pytest -v
   ```
3. **Run Scenario 1 (Baseline Optimal Schedule):**
   ```powershell
   python -m resource_optimizer.scenario1
   ```
   Show `outputs/scenario1_schedule.csv` and `outputs/scenario1_gantt.png` (OPTIMAL, `12.50` weighted tardiness, Vikram `E5` single-point-of-failure bottleneck).
4. **Run Scenario 2 (Day 3 Disruption & `ORD-105` Rescheduling):**
   ```powershell
   python -m resource_optimizer.scenario2
   ```
   Show `outputs/scenario2_schedule.csv`, `outputs/scenario2_gantt.png` (frozen Days 1–2 work + Anil `E1` Days 3–5 absence + `ORD-105`), `outputs/scenario_comparison.csv`, and `outputs/scenario2_metrics.json`.
