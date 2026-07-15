import threading

from config import *

# Global shutdown event for graceful thread termination
shutdown_event = threading.Event()

# Flat lookup: note number → (column_index, colour) for colour-row pads
NOTE_TO_COLOUR: dict[int, tuple[int, tuple[int, int, int]]] = {}

SYNC_COLOURS = []

# Options state tracking
options_enabled: dict[int, bool] = {pad_idx: False for pad_idx in OPTIONS}

# Auto-fade state per light channel
fade_state: list[dict | None] = [None] * NUM_LIGHTS  # Per-channel fade info or None if not fading

# Shared reference to the audio volume MIDI output port (set by audio_volume_thread_func)
audio_volume_outport = None


def rebuild_colour_lookup():
	"""Rebuild colour lookup tables after COLOUR_ROWS changes."""
	NOTE_TO_COLOUR.clear()

	for notes, colour, _ in COLOUR_ROWS:
		for col, note in enumerate(notes):
			NOTE_TO_COLOUR[note] = (col, colour)

	SYNC_COLOURS.clear()
	SYNC_COLOURS.extend([
		COLOUR_WHITE,
		*(colour for _, colour, _ in COLOUR_ROWS),
	])


def debug(msg):
	if DEBUG:
		print(msg)
