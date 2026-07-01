
DEBUG = False

# ─── Auto-Fade Configuration ──────────────────────────────────────────────────
AUTO_FADE_DURATION_MS = 500  # Total fade duration in milliseconds (1.5s)
AUTO_FADE_UPDATE_INTERVAL_MS = 25  # How often to update fade levels

# ─── Launchpad X MIDI port names (Windows / python-rtmidi) ─────────────────────
DAW_PORT_KEYWORD = "LPX MIDI"
MIDI2_PORT_KEYWORD = "MIDIIN2"
MIDIOUT2_PORT_KEYWORD = "MIDIOUT2"

# ─── Novation SysEx ────────────────────────────────────────────────────────────
SYSEX_HEADER = [0x00, 0x20, 0x29, 0x02, 0x0C]
SYSEX_STANDALONE_PROGRAMMER = SYSEX_HEADER + [0x0E, 0x7F]
LED_LIGHTING_CMD = 0x03

# Control pad lighting (right-side buttons below encoders)
# Command: SYSEX_HEADER + [0x03, 0x04, pad_index, R, G, B]
CONTROL_PAD_LIGHTING_CMD = 0x04

# ─── Grid layout ───────────────────────────────────────────────────────────────
NUM_LIGHTS = 8

# Row 8: light indicators (top row of pads)
INDICATOR_ROW = list(range(81, 89))  # [81, 82, … 88]

# Rows 7–2: colour selector rows (each full row is one colour)
# Each entry: (row_notes, (R, G, B), label)
COLOUR_ROWS = [
	(list(range(71, 79)), (127, 000, 000), "Red"),
	(list(range(61, 69)), (000, 127, 000), "Green"),
	(list(range(51, 59)), (000, 000, 127), "Blue"),
	(list(range(41, 49)), (127, 127, 000), "Yellow"),
	(list(range(31, 39)), (000, 127, 127), "Cyan"),
	(list(range(21, 29)), (127, 000, 127), "Magenta"),
]

COLOUR_WHITE = (127, 127, 127)
COLOUR_OFF = (0, 0, 0)

# Options interface: first 4 control pads on right side (below encoders)
# Using Control Change values: 89, 79, 69, 59
OPTIONS = {
	89: "Auto-Dim",  # CC 89
	79: "Sync Mode",  # CC 79
	69: "Strobe FX",  # CC 69
	59: "Chase Pattern",  # CC 59
}

OPTION_INDICATOR_COLOUR = (127, 127, 127)  # Bright white when enabled
OPTION_DISABLED_COLOUR = (1, 1, 1)  # Dim grey when disabled

# Row 1: global control pads (notes 11–18)
# Each entry: note → (colour, label)
BOTTOM_ROW_ACTIONS: dict[int, tuple[tuple[int, int, int], str]] = {
	11: (COLOUR_WHITE, "White"),
	12: ((127, 0, 0), "Red"),
	13: ((0, 127, 0), "Green"),
	14: ((0, 0, 127), "Blue"),
	15: ((127, 127, 0), "Yellow"),
	16: ((0, 127, 127), "Cyan"),
	17: ((127, 0, 127), "Magenta"),
	18: (COLOUR_OFF, "Off"),
}