# Architecture Documentation - Electric Bus Network Scheduling System

**Author:** Joseph Varghese  
**Date:** June 2, 2026  
**Version:** 1.0.0

---

## 1. Executive Summary & Design Philosophy

The Electric Bus Network Scheduling System is designed as a **decoupled, data-driven discrete event simulator**. The primary architectural directive is the strict separation of **business rules/network state** (topology, constants, vehicle schedules, optimization weights) from the **computational scheduling engine**. 

By treating the physical world and scheduling policies as configuration data (JSON/YAML), the simulation engine remains completely agnostic to route layouts, operator structures, station capacities, and battery technologies. Expanding the network or adjusting fleet objectives requires zero changes to the core Python codebase, enabling rapid iteration and seamless deployment of new scenarios.

```mermaid
graph TD
    JSON[Scenario JSON Config] -->|Validated By| Pydantic[Pydantic Models]
    Pydantic -->|Type-Safe Object| Engine[Scheduling Engine]
    Engine -->|Discrete Event Loop| Simulator[Chronological Simulator]
    Simulator -->|Custom Heuristics| Priority[Contention & Scoring Engine]
    Simulator -->|Timeline Dicts| Output[Structured Logs & Timelines]
    Output --> Streamlit[Streamlit UI Dashboard]
```

---

## 2. Framework & Scheduling Approach

### 2.1 Decoupled Data-Driven Design
A common anti-pattern in scheduling systems is hardcoding physical parameters (e.g., stop sequences like "A, B, C, D") or optimization targets directly into the algorithm. In this architecture, all constraints are loaded dynamically. The Pydantic model parses and validates the entire graph at startup, and the scheduler interprets this graph at runtime. 
This approach provides several critical benefits:
- **Agility**: Operational planners can test new topologies (e.g., adding stops, modifying distances) by simply writing a new JSON file.
- **Maintainability**: Engine code is concise and focused entirely on the mechanics of travel, queuing, and charging.
- **Verification**: Schema parsing acts as an immediate sanity check, rejecting invalid inputs (such as negative weights or broken topologies) before executing computationally expensive simulations.

### 2.2 Discrete-Event / Minute-by-Minute Chronological Loop
The scheduling engine implements a chronological minute-by-minute simulation loop. A chronological loop is mathematically and practically superior to static mathematical program solvers (like integer linear programming) for this problem domain because of:
1. **Queue Realism**: It models queues as dynamic, time-varying states. Buses arrive, wait, occupy chargers, and release them in sequence. This natively handles time-dependent blocking and congestion.
2. **State Tracking**: Bus battery capacity, station state, and operator positions are updated step-by-step.
3. **Traceability**: The engine outputs exact chronological logs that are immediately human-auditable, showing the precise minute a bus enters a queue, starts charging, or departs.

---

## 3. Data Structure Design & Validation

The scenario configuration uses a nested, strongly-typed schema defined via Pydantic v2. Pydantic ensures type safety, handles type conversion, and provides rich validation errors.

```
Scenario
├── scenario_name (str)
├── weights (WeightConfig)
│   ├── weight_individual (float)
│   ├── weight_operator (float)
│   └── weight_overall (float)
├── physical_constants (PhysicalConstants)
│   ├── battery_max_range_km (float)
│   ├── charging_duration_minutes (float)
│   └── bus_velocity_km_h (float)
├── route_topology (List[RouteSegment])
│   └── RouteSegment: from_stop (str), to_stop (str), distance_km (float)
├── stations (List[StationConfig])
│   └── StationConfig: name (str), charger_capacity (int), is_endpoint (bool)
├── fleet (List[Bus])
│   └── Bus: id (str), operator (str), direction (str), departure_time (str)
└── active_rules (List[RuleConfig])
    └── RuleConfig: rule_id (str), enabled (bool), parameters (dict)
```

### Dynamic Graph Validation
Beyond simple type-checking, the `Scenario` model implements a dynamic `@model_validator` that runs after initialization to enforce graph integrity:
- **Station Definitions**: Validates that all stops referenced in the `route_topology` segments exist in the `stations` configuration list.
- **Path Continuity**: Verifies that the segments form a single, continuous line without disjoint components.
- **Endpoint Identification**: Confirms that there is exactly one origin depot (departure stop with no incoming segments) and exactly one destination depot (arrival stop with no outgoing segments).

---

## 4. Future Foresight & Extensibility Strategy

Our data models and scheduler were architected with foresight to support tomorrow’s business requirements without breaking backwards compatibility or requiring core engine rewrites. Below are four key future requirements and how they are handled:

### 4.1 Different Charger Speeds & Types
* **The Requirement**: Stations may upgrade to ultra-fast chargers, or have a mix of slow and fast chargers (e.g., 50kW vs. 150kW).
* **The Solution**: 
  The `StationConfig` model can be extended with a list of charger specifications without breaking the schema:
  ```json
  "stations": [
    {
      "name": "B",
      "charger_capacity": 2,
      "is_endpoint": false,
      "chargers": [
        {"id": "c1", "type": "fast", "charge_speed_kw": 150},
        {"id": "c2", "type": "slow", "charge_speed_kw": 50}
      ]
    }
  ]
  ```
  The scheduler's charging duration calculation (which currently defaults to the global constant `charging_duration_minutes`) will dynamically adjust based on the specific charger speed assigned to the bus.

### 4.2 Time-of-Day Electricity Costs
* **The Requirement**: Electricity prices fluctuate throughout the day, penalizing charging during peak hours.
* **The Solution**:
  We anticipated this by adding the `active_rules` section to our schema. Tomorrow’s pricing parameters are defined as:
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
  The scheduler handles this dynamically. During the simulation loop, when evaluating a charging decision, the scoring engine queries `active_rules` and applies a penalty factor to `calculate_station_score` if the current simulation time falls within `peak_hours`.

### 4.3 Traffic Delays Extending Travel Time
* **The Requirement**: Road congestion dynamically increases travel times on specific route segments during certain hours.
* **The Solution**:
  We can model this using the extensible `active_rules` framework:
  ```json
  "active_rules": [
    {
      "rule_id": "dynamic_traffic_delays",
      "enabled": true,
      "parameters": {
        "affected_segments": [
          {"from_stop": "A", "to_stop": "B", "start_time": "17:00", "end_time": "19:30", "delay_multiplier": 1.4}
        ]
      }
    }
  ]
  ```
  The travel duration calculation (`remaining_travel_minutes = distance * 60 / velocity`) checks if the segment and current simulation time match a delay profile, multiplying the travel time accordingly. The scheduling logic itself remains completely unchanged.

### 4.4 Priority Fleets (Emergency / VIP buses)
* **The Requirement**: Certain buses (e.g., express shuttle runs, emergency fleets) must bypass standard queues.
* **The Solution**:
  We can add an optional `priority` field to the `Bus` model with a default value of `1` (normal priority).
  ```json
  "fleet": [
    {
      "id": "bus_special_1",
      "operator": "freshbus",
      "direction": "Bengaluru->Kochi",
      "departure_time": "19:00",
      "priority": 3
    }
  ]
  ```
  The contention resolution engine (`_resolve_queue_contention`) reads this parameter from the bus state and factors it directly into the priority score, ensuring priority buses bubble to the top of the queue automatically.

---

## 5. Extensibility Examples

### 5.1 Dynamic Weight Adjustment
Optimization behavior is fully controlled via the data file, avoiding scattered code changes. To alter scheduler behavior (e.g., to heavily prioritize operator fleet alignment), we modify the weights in the JSON scenario configuration:

```json
  "weights": {
    "weight_individual": 1.0,
    "weight_operator": 5.0,
    "weight_overall": 1.0
  }
```

### 5.2 Plugging in a New Scoring Rule
Adding a new rule to the scheduler is simple. Rather than modifying the main simulation loop, engineers write a localized function and register it with the scoring or contention engines.

The example below shows how a developer can plug a new **Peak Electricity Cost Rule** into the existing scoring engine:

```python
# scheduler.py (Scoring Engine Extensibility Example)

def apply_peak_electricity_penalty(scheduler: "ChargingScheduler", bus: Bus, station_name: str) -> float:
    """
    Evaluates peak electricity hours and penalizes optional charging 
    decisions if charging during peak periods.
    """
    # 1. Look up the rule from the active rules configuration
    peak_rule = next(
        (r for r in scheduler.scenario.active_rules if r.rule_id == "time_of_day_electricity_cost"), 
        None
    )
    if not peak_rule or not peak_rule.enabled:
        return 0.0  # Rule is inactive, no penalty applied
        
    # 2. Extract configuration parameters dynamically
    peak_hours = peak_rule.parameters.get("peak_hours", [])
    rate_multiplier = peak_rule.parameters.get("peak_rate_multiplier", 1.0)
    
    # Convert current simulation clock to time string
    current_time_str = format_minutes_to_time(scheduler.current_time)
    
    # 3. Check if current simulation time falls inside any peak window
    # (Assuming simple hour comparison for demonstration)
    current_hour = scheduler.current_time // 60
    for hour_range in peak_hours:
        start_hour = int(hour_range.split("-")[0].split(":")[0])
        end_hour = int(hour_range.split("-")[1].split(":")[0])
        
        if start_hour <= current_hour < end_hour:
            # Apply cost penalty (scaled by standard weights)
            penalty = -25.0 * rate_multiplier * scheduler.scenario.weights.weight_overall
            return penalty
            
    return 0.0

# Inside ChargingScheduler.calculate_station_score():
# self.score += apply_peak_electricity_penalty(self, bus, station_name)
```

---

## 6. System Assumptions

The simulation engine is designed around the following architectural and physical assumptions:

1. **Perfect Equipment Reliability**: 
   All chargers at stations (A, B, C, D) have 100% uptime and work at nominal speed. Vehicles never suffer breakdown events, tire punctures, or battery degradation.
2. **Perfect Queue Discipline**: 
   Buses queue and charge in a strict orderly fashion determined by the scheduling contention resolution rules. Backtracking is physically impossible, and buses must visit active stops sequentially.
3. **No Traffic and Weather Fluctuations**: 
   Bus velocity is strictly uniform ($60\text{ km/h}$) across all vehicles, segments, and timestamps. Variations due to traffic, weather, or driver profiles are not modeled unless explicitly specified via active scenario rules.
4. **Deterministic Replenishment**: 
   Charging events take exactly $25\text{ minutes}$ and restore the battery to exactly $100\%$ capacity ($240\text{ km}$ range), regardless of the battery state when entering the charger.
