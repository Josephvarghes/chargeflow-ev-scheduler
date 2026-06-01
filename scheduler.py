from typing import Dict, Any, List, Tuple
from models import Scenario, Bus


def parse_time_to_minutes(time_str: str) -> int:
    """Helper to convert HH:MM 24-hour format to minutes since midnight."""
    h, m = map(int, time_str.split(":"))
    return h * 60 + m


def format_minutes_to_time(minutes: int) -> str:
    """Helper to convert minutes since midnight to HH:MM 24-hour format."""
    h = (minutes // 60) % 24
    m = minutes % 60
    return f"{h:02d}:{m:02d}"


class ChargingScheduler:
    """
    Core scheduling engine executing a discrete minute-by-minute chronological simulation
    over the bus fleet and charging stations defined in an EV scheduler Scenario.
    """

    def __init__(self, scenario: Scenario):
        self.scenario = scenario
        
        # Build operator fleet helper mapping for quick lookups
        self.fleet_map: Dict[str, Bus] = {bus.id: bus for bus in scenario.fleet}
        
        # Build station indexing
        self.stations_map = {station.name: station for station in scenario.stations}
        self.endpoints = {station.name for station in scenario.stations if station.is_endpoint}
        self.active_stations = {station.name for station in scenario.stations if not station.is_endpoint}
        
        # Build bidirectional distance map for segment distance lookup
        self.distance_map: Dict[Tuple[str, str], float] = {}
        for seg in scenario.route_topology:
            self.distance_map[(seg.from_stop, seg.to_stop)] = seg.distance_km
            self.distance_map[(seg.to_stop, seg.from_stop)] = seg.distance_km

        # Build clean sequential forward route
        self.forward_route = self._get_route_sequence()

        # Initialize simulation states
        self.bus_states: Dict[str, Dict[str, Any]] = {}
        self.station_queues: Dict[str, List[str]] = {
            station.name: [] for station in scenario.stations if not station.is_endpoint
        }
        self.station_chargers: Dict[str, str] = {
            station.name: None for station in scenario.stations if not station.is_endpoint
        }
        
        # Track the last bus operator that charged at each station to ensure fairness/alternating behavior
        self.station_last_operator: Dict[str, str] = {
            station.name: None for station in scenario.stations if not station.is_endpoint
        }

        # Initialize global clock
        self.current_time = 0
        
        # Output structures
        self.per_bus_timeline: Dict[str, List[Dict[str, Any]]] = {bus.id: [] for bus in scenario.fleet}
        self.per_station_log: Dict[str, List[Dict[str, Any]]] = {
            station.name: [] for station in scenario.stations if not station.is_endpoint
        }

    def _get_route_sequence(self) -> List[str]:
        """
        Dynamically trace the linear route stop sequence from topological segments,
        guaranteeing the python engine has no hardcoded station sequence references.
        """
        start_nodes = [seg.from_stop for seg in self.scenario.route_topology]
        end_nodes = [seg.to_stop for seg in self.scenario.route_topology]
        
        # The origin is a start node that never serves as an end node
        origins = list(set(start_nodes) - set(end_nodes))
        if not origins:
            raise ValueError("No start endpoint found in route segments.")
            
        sequence = [origins[0]]
        segment_map = {seg.from_stop: seg for seg in self.scenario.route_topology}
        
        while sequence[-1] in segment_map:
            next_stop = segment_map[sequence[-1]].to_stop
            sequence.append(next_stop)
            
        return sequence

    def _get_distance_to_next_stop(self, bus: Bus, current_station: str) -> float:
        """Helper to get segment distance to the next consecutive stop."""
        route_seq = self.forward_route if bus.direction == "Bengaluru->Kochi" else list(reversed(self.forward_route))
        idx = route_seq.index(current_station)
        if idx + 1 < len(route_seq):
            return self.distance_map[(current_station, route_seq[idx + 1])]
        return 0.0

    def _get_distance_to_stop_after_next(self, bus: Bus, current_station: str) -> float:
        """Helper to get segment distance to the stop after next."""
        route_seq = self.forward_route if bus.direction == "Bengaluru->Kochi" else list(reversed(self.forward_route))
        idx = route_seq.index(current_station)
        if idx + 2 < len(route_seq):
            next_stop = route_seq[idx + 1]
            after_next_stop = route_seq[idx + 2]
            return self.distance_map[(next_stop, after_next_stop)]
        return 0.0

    def _get_next_station_name(self, bus: Bus, current_station: str) -> str:
        """Helper to fetch next station name in bus's direction."""
        route_seq = self.forward_route if bus.direction == "Bengaluru->Kochi" else list(reversed(self.forward_route))
        idx = route_seq.index(current_station)
        if idx + 1 < len(route_seq):
            return route_seq[idx + 1]
        return None

    def _get_remaining_route(self, bus: Bus) -> List[str]:
        """Gets all stops remaining on a bus's journey including its current stop."""
        state = self.bus_states[bus.id]
        route_seq = self.forward_route if bus.direction == "Bengaluru->Kochi" else list(reversed(self.forward_route))
        return route_seq[state["current_stop_index"]:]

    def _check_range_validity(self, bus: Bus, current_station: str) -> bool:
        """
        Enforce Hard Range Check:
        Returns True if the bus MUST charge at the current station
        because it cannot safely reach the next stop with its current battery level.
        """
        dist_to_next = self._get_distance_to_next_stop(bus, current_station)
        current_battery = self.bus_states[bus.id]["battery_km"]
        
        # If battery is less than the distance to the next stop, it is forced to charge here
        return current_battery < dist_to_next

    def calculate_station_score(self, bus: Bus, station_name: str, current_time: int) -> float:
        """
        ========================================================================
        Decision Scoring Engine
        ========================================================================
        Determines whether a bus should optionally charge at a station even if
        it has sufficient range to bypass.
        
        Uses scenario-defined weights for prioritization:
        - weight_individual: penalizes long queue waiting at the current station.
        - weight_operator: prevents operator fleet clustering at a station.
        - weight_overall: balances queue loads by comparing current vs. next station queues.
        
        Returns a priority score; positive indicates optional charging is recommended.
        ========================================================================
        """
        dist_to_next = self._get_distance_to_next_stop(bus, station_name)
        dist_after_next = self._get_distance_to_stop_after_next(bus, station_name)
        current_battery = self.bus_states[bus.id]["battery_km"]
        
        # If it can reach the next stop, but CANNOT reach the stop after next,
        # it is highly constrained (it must charge either at this station or the next).
        can_reach_after_next = current_battery >= (dist_to_next + dist_after_next)

        # 1. Individual wait time factor (Minimize delay for this bus)
        current_queue = self.station_queues[station_name]
        current_queue_len = len(current_queue)
        charge_dur = self.scenario.physical_constants.charging_duration_minutes
        
        # Estimated wait time if it queues now
        current_wait_estimate = current_queue_len * charge_dur
        individual_term = -current_wait_estimate * self.scenario.weights.weight_individual

        # 2. Operator clustering factor (smooth operator fleet flow)
        # Penalizes joining a queue already populated by the same operator's buses
        same_operator_queued = sum(
            1 for b_id in current_queue if self.fleet_map[b_id].operator == bus.operator
        )
        operator_term = -same_operator_queued * 15.0 * self.scenario.weights.weight_operator

        # 3. Overall network congestion balance (Minimize overall delays)
        next_station = self._get_next_station_name(bus, station_name)
        overall_term = 0.0
        
        if next_station and next_station not in self.endpoints:
            next_queue_len = len(self.station_queues[next_station])
            next_wait_estimate = next_queue_len * charge_dur
            
            # Load-balancing factor: If next station is much more congested than current,
            # we should charge now to balance the overall load.
            congestion_diff = next_wait_estimate - current_wait_estimate
            overall_term = congestion_diff * self.scenario.weights.weight_overall

        # Sum of weights
        score = individual_term + operator_term + overall_term

        # If it cannot reach the stop after next, options are limited. It MUST charge either
        # here or at the next station. Boost score if charging here is strategically better.
        if not can_reach_after_next:
            score += 30.0  # Constraint urgency incentive
            
        return score

    def _resolve_queue_contention(self, station_name: str, queue_bus_ids: List[str]) -> str:
        """
        ========================================================================
        Queue Contention Resolution Engine
        ========================================================================
        Resolves charger contention using the scenario weights:
        - Battery Urgency: Urges lower battery buses first.
        - weight_individual: Prioritizes the bus that has been waiting the longest.
        - weight_operator: alternancy incentive to avoid starvation across operators.
        - weight_overall: Prioritizes buses with more remaining route to optimize network throughput.
        ========================================================================
        """
        if not queue_bus_ids:
            return None

        def calculate_priority_score(bus_id: str) -> float:
            bus = self.fleet_map[bus_id]
            state = self.bus_states[bus_id]
            
            # Base Urgency: Lower battery relative to full capacity gets priority
            max_range = self.scenario.physical_constants.battery_max_range_km
            battery_depletion = max_range - state["battery_km"]
            urgency = (battery_depletion / max_range) * 50.0
            
            # Individual delay: Prioritize longest-waiting bus in current queue
            wait_time = self.current_time - state["queue_entry_time"]
            individual_term = wait_time * 1.5 * self.scenario.weights.weight_individual
            
            # Operator alternation: Give a minor boost if the operator is different
            # from the last bus that successfully charged at this station (promotes fairness)
            last_operator = self.station_last_operator.get(station_name)
            operator_term = 0.0
            if last_operator and last_operator != bus.operator:
                operator_term = 15.0 * self.scenario.weights.weight_operator
                
            # Overall system progress: Prioritize buses with more segments left to traverse
            # to clear traffic from bottlenecks sooner.
            segments_left = len(self._get_remaining_route(bus))
            overall_term = segments_left * 5.0 * self.scenario.weights.weight_overall
            
            return urgency + individual_term + operator_term + overall_term

        # Return the bus ID with the maximum calculated priority score
        return max(queue_bus_ids, key=calculate_priority_score)

    def _initialize_bus_states(self):
        """Prepares state tables for each bus before starting simulation."""
        for bus in self.scenario.fleet:
            dept_min = parse_time_to_minutes(bus.departure_time)
            route_seq = self.forward_route if bus.direction == "Bengaluru->Kochi" else list(reversed(self.forward_route))
            
            self.bus_states[bus.id] = {
                "bus_id": bus.id,
                "status": "NOT_STARTED",
                "current_stop_index": 0,
                "battery_km": self.scenario.physical_constants.battery_max_range_km,
                "departure_minutes": dept_min,
                "remaining_travel_minutes": 0,
                "remaining_charge_minutes": 0,
                "queue_entry_time": None,
                "charge_start_time": None,
                "arrival_time_at_current_stop": None,
                "route_sequence": route_seq,
                "visited_timeline": []  # Tracks arrivals, wait periods, and departures
            }

    def run(self) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, List[Dict[str, Any]]]]:
        """
        Executes the chronological minute-by-minute discrete event scheduler simulation.
        Continues until all buses successfully reach their destination terminals.
        """
        # Initialize starting states
        self._initialize_bus_states()
        
        # Calculate simulation start time (earliest departure)
        all_departures = [state["departure_minutes"] for state in self.bus_states.values()]
        self.current_time = min(all_departures)
        
        # Safety guard to prevent infinite loops
        max_limit = 5000
        
        while self.current_time < max_limit:
            # Check if all buses arrived at their final destinations
            all_arrived = True
            for bus_id, state in self.bus_states.items():
                if state["status"] != "ARRIVED":
                    all_arrived = False
                    break
            
            if all_arrived:
                break
                
            # ------------------------------------------------------------------
            # Step 1: Update Traveling Buses
            # ------------------------------------------------------------------
            for bus_id, state in self.bus_states.items():
                if state["status"] == "TRAVELING":
                    state["remaining_travel_minutes"] -= 1
                    
                    if state["remaining_travel_minutes"] == 0:
                        # Bus arrived at the next stop!
                        state["current_stop_index"] += 1
                        current_stop = state["route_sequence"][state["current_stop_index"]]
                        
                        # Deduct battery consumed
                        prev_stop = state["route_sequence"][state["current_stop_index"] - 1]
                        dist_traveled = self.distance_map[(prev_stop, current_stop)]
                        state["battery_km"] -= dist_traveled
                        
                        state["arrival_time_at_current_stop"] = self.current_time
                        
                        # Check if final depot
                        if current_stop in self.endpoints:
                            state["status"] = "ARRIVED"
                            # Log arrival in per-bus timeline
                            # Fully recharge bus at endpoint as per requirements
                            state["battery_km"] = self.scenario.physical_constants.battery_max_range_km
                        else:
                            # Arrived at scheduling station
                            bus = self.fleet_map[bus_id]
                            must_charge = self._check_range_validity(bus, current_stop)
                            
                            # Scoring decision check if not mandatory
                            should_charge = False
                            if not must_charge:
                                score = self.calculate_station_score(bus, current_stop, self.current_time)
                                should_charge = score > 0
                                
                            if must_charge or should_charge:
                                # Queue up for charging
                                state["status"] = "QUEUED"
                                state["queue_entry_time"] = self.current_time
                                self.station_queues[current_stop].append(bus_id)
                            else:
                                # Bypass immediately
                                state["status"] = "TRAVELING"
                                next_stop = self._get_next_station_name(bus, current_stop)
                                dist_to_next = self.distance_map[(current_stop, next_stop)]
                                velocity = self.scenario.physical_constants.bus_velocity_km_h
                                state["remaining_travel_minutes"] = int(dist_to_next * 60 / velocity)
                                
                                # Log bypass timeline event
                                self.per_bus_timeline[bus_id].append({
                                    "station": current_stop,
                                    "arrival_time": format_minutes_to_time(self.current_time),
                                    "wait_duration_minutes": 0,
                                    "charge_start_time": "N/A",
                                    "charge_duration_minutes": 0,
                                    "departure_time": format_minutes_to_time(self.current_time)
                                })

            # ------------------------------------------------------------------
            # Step 2: Update Charging Buses
            # ------------------------------------------------------------------
            for station_name in self.active_stations:
                charging_bus_id = self.station_chargers[station_name]
                if charging_bus_id:
                    state = self.bus_states[charging_bus_id]
                    state["remaining_charge_minutes"] -= 1
                    
                    if state["remaining_charge_minutes"] == 0:
                        # Charging complete!
                        state["battery_km"] = self.scenario.physical_constants.battery_max_range_km
                        
                        bus = self.fleet_map[charging_bus_id]
                        next_stop = self._get_next_station_name(bus, station_name)
                        dist_to_next = self.distance_map[(station_name, next_stop)]
                        velocity = self.scenario.physical_constants.bus_velocity_km_h
                        
                        # Transition to traveling
                        state["status"] = "TRAVELING"
                        state["remaining_travel_minutes"] = int(dist_to_next * 60 / velocity)
                        
                        # Free the charger and log last operator
                        self.station_chargers[station_name] = None
                        self.station_last_operator[station_name] = bus.operator
                        
                        # Log timeline event
                        wait_dur = state["charge_start_time"] - state["arrival_time_at_current_stop"]
                        self.per_bus_timeline[charging_bus_id].append({
                            "station": station_name,
                            "arrival_time": format_minutes_to_time(state["arrival_time_at_current_stop"]),
                            "wait_duration_minutes": wait_dur,
                            "charge_start_time": format_minutes_to_time(state["charge_start_time"]),
                            "charge_duration_minutes": int(self.scenario.physical_constants.charging_duration_minutes),
                            "departure_time": format_minutes_to_time(self.current_time)
                        })
                        
                        # Log station chronological charging sequence
                        self.per_station_log[station_name].append({
                            "bus_id": charging_bus_id,
                            "operator": bus.operator,
                            "charge_start_time": format_minutes_to_time(state["charge_start_time"]),
                            "charge_end_time": format_minutes_to_time(self.current_time),
                            "wait_duration_minutes": wait_dur
                        })

            # ------------------------------------------------------------------
            # Step 3: Assign Queued Buses to Free Chargers
            # ------------------------------------------------------------------
            for station_name in self.active_stations:
                if self.station_chargers[station_name] is None:
                    queue = self.station_queues[station_name]
                    if queue:
                        # Contention resolution!
                        winner_id = self._resolve_queue_contention(station_name, queue)
                        
                        # Allocate charger
                        queue.remove(winner_id)
                        self.station_chargers[station_name] = winner_id
                        
                        # Update winner state
                        w_state = self.bus_states[winner_id]
                        w_state["status"] = "CHARGING"
                        w_state["charge_start_time"] = self.current_time
                        w_state["remaining_charge_minutes"] = int(
                            self.scenario.physical_constants.charging_duration_minutes
                        )

            # ------------------------------------------------------------------
            # Step 4: Launch Starting Departures
            # ------------------------------------------------------------------
            for bus_id, state in self.bus_states.items():
                if state["status"] == "NOT_STARTED":
                    if self.current_time == state["departure_minutes"]:
                        # Depart initial depot!
                        bus = self.fleet_map[bus_id]
                        state["status"] = "TRAVELING"
                        
                        current_depot = state["route_sequence"][0]
                        next_stop = state["route_sequence"][1]
                        dist_to_next = self.distance_map[(current_depot, next_stop)]
                        velocity = self.scenario.physical_constants.bus_velocity_km_h
                        
                        state["remaining_travel_minutes"] = int(dist_to_next * 60 / velocity)
                        state["arrival_time_at_current_stop"] = self.current_time

            # Increment global clock
            self.current_time += 1
            
        return self.per_bus_timeline, self.per_station_log
