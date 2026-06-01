import json
import streamlit as st
import pandas as pd
from models import Scenario
from scheduler import ChargingScheduler

# Set Streamlit Page Config
st.set_page_config(
    page_title="Chargeflow EV Scheduler",
    page_icon="🚌",
    layout="wide",
    initial_sidebar_state="collapsed"
)


def generate_scenario_data(scenario_id: int) -> dict:
    """
    On-the-fly scenario generator building exact topologies, weights,
    and fleet departures for Scenarios 1 to 5 to avoid hardcoding.
    """
    operators_cycle = ["kpn", "freshbus", "flixbus"]
    
    # 1. Base Topology (Dynamic representation)
    route_topology = [
        {"from_stop": "Bengaluru", "to_stop": "A", "distance_km": 100.0},
        {"from_stop": "A", "to_stop": "B", "distance_km": 120.0},
        {"from_stop": "B", "to_stop": "C", "distance_km": 100.0},
        {"from_stop": "C", "to_stop": "D", "distance_km": 120.0},
        {"from_stop": "D", "to_stop": "Kochi", "distance_km": 100.0}
    ]
    
    stations = [
        {"name": "Bengaluru", "charger_capacity": 9999, "is_endpoint": True},
        {"name": "A", "charger_capacity": 1, "is_endpoint": False},
        {"name": "B", "charger_capacity": 1, "is_endpoint": False},
        {"name": "C", "charger_capacity": 1, "is_endpoint": False},
        {"name": "D", "charger_capacity": 1, "is_endpoint": False},
        {"name": "Kochi", "charger_capacity": 9999, "is_endpoint": True}
    ]
    
    physical_constants = {
        "battery_max_range_km": 240.0,
        "charging_duration_minutes": 25.0,
        "bus_velocity_km_h": 60.0
    }
    
    # Defaults
    weights = {"weight_individual": 1.0, "weight_operator": 1.0, "weight_overall": 1.0}
    fleet = []
    
    def add_departures(direction: str, count: int, interval_minutes: int, operator_override=None):
        start_hour, start_minute = 19, 0
        for i in range(count):
            total_offset = i * interval_minutes
            curr_h = start_hour + (start_minute + total_offset) // 60
            curr_m = (start_minute + total_offset) % 60
            time_str = f"{curr_h:02d}:{curr_m:02d}"
            
            # Cycle operators
            if operator_override:
                op = operator_override[i % len(operator_override)]
            else:
                op = operators_cycle[i % len(operators_cycle)]
                
            bus_id = f"bus_{direction[0]}_{i+1}"
            fleet.append({
                "id": bus_id,
                "operator": op,
                "direction": direction,
                "departure_time": time_str
            })

    if scenario_id == 1:
        name = "Scenario 1 - Even Spacing (15-min intervals)"
        add_departures("Bengaluru->Kochi", 10, 15)
        add_departures("Kochi->Bengaluru", 10, 15)
        
    elif scenario_id == 2:
        name = "Scenario 2 - Bunched Start (8-min early contention)"
        add_departures("Bengaluru->Kochi", 10, 8)
        add_departures("Kochi->Bengaluru", 10, 8)
        
    elif scenario_id == 3:
        name = "Scenario 3 - Asymmetric Load (10 vs 4 buses)"
        add_departures("Bengaluru->Kochi", 10, 15)
        add_departures("Kochi->Bengaluru", 4, 15)
        
    elif scenario_id == 4:
        name = "Scenario 4 - Operator-Heavy Contention (KPN Dominant)"
        weights = {"weight_individual": 1.0, "weight_operator": 2.0, "weight_overall": 1.0}
        kpn_dominant = ["kpn", "kpn", "kpn", "freshbus", "kpn", "kpn", "kpn", "flixbus", "kpn", "kpn"]
        add_departures("Bengaluru->Kochi", 10, 15, operator_override=kpn_dominant)
        add_departures("Kochi->Bengaluru", 10, 15)
        
    elif scenario_id == 5:
        name = "Scenario 5 - Worst Case Convergence"
        add_departures("Bengaluru->Kochi", 10, 8)
        add_departures("Kochi->Bengaluru", 10, 8)
        
    return {
        "scenario_name": name,
        "weights": weights,
        "physical_constants": physical_constants,
        "route_topology": route_topology,
        "stations": stations,
        "fleet": fleet,
        "active_rules": [
            {
                "rule_id": "time_of_day_electricity_cost",
                "enabled": True,
                "parameters": {
                    "peak_hours": ["18:00-22:00"],
                    "peak_rate_multiplier": 1.5,
                    "standard_rate_per_kwh": 6.5
                }
            }
        ]
    }


def load_and_run_scenario(scenario_id: int):
    """
    Ingestion & simulation gateway: builds scenario configurations on the fly,
    parses them through Phase 1 Pydantic models, and runs the Phase 2 scheduling engine.
    """
    raw_data = generate_scenario_data(scenario_id)
    
    # 1. Parse and validate through Pydantic model
    scenario = Scenario.model_validate(raw_data)
    
    # 2. Run ChargingScheduler discrete simulation
    scheduler = ChargingScheduler(scenario)
    per_bus_timeline, per_station_log = scheduler.run()
    
    return scenario, per_bus_timeline, per_station_log


def main():
    st.title("🔌 Chargeflow - Electric Bus Network Scheduler")
    st.markdown(
        "A purely functional scheduling dashboard that models charging requirements, "
        "minimizes bottleneck delays, and balances charging queues dynamically via tunable scenario weights."
    )
    st.markdown("---")

    # 1. Scenario Selector Component
    st.subheader("📋 Scenario Configuration Selection")
    scenario_id = st.selectbox(
        "Choose a simulation scenario to execute:",
        [1, 2, 3, 4, 5],
        format_func=lambda x: {
            1: "Scenario 1: Even Spacing (10 buses each direction, 15-min intervals)",
            2: "Scenario 2: Bunched Start (10 buses each direction, 8-min intervals)",
            3: "Scenario 3: Asymmetric Load (10 forward vs 4 reverse, 15-min intervals)",
            4: "Scenario 4: Operator-Heavy (KPN dominant, operator weight set to 2.0)",
            5: "Scenario 5: Worst Case Convergence (High contentions at B and C)"
        }[x]
    )

    # Load and run scheduler for selected scenario
    scenario, per_bus_timeline, per_station_log = load_and_run_scenario(scenario_id)

    # 2. Input Configuration Section
    st.markdown("### 📥 Input Scenario Configuration Parameters")
    with st.expander("View Input Scenario Parameters & Fleet Info (JSON & Tables)", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**Tunable Objective Weights**")
            weights_df = pd.DataFrame([{
                "Weight Name": k,
                "Value": v
            } for k, v in scenario.weights.model_dump().items()])
            st.dataframe(weights_df, use_container_width=True, hide_index=True)
            
            st.markdown("**Physical Parameters & Constants**")
            constants_df = pd.DataFrame([{
                "Parameter": k.replace("_", " ").title(),
                "Value": v
            } for k, v in scenario.physical_constants.model_dump().items()])
            st.dataframe(constants_df, use_container_width=True, hide_index=True)
            
        with col2:
            st.markdown("**Route Stops Sequence & Segments**")
            route_df = pd.DataFrame([{
                "From stop": seg.from_stop,
                "To stop": seg.to_stop,
                "Distance (km)": seg.distance_km
            } for seg in scenario.route_topology])
            st.dataframe(route_df, use_container_width=True, hide_index=True)
            
            st.markdown("**Station Allocations**")
            stations_df = pd.DataFrame([{
                "Station Name": station.name,
                "Chargers Available": "Infinite (Depot)" if station.is_endpoint else station.charger_capacity,
            } for station in scenario.stations])
            st.dataframe(stations_df, use_container_width=True, hide_index=True)

        st.markdown("**Initial Bus Departure Schedule**")
        fleet_df = pd.DataFrame([{
            "Bus ID": bus.id,
            "Operator": bus.operator.upper(),
            "Direction": bus.direction,
            "Initial Departure Time": bus.departure_time
        } for bus in scenario.fleet])
        st.dataframe(fleet_df, use_container_width=True, hide_index=True)

    st.markdown("---")

    # 3. Output Section - Per-Bus Timetable
    st.markdown("### 🚌 Per-Bus Timeline and Charging Reports")
    
    # Summary of all bus arrivals
    summary_data = []
    for bus in scenario.fleet:
        timeline = per_bus_timeline[bus.id]
        charge_events = len([e for e in timeline if e["charge_duration_minutes"] > 0])
        total_wait = sum(e["wait_duration_minutes"] for e in timeline)
        final_arrival = timeline[-1]["departure_time"] if timeline else "N/A"
        summary_data.append({
            "Bus ID": bus.id,
            "Operator": bus.operator.upper(),
            "Direction": bus.direction,
            "Departure": bus.departure_time,
            "Charges Performed": charge_events,
            "Total Wait Duration (min)": total_wait,
            "Final Arrival Destination": final_arrival
        })
    summary_df = pd.DataFrame(summary_data)
    st.markdown("**Fleet Journey Summary Dataframe**")
    st.dataframe(summary_df, use_container_width=True, hide_index=True)

    # Detailed Bus Timeline Selector
    st.markdown("**Chronological Segment Logs per Bus**")
    selected_bus_id = st.selectbox("Select a Bus to inspect its detailed journey logs:", summary_df["Bus ID"].tolist())
    
    if selected_bus_id:
        bus_timeline = per_bus_timeline[selected_bus_id]
        bus_info = next(b for b in scenario.fleet if b.id == selected_bus_id)
        
        st.markdown(f"Timeline logs for **{selected_bus_id}** ({bus_info.operator.upper()} | {bus_info.direction}):")
        
        bus_timeline_records = []
        for idx, event in enumerate(bus_timeline, 1):
            bus_timeline_records.append({
                "Seq Order": idx,
                "Station Stop": event["station"],
                "Arrival Time": event["arrival_time"],
                "Wait Time in Queue (min)": event["wait_duration_minutes"],
                "Charging Commenced": event["charge_start_time"],
                "Charging Period (min)": event["charge_duration_minutes"],
                "Departure Time": event["departure_time"]
            })
        
        bus_timeline_df = pd.DataFrame(bus_timeline_records)
        st.dataframe(bus_timeline_df, use_container_width=True, hide_index=True)

    st.markdown("---")

    # 4. Output Section - Per-Station View
    st.markdown("### ⚡ Per-Station Charging Chronological Logs")
    
    # Active scheduling stations A, B, C, D
    active_station_names = ["A", "B", "C", "D"]
    tabs = st.tabs([f"Station {name}" for name in active_station_names])
    
    for tab, station_name in zip(tabs, active_station_names):
        with tab:
            log = per_station_log[station_name]
            if not log:
                st.info(f"No buses utilized the charging facilities at Station {station_name} in this run.")
            else:
                station_records = []
                for idx, entry in enumerate(log, 1):
                    station_records.append({
                        "Priority Order": idx,
                        "Bus ID": entry["bus_id"],
                        "Operator": entry["operator"].upper(),
                        "Charge Start Time": entry["charge_start_time"],
                        "Charge End Time": entry["charge_end_time"],
                        "Wait Duration before Charging (min)": entry["wait_duration_minutes"]
                    })
                station_df = pd.DataFrame(station_records)
                st.dataframe(station_df, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
