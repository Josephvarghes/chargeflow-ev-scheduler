# Chargeflow - Electric Bus Network Charging Scheduler

Chargeflow is a data-driven, highly extensible discrete event scheduler designed to optimize and coordinate charging routines across an electric bus fleet. The scheduler prevents bottleneck contention at charging points, optimizes operator schedules, and minimizes overall system transit delays.

A primary requirement of the simulation engine is **strict separation between scheduling logic and configuration**. The network topology, station capacities, operational weights, fleet departure schedules, and optimization constraints are defined completely via static data files (JSON), enabling instant simulation changes without modifying Python source code.

---

## 🚀 Getting Started

### 1. Installation & Environment Setup

This project requires **Python 3.10+**. 

Clone the repository and install required dependencies using `requirements.txt`:

```bash
# Clone the repository (if not already done)
git clone https://github.com/Josephvarghes/chargeflow-ev-scheduler.git
cd chargeflow-ev-scheduler

# Create and activate a virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install required dependencies (Pydantic v2)
pip install -r requirements.txt
```

### 2. Run Scenario Validation

We provide a pre-packaged verification script `validate_scenario.py` that loads and validates the base configuration scenario, auto-compiles the JSON Schema, and showcases robustness under schema failure test cases.

Run the validator with:

```bash
python validate_scenario.py
```

Upon execution, the script will:
* Load and structurally parse the `scenario_1.json` data configuration.
* Compile the underlying Python Pydantic models into a portable IDE-compatible schema file named `schema.json`.
* Intentionally execute standard schema error tests to demonstrate how incorrect parameters (negative weights, wrong operators, incorrect departure timestamp syntax, or disconnected segment topologies) are captured and reported.

---

## 📊 Core Data Schema & Models

The simulation scenario is constructed from nested models designed under **Pydantic v2** in `models.py`:

* **`Scenario`**: The root configuration object coordinating weights, network characteristics, route flow, station rules, fleet configuration, and active rules.
* **`WeightConfig`**: Centralized weights representing key objective optimizations:
  * `weight_individual`: Minimize individual bus station waiting delays.
  * `weight_operator`: Support smooth, group-level operations per bus operator fleet.
  * `weight_overall`: Minimize entire network transit completion time.
* **`PhysicalConstants`**: Core system parameters such as standard vehicle velocity (`bus_velocity_km_h`, default `60.0`), battery maximum limits (`battery_max_range_km`, default `240.0`), and standardized charging intervals (`charging_duration_minutes`, default `25.0`).
* **`RouteSegment`**: Dynamic linear connection segment representing consecutive stop identifiers (`from_stop` $\rightarrow$ `to_stop`) and precise segment lengths (`distance_km`).
* **`StationConfig`**: Definition of stations, their charger capacity limit, and depot flags (`is_endpoint`).
* **`Bus`**: Identifies a specific fleet vehicle:
  * `id`: Unique identifier.
  * `operator`: Strictly limited to `"kpn"`, `"freshbus"`, or `"flixbus"`.
  * `direction`: Direct course bounds (e.g. `"Bengaluru->Kochi"`).
  * `departure_time`: 24-hour departure schedule (e.g. `"19:15"`).
* **`RuleConfig`**: Configuration wrapper for dynamic system rules containing a `rule_id`, an activation flag, and a generic parameter mapping dict.

---

## 🛠️ Dynamic Route Validation

To prevent invalid simulations before they reach the execution engine, `models.py` employs a dynamic `@model_validator` inside the `Scenario` model. It performs critical runtime assertions on the parsed JSON:

1. **Station Existence**: Asserts that every stop referenced inside the `route_topology` segments maps to a valid declared `StationConfig`.
2. **Topology Continuity**: Traverses the segments to verify that they represent a continuous, connected path containing exactly one origin (departure-only depot) and one destination (arrival-only depot).

---

## 🧩 Adding Custom Rules Tomorrow (e.g., "Time-of-day electricity cost")

Adding new scheduling constraints, penalties, or cost objectives can be achieved **entirely without breaking existing code** by leveraging Pydantic's flexible dictionary mapping:

### Step 1: Define the rule configuration in your JSON
Add the new rule under the `active_rules` array inside your scenario JSON file:

```json
"active_rules": [
  {
    "rule_id": "time_of_day_electricity_cost",
    "enabled": true,
    "parameters": {
      "peak_hours": ["18:00-22:00"],
      "peak_rate_multiplier": 1.5,
      "standard_rate_per_kwh": 6.5
    }
  }
]
```

### Step 2: Access the parameters dynamically in Python
The Pydantic engine will automatically parse these arguments into a generic python dictionary (`dict[str, Any]`) within the `RuleConfig` model.

Inside the scheduling engine, you can pull the rule parameters safely:

```python
# Safe dynamic parameter extraction within scheduling logic
for rule in scenario.active_rules:
    if rule.rule_id == "time_of_day_electricity_cost" and rule.enabled:
        peak_hours = rule.parameters.get("peak_hours", [])
        multiplier = rule.parameters.get("peak_rate_multiplier", 1.0)
        # Apply logic to scheduler calculations...
```

For strict static validation, developers can also extend Pydantic models by specifying concrete subclasses of `RuleConfig` using discriminated unions (e.g., `Field(..., discriminator='rule_type')`), keeping code modular and fully backward-compatible.