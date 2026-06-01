import json
from models import Scenario
from scheduler import ChargingScheduler


def main():
    scenario_file = "scenario_1.json"
    
    print("====================================================")
    print("      Electric Bus Scheduler - Simulation Demo      ")
    print("====================================================")
    
    # 1. Load Scenario
    print(f"Loading scenario data from: {scenario_file}...")
    with open(scenario_file, "r") as f:
        data = json.load(f)
        
    scenario = Scenario.model_validate(data)
    print("[OK] Scenario successfully parsed and validated!")
    
    # 2. Instantiate and execute the Core Scheduling Engine
    print("\nRunning ChargingScheduler simulation...")
    scheduler = ChargingScheduler(scenario)
    per_bus_timeline, per_station_log = scheduler.run()
    print("[OK] Simulation finished successfully!")
    
    # 3. Present Per-Bus Timelines
    print("\n--- Per-Bus Journey Timelines ---")
    for bus_id, timeline in per_bus_timeline.items():
        print(f"\nBus: {bus_id} ({scheduler.fleet_map[bus_id].operator}) | Direction: {scheduler.fleet_map[bus_id].direction} | Departed: {scheduler.fleet_map[bus_id].departure_time}")
        if not timeline:
            print("  Bypassed all intermediate charging stations (zero charging events).")
            continue
        for idx, event in enumerate(timeline, 1):
            print(f"  Stop {idx}: Station {event['station']}")
            print(f"    - Arrived at:        {event['arrival_time']}")
            print(f"    - Wait in Queue:     {event['wait_duration_minutes']} min")
            if event['charge_duration_minutes'] > 0:
                print(f"    - Charging Started:  {event['charge_start_time']}")
                print(f"    - Charging Duration: {event['charge_duration_minutes']} min")
            else:
                print("    - Bypassed charging (0 min)")
            print(f"    - Departed at:       {event['departure_time']}")

    # 4. Present Per-Station Logs
    print("\n--- Per-Station Charging Chronological Logs ---")
    for station_name, log in per_station_log.items():
        print(f"\nStation {station_name}:")
        if not log:
            print("  No buses charged at this station during the simulation.")
            continue
        for idx, entry in enumerate(log, 1):
            print(f"  {idx}. Bus {entry['bus_id']} ({entry['operator']})")
            print(f"     Charged: {entry['charge_start_time']} -> {entry['charge_end_time']} | Waited: {entry['wait_duration_minutes']} min")


if __name__ == "__main__":
    main()
