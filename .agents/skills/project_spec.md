# Project Specification - Bus Charging Scheduler

## 1. Tech Stack & Architecture

* **Core Programming Language & Frameworks**
    * **Language:** Python
    * **Web UI Framework:** Streamlit
    * **Repository Structure:** Single, unified repository
    * **Runtime Execution:** Single, unified process
    * **Hosting Platform:** Streamlit Community Cloud (free public deployment)
    * **Dependency Management:** Pip-compatible libraries documented exclusively in a root `requirements.txt`
* **Architectural Boundaries & Constraints**
    * **State Management:** Strictly in-memory data processing
    * **Database Integration:** Strictly forbidden (no external or local database engine)
    * **User Authentication:** Strictly forbidden (no login, session, or role management layers)
    * **Mapping Visualization:** Strictly forbidden (no visual maps, GIS integrations, or geo-coordinates)
* **Scalability & Extensibility Requirements**
    * **Weight Configuration:** Weight tunability must be centralized in one obvious location (no scattered code references)
    * **Engine Extensibility:** Adding a new soft or hard rule must be possible without rewriting or modifying the core scheduling engine
    * **Data Model Agnosticism:** Expanding the route model (adding stations, scaling operators, expanding fleet, modifying segment lengths) must be supported through data configuration modifications alone without engine modifications

---

## 2. Strict Business Logic & Rules

* **Physical Route & Segment Constants**
    * **Path Segments & Precise Distances:**
        * Bengaluru ↔ A: 100 km
        * A ↔ B: 120 km
        * B ↔ C: 100 km
        * C ↔ D: 120 km
        * D ↔ Kochi: 100 km
        * Total Route Distance: 540 km
    * **Active Charging Stations:** Only stations A, B, C, and D shall support scheduling and charging activities
    * **Route Endpoints:** Bengaluru and Kochi shall serve as departure and arrival terminals only and are excluded from scheduling calculations
* **Physical Constants & Performance Specifications**
    * **Maximum Bus Range:** Exactly 240 km on a 100% full battery charge
    * **Charging replenishment:** Charging must always replenish the battery level to exactly 100% capacity
    * **Charging Duration:** Fixed duration of exactly 25 minutes per charge action
    * **Bus Traveling Velocity:** Uniform speed across all buses; no traffic fluctuations or segment velocity differences allowed
    * **Travel Duration Calculation:** Travel time must be directly proportional to segment distance (e.g., at 60 km/h velocity, a 100 km segment must take exactly 100 minutes)
* **Fleet Configurations**
    * **Total Active Fleet Size:** Exactly 20 buses per scenario
    * **Directional Split:** Exactly 10 buses must travel Bengaluru → Kochi, and exactly 10 buses must travel Kochi → Bengaluru
    * **Fleet Operators:** All buses must belong to KPN, Freshbus, or Flixbus
* **Hard Operational Rules (Mandatory Checkpoints)**
    * **Range Limits:** No bus shall travel more than 240 km without a charging event
        * Range must be valid from departure terminal to the first charging station
        * Range must be valid between any consecutive charging stations
        * Range must be valid from the final charging station to the arrival terminal
    * **Invalidation Criteria:** Any schedule violating the 240 km maximum travel range limit must be flagged as invalid
    * **Station Charging Capacity:** Each charging station (A, B, C, D) has exactly 1 charger
        * Only a single bus can use a charger at any unique timestamp
    * **Sequential Pathing:** Buses must visit active charging stations in absolute sequential order based on their direction of travel (no backtracking allowed)
* **Soft Rules & Optimization Weightings (Tunable Goals)**
    * **Tuneable Objectives:**
        1. **Individual Bus:** Minimizing individual bus wait times at charging stations
        2. **Operator Fleet:** Ensuring smooth, group-level operations for each operator's fleet
        3. **Overall Network:** Minimizing overall elapsed transit time across the entire fleet
    * **Weights Parameterization:** Weights (`individual`, `operator`, `overall`) must be parameterized, tunable via config, and default to 1.0 (unless scenario states otherwise)

---

## 3. Problem Statements / Tasks

* **Task 1: Scenario Parser & Data Format**
    * Build an ingestion framework to parse the 5 pre-defined scenarios:
        * **Scenario 1 (Even spacing):** Departures spaced at 15-minute intervals starting at 19:00 in both directions.
        * **Scenario 2 (Bunched start):** 8-minute departure clusters for the first 50 minutes in both directions (heavy early contention).
        * **Scenario 3 (Asymmetric load):** 10 buses in Bengaluru→Kochi (15-min spacing) vs. 4 buses in Kochi→Bengaluru.
        * **Scenario 4 (Operator-heavy):** KPN operator dominates Bengaluru→Kochi fleet (8 of 10 buses). Initial weights must be set to `individual = 1.0`, `operator = 2.0`, `overall = 1.0`.
        * **Scenario 5 (Worst case convergence):** 20 buses dispatched within a 72-minute window (every 8 min) from both ends, leading to maximum contention at B and C.
* **Task 2: Core Scheduling Engine**
    * Compute the optimal charging plan (which stations to charge at) for each of the 20 buses.
    * Establish arrival, waiting queue, charging start/end, and departure times for each bus at each station.
    * Resolve charging station queues based on tunable weights to decide bus charging priority during conflicts.
    * Output a complete chronological timeline per bus including wait durations and final arrival times.
* **Task 3: Streamlit Interface Development**
    * **Scenario Selector:** Dropdown element at the top of the interface to choose one of the 5 scenarios.
    * **Scenario View:** Render an input table showing raw departure schedules for review.
    * **Per-Bus Timetable:** Render a structured table detailing every bus's journey timeline, charger utilization, wait times, and arrival times.
    * **Per-Station View:** Render a sequential list for stations A, B, C, and D detailing charging order and queue timelines.
* **Task 4: Documentation Deliverables**
    * **README.md:** Provide complete steps for running locally, modifying weight parameters, and appending new scheduling rules.
    * **ARCHITECTURE.md:** Explain:
        * Chosen scheduling algorithm and justification.
        * Data schema representation.
        * Scalability strategy for resolving anticipated data changes using configuration alone.
        * Code samples for setting weights and implementing new rules.
        * Verified assumptions.

---

## 4. Security & Performance Constraints

* **Operational Constraints**
    * **Code Visibility:** Code repository must remain entirely public on GitHub.
    * **System Performance:** UI updates and schedule computations must render immediately upon scenario selection.
    * **Scalability Bounds:** Computing larger dimensions (scaled buses/stations) must be performant without complete engine refactoring.
