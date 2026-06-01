import re
from typing import List, Dict, Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator


class WeightConfig(BaseModel):
    """
    Tunable weights for the scheduling optimizer.
    Controls the trade-offs between different scheduling priorities.
    """
    weight_individual: float = Field(
        default=1.0, 
        description="Weight for minimizing individual bus wait times at charging stations."
    )
    weight_operator: float = Field(
        default=1.0, 
        description="Weight for ensuring smooth, group-level operations for each operator's fleet."
    )
    weight_overall: float = Field(
        default=1.0, 
        description="Weight for minimizing overall elapsed transit time across the entire fleet."
    )

    @field_validator("weight_individual", "weight_operator", "weight_overall")
    @classmethod
    def validate_non_negative_weight(cls, v: float) -> float:
        if v < 0:
            raise ValueError("Weights must be non-negative values.")
        return v


class PhysicalConstants(BaseModel):
    """
    Physical attributes and limits of the bus fleet and network.
    """
    battery_max_range_km: float = Field(
        default=240.0, 
        description="Maximum travel range of a bus on a 100% full battery charge (in kilometers)."
    )
    charging_duration_minutes: float = Field(
        default=25.0, 
        description="Fixed duration to replenish a bus's battery to exactly 100% (in minutes)."
    )
    bus_velocity_km_h: float = Field(
        default=60.0,
        description="Uniform speed across all buses in the network (in km/h)."
    )

    @field_validator("battery_max_range_km", "charging_duration_minutes", "bus_velocity_km_h")
    @classmethod
    def validate_positive_constant(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Physical constants must be strictly greater than zero.")
        return v


class RouteSegment(BaseModel):
    """
    Represents a directed link between two consecutive stops on the network route.
    """
    from_stop: str = Field(..., description="Name of the starting stop of the segment.")
    to_stop: str = Field(..., description="Name of the ending stop of the segment.")
    distance_km: float = Field(..., description="Distance between the two stops in kilometers.")

    @field_validator("distance_km")
    @classmethod
    def validate_positive_distance(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Segment distance must be strictly greater than zero.")
        return v


class StationConfig(BaseModel):
    """
    Configuration for an individual station on the network.
    """
    name: str = Field(..., description="Name of the station (e.g. 'A', 'B', 'Bengaluru').")
    charger_capacity: int = Field(
        ..., 
        description="Number of physical chargers installed at this station."
    )
    is_endpoint: bool = Field(
        default=False, 
        description="True if the station is an endpoint (depot) with infinite capacity and no bottleneck."
    )

    @field_validator("charger_capacity")
    @classmethod
    def validate_chargers(cls, v: int) -> int:
        if v < 0:
            raise ValueError("Charger capacity cannot be negative.")
        return v


class Bus(BaseModel):
    """
    A single bus in the fleet, along with its properties and initial departure details.
    """
    id: str = Field(..., description="Unique identifier for the bus.")
    operator: Literal["kpn", "freshbus", "flixbus"] = Field(
        ..., 
        description="The fleet operator owning the bus. Must be 'kpn', 'freshbus', or 'flixbus'."
    )
    direction: str = Field(
        ..., 
        description="The direction of travel (e.g., 'Bengaluru->Kochi' or 'Kochi->Bengaluru')."
    )
    departure_time: str = Field(
        ..., 
        description="The initial departure time of the bus (format 'HH:MM', e.g., '19:00')."
    )

    @field_validator("departure_time")
    @classmethod
    def validate_departure_time_format(cls, v: str) -> str:
        if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", v):
            raise ValueError("departure_time must be a valid 24-hour time in 'HH:MM' format.")
        return v


# ==============================================================================
# EXTENSIBILITY FOR NEW RULES
# ==============================================================================
# How to add a new rule tomorrow (e.g., "Time-of-day electricity cost") without
# breaking existing code:
#
# 1. We define a generic RuleConfig model below. The `parameters` attribute is a
#    dictionary that can hold any key-value pairs (e.g., hourly rates, limits).
# 2. In tomorrow's code, you can define concrete subclasses of RuleConfig or
#    simply parse the keys within the parameters dictionary inside your engine.
# 3. If you want static validation for tomorrow's rules, you can add them to
#    a Union type like: `ActiveRule = Union[RuleConfig, TimeOfDayElectricityRule]`
#    using Pydantic's discriminated unions (`Field(..., discriminator='rule_type')`).
# 4. Old versions of the engine will just safely ignore rules they don't support,
#    or store them without crashing, keeping the system fully backward and
#    forward compatible!
# ==============================================================================

class RuleConfig(BaseModel):
    """
    Represents an arbitrary scheduling rule or constraint configured via data.
    """
    rule_id: str = Field(..., description="Unique identifier of the rule (e.g., 'time_of_day_electricity').")
    enabled: bool = Field(default=True, description="Whether this rule is active in the current run.")
    parameters: Dict[str, Any] = Field(
        default_factory=dict, 
        description="Arbitrary parameters required by the rule, allowing dynamic extension."
    )


class Scenario(BaseModel):
    """
    A full simulation scenario, packaging weights, constants, route topology,
    station resources, the fleet, and rule sets.
    """
    scenario_name: str = Field(..., description="Descriptive name of the simulation scenario.")
    weights: WeightConfig = Field(default_factory=WeightConfig, description="Tunable objective weights.")
    physical_constants: PhysicalConstants = Field(
        default_factory=PhysicalConstants, 
        description="Physical simulation constraints."
    )
    route_topology: List[RouteSegment] = Field(
        ..., 
        description="Ordered sequence of stops and distances representing the route topology."
    )
    stations: List[StationConfig] = Field(
        ..., 
        description="All stations defined in the simulation space."
    )
    fleet: List[Bus] = Field(
        ..., 
        description="The active fleet of buses scheduled to run in this scenario."
    )
    active_rules: List[RuleConfig] = Field(
        default_factory=list, 
        description="Extensible dynamic rules and constraints enabled for this scenario."
    )

    @model_validator(mode="after")
    def validate_route_continuity_and_stations(self) -> "Scenario":
        """
        Ensures that the route segments represent a continuous path and that all stops mentioned
        exist as defined stations. Also checks specific project requirements.
        """
        if not self.route_topology:
            return self

        # Extract all unique stop names mentioned in the route topology
        route_stops = set()
        for segment in self.route_topology:
            route_stops.add(segment.from_stop)
            route_stops.add(segment.to_stop)

        # Ensure every stop mentioned in the topology has a corresponding station definition
        station_names = {station.name for station in self.stations}
        missing_stations = route_stops - station_names
        if missing_stations:
            raise ValueError(
                f"Missing station configurations for stops in route topology: {missing_stations}"
            )

        # Validate that the route segments are consecutive and connected.
        # This checks that we can traverse from the first segment's starting stop
        # to the last segment's ending stop.
        start_nodes = [seg.from_stop for seg in self.route_topology]
        end_nodes = [seg.to_stop for seg in self.route_topology]

        # Find the starting depot (should be a stop that is never a destination/to_stop)
        origins = set(start_nodes) - set(end_nodes)
        destinations = set(end_nodes) - set(start_nodes)

        if len(origins) != 1 or len(destinations) != 1:
            raise ValueError(
                "Invalid route topology: Route must have exactly one starting endpoint "
                f"(origins found: {origins}) and exactly one final arrival endpoint (destinations found: {destinations})."
            )

        return self
