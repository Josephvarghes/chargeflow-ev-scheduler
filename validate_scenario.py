import json
import os
from pydantic import ValidationError
from models import Scenario


def load_and_validate(file_path: str) -> Scenario:
    """Loads and validates a scenario JSON file against the Pydantic Scenario model."""
    print(f"Loading scenario file: {file_path}")
    with open(file_path, "r") as f:
        data = json.load(f)
    
    scenario = Scenario.model_validate(data)
    print("[OK] Successfully validated against the Pydantic model!")
    return scenario


def generate_json_schema(output_path: str):
    """Generates the JSON Schema from the Pydantic Scenario model for IDE autocomplete."""
    print(f"Generating JSON Schema to: {output_path}")
    schema = Scenario.model_json_schema()
    with open(output_path, "w") as f:
        json.dump(schema, f, indent=2)
    print("[OK] JSON Schema successfully generated!")


def demonstrate_validation_errors():
    """Deliberately triggers and displays structured Pydantic validation errors."""
    print("\n--- Demonstrating Robust Error Handling ---")
    
    # 1. Invalid Operator (should be 'kpn', 'freshbus', or 'flixbus')
    # 2. Invalid negative Weight
    # 3. Invalid departure time format
    # 4. Broken/missing station definition in route topology
    bad_data = {
        "scenario_name": "Broken Scenario Demo",
        "weights": {
            "weight_individual": -5.0,  # Negative weight!
            "weight_operator": 1.0,
            "weight_overall": 1.0
        },
        "physical_constants": {
            "battery_max_range_km": 240.0,
            "charging_duration_minutes": 25.0
        },
        "route_topology": [
            {
                "from_stop": "Bengaluru",
                "to_stop": "X",  # 'X' station config is missing below!
                "distance_km": 100.0
            }
        ],
        "stations": [
            {
                "name": "Bengaluru",
                "charger_capacity": 9999,
                "is_endpoint": True
            }
        ],
        "fleet": [
            {
                "id": "bus_1",
                "operator": "invalid_operator",  # Invalid operator!
                "direction": "Bengaluru->Kochi",
                "departure_time": "25:61"  # Invalid hour/minute time!
            }
        ]
    }
    
    try:
        Scenario.model_validate(bad_data)
    except ValidationError as e:
        print(f"Caught {e.error_count()} validation errors as expected:\n")
        for i, error in enumerate(e.errors(), 1):
            loc = " -> ".join(str(x) for x in error["loc"])
            print(f"Error {i}:")
            print(f"  Location: {loc}")
            print(f"  Message:  {error['msg']}")
            print(f"  Input:    {error.get('input')}\n")


def main():
    json_file = "scenario_1.json"
    schema_file = "schema.json"
    
    if not os.path.exists(json_file):
        print(f"Error: {json_file} does not exist.")
        return

    print("====================================================")
    print("    Electric Bus Scheduler - Ingestion Validator    ")
    print("====================================================")
    
    try:
        # Load and validate scenario_1.json
        scenario = load_and_validate(json_file)
        
        # Display summary of parsed data
        print(f"\nScenario Title: {scenario.scenario_name}")
        print(f"Weights: individual={scenario.weights.weight_individual}, "
              f"operator={scenario.weights.weight_operator}, "
              f"overall={scenario.weights.weight_overall}")
        print(f"Buses Loaded: {len(scenario.fleet)}")
        for bus in scenario.fleet:
            print(f"  - Bus {bus.id} ({bus.operator}) departing {bus.direction} at {bus.departure_time}")
        route_str = " -> ".join([seg.from_stop for seg in scenario.route_topology] + [scenario.route_topology[-1].to_stop])
        print(f"Route topology defined: {route_str}")
        
        # Generate JSON Schema
        print()
        generate_json_schema(schema_file)
        
        # Demonstrate error catching
        demonstrate_validation_errors()
        
    except Exception as ex:
        print(f"\nValidation failed: {ex}")


if __name__ == "__main__":
    main()
