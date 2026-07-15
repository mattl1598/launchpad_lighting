
DEBUG = False

SPOTIFY_MODE = False

# ─── DMX Output Configuration ────────────────────────────────────────────────────
DMX_ENABLED = False

# Your FT232R USB UART COM port.
# Check Windows Device Manager or QLC+ to find the actual COM number.
DMX_SERIAL_PORT = "COM5"

# OpenDMX / FT232R raw DMX settings.
DMX_BAUDRATE = 250000
DMX_UNIVERSE_SIZE = 24
DMX_REFRESH_HZ = 40

# Light mapping:
# Light 1 = channels 1,2,3
# Light 2 = channels 4,5,6
# etc.
DMX_START_CHANNEL = 1
DMX_CHANNELS_PER_LIGHT = 3

# Launchpad colours are 0–127, DMX wants 0–255.
DMX_INPUT_MAX = 127

# ─── Auto-Fade Configuration ──────────────────────────────────────────────────
AUTO_FADE_DURATION_MS = 750  # Total fade duration in milliseconds
AUTO_FADE_UPDATE_INTERVAL_MS = 25  # How often to update fade levels

# ─── Launchpad X MIDI port names (Windows / python-rtmidi) ─────────────────────
DAW_PORT_KEYWORD = "LPX MIDI"
MIDI2_PORT_KEYWORD = "MIDIIN2"
MIDIOUT2_PORT_KEYWORD = "MIDIOUT2"

AUDIO_VOLUME_MIDI_OUT_KEYWORD = "LoopBe Internal MIDI"
CLOCK_PORT_KEYWORD = "LoopBe Internal MIDI"

# ─── Novation SysEx ────────────────────────────────────────────────────────────
SYSEX_HEADER = [0x00, 0x20, 0x29, 0x02, 0x0C]
SYSEX_STANDALONE_PROGRAMMER = SYSEX_HEADER + [0x0E, 0x7F]
LED_LIGHTING_CMD = 0x03

# Control pad lighting (right-side buttons below encoders)
# Command: SYSEX_HEADER + [0x03, 0x04, pad_index, R, G, B]
CONTROL_PAD_LIGHTING_CMD = 0x04

# ─── Grid layout ───────────────────────────────────────────────────────────────
NUM_LIGHTS = 8

# ─── Sync Mode Configuration ──────────────────────────────────────────────────
SYNC_CLOCK_TICKS_PER_BEAT = 24  # Standard MIDI clock: 24 pulses per quarter note
SYNC_LIGHTS_PER_BEAT = 3  # Number of random lights to change each beat

# ─── Audio Volume → MIDI Loop Configuration ───────────────────────────────────
AUDIO_VOLUME_TO_MIDI_ENABLED = False

# The virtual MIDI output that Python sends analysed audio volume into.
# For LoopBe, this is usually the same visible port name as the input.

# MIDI CC used to carry audio volume through the virtual loop.
AUDIO_VOLUME_CC = 7          # bass volume / flash detector
AUDIO_OVERALL_VOLUME_CC = 11 # overall volume / sync beat gate

# Audio capture settings.
AUDIO_SAMPLE_RATE = 44100
AUDIO_BLOCK_SIZE = 1024

# Bass-focused analysis.
# Only frequencies at or below this value contribute to the volume CC.
AUDIO_BASS_MAX_FREQUENCY_HZ = 220

# RMS volume mapping.
# Increase AUDIO_VOLUME_GAIN if CC values are too low.
# Decrease it if they are always near 127.
AUDIO_VOLUME_GAIN = 6.0
AUDIO_OVERALL_VOLUME_GAIN = 4.0

# Ignore very small background noise.
AUDIO_NOISE_FLOOR = 0.01
AUDIO_OVERALL_NOISE_FLOOR = 0.01

# Only send volume CC when the value changes enough.
AUDIO_VOLUME_SEND_DELTA = 2

# Sync beat volume gate.
# Normal Sync Mode beat changes are skipped while the overall volume is below this.
# Bass loud-flashes still work independently.
SYNC_BEAT_MIN_OVERALL_VOLUME = 12

# Loud flash detection while Sync Mode is enabled.
# A flash triggers when audio volume rises by this much within the time window.
LOUD_FLASH_VOLUME_JUMP_THRESHOLD = 12
LOUD_FLASH_WINDOW_MS = 120
LOUD_FLASH_COOLDOWN_MS = 500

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
	49: "Loud Flashes",  # CC 49
	19: "Double BPM",  # CC 19
}

OPTION_INDICATOR_COLOUR = (127, 127, 127)  # Bright white when enabled
OPTION_DISABLED_COLOUR = (1, 1, 1)  # Dim grey when disabled

MODE_COLOURS = {
	"live":     (0, 0, 127),    # Blue
	"record":   (127, 0, 0),    # Red
	"playback": (0, 127, 0),    # Green
}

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

CHASE_STEP_DELAY_MS = 60
CHASE_TRAIL_STEPS = 7
CHASE_BRIGHTNESS_FALLOFF = 0.5
