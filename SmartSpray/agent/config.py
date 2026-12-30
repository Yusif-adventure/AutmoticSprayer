"""Settings for the SmartSpray tools (Milestone 8). Change the values here."""

# --- Weather ---
# Used when get_weather is called without a location, e.g. "Paris, France".
DEFAULT_LOCATION = ""

# --- Spray calculation ---
# EXAMPLE VALUES, for the simulator only. Replace them with the dose on your
# product label and the measured flow of your nozzle, then set
# USING_EXAMPLE_VALUES to False.
USING_EXAMPLE_VALUES = True
DOSE_ML_PER_M3 = 0.5        # product needed per cubic metre of room
FLOW_RATE_ML_PER_S = 1.0    # what the nozzle sprays per second
CEILING_HEIGHT_M = 2.7

# --- Safety limits (enforced in code, the agent cannot override them) ---
MAX_SPRAY_SECONDS = 60.0
ALARM_LEAD_SECONDS = 10.0       # time to leave between the alarm and spraying
ALARM_VALID_SECONDS = 300.0     # after this long a new alarm is needed
WATCH_INTERVAL_SECONDS = 0.2    # how often the room is checked while spraying
