import random

import mido
import time
import numpy as np

from config import *
from globals import *
from dmx_output import output_light_states_to_dmx
# from run import fade_state, shutdown_event, debug, output_light_states_to_dmx, rebuild_colour_lookup


def enter_programmer_mode(outport):
	outport.send(mido.Message("sysex", data=SYSEX_STANDALONE_PROGRAMMER))
	print("✓ Entered Programmer Mode")


def set_led_rgb(outport, led_index, r, g, b):
	data = SYSEX_HEADER + [LED_LIGHTING_CMD, 0x03, led_index, r, g, b]
	outport.send(mido.Message("sysex", data=data))


def set_control_pad_rgb(outport, pad_index, r, g, b):
	"""Set the RGB colour of a control pad (right-side buttons below encoders)."""
	data = SYSEX_HEADER + [LED_LIGHTING_CMD, CONTROL_PAD_LIGHTING_CMD, pad_index, r, g, b]
	outport.send(mido.Message("sysex", data=data))


def set_bpm_flash(outport, key):
	"""Flash the LEDs at the given BPM."""
	data = SYSEX_HEADER + [
		LED_LIGHTING_CMD,  # Command byte
		0x01,  # Lighting type: Flashing
		key,  # LED index
		0x00,  # Colour B (off) - RGB values
		0x03  # Colour A (white) - RGB values
	]
	outport.send(mido.Message("sysex", data=data))


def start_fade(outport, col: int, target_colour: tuple[int, int, int]):
	"""Start an auto-fade for a light channel from its current colour to black."""
	if not options_enabled.get(89, False):  # Auto-Fade disabled (CC 89)
		return

	r, g, b = target_colour
	fade_state[col] = {
		'r': r, 'g': g, 'b': b,
		'start_time': time.time() * 1000,  # milliseconds
		'duration': AUTO_FADE_DURATION_MS,
		'outport': outport,
		'col': col,
	}


def set_light_with_fade(outport, column: int, rgb: tuple[int, int, int]):
	"""Set a light to a colour. If auto-fade is enabled, also start fading it."""
	r, g, b = rgb

	if options_enabled.get(89, False):  # Auto-Fade enabled (CC 89)
		start_fade(outport, column, rgb)
	else:
		# Just set the light directly without fade
		set_led_rgb(outport, INDICATOR_ROW[column], r, g, b)


def update_fades(dmx_out, light_states):
	"""Background thread to continuously update fading lights."""
	while not shutdown_event.is_set():
		time.sleep(AUTO_FADE_UPDATE_INTERVAL_MS / 1000.0)

		current_time = time.time() * 1000
		dmx_needs_update = False

		for column in range(NUM_LIGHTS):
			state = fade_state[column]
			if state is None:
				continue

			elapsed = current_time - state['start_time']

			if elapsed >= state['duration']:
				# Fade complete — turn off and clear state
				r, g, b = COLOUR_OFF
				set_led_rgb(state['outport'], INDICATOR_ROW[column], r, g, b)
				light_states[column] = (r, g, b)
				fade_state[column] = None
				dmx_needs_update = True
				debug(f"🌙 Light {column + 1}: fade complete")
			else:
				# Calculate remaining brightness (linear fade to black)
				remaining_ratio = max(0.0, (state['duration'] - elapsed) / state['duration'])
				r = min(127, int(state['r'] * remaining_ratio))
				g = min(127, int(state['g'] * remaining_ratio))
				b = min(127, int(state['b'] * remaining_ratio))

				set_led_rgb(state['outport'], INDICATOR_ROW[column], r, g, b)
				light_states[column] = (r, g, b)
				dmx_needs_update = True

		if dmx_needs_update:
			output_light_states_to_dmx(dmx_out, light_states)


def draw_ui(outport, light_states, current_mode_state: str = "no_change"):
	"""Repaint the entire UI:
	- Row 8: each pad shows the current colour of that light
	- Rows 7–2: each row lit uniformly in its own colour
	- Row 1: global controls — White, 6 colours, Off
	- Control pads (right side): indicator lights show enabled/disabled state
	"""
	# Indicator row
	for column, rgb in enumerate(light_states):
		set_led_rgb(outport, INDICATOR_ROW[column], *rgb)

	# Colour selector rows
	for notes, rgb, _ in COLOUR_ROWS:
		for note in notes:
			set_led_rgb(outport, note, *rgb)

	# Bottom global control row
	for note, (rgb, _) in BOTTOM_ROW_ACTIONS.items():
		set_led_rgb(outport, note, *rgb)

	# Options interface — control pad brightness indicates state
	for pad_idx, enabled in options_enabled.items():
		rgb = OPTION_INDICATOR_COLOUR if enabled else OPTION_DISABLED_COLOUR
		set_control_pad_rgb(outport, pad_idx, *rgb)

	if current_mode_state != "no_change":
		# Mode indicator
		set_led_rgb(outport, 98, *MODE_COLOURS[current_mode_state])


# set_bpm_flash(outport, 99)


def clear_all_leds(outport):
	for note in range(11, 99):
		set_led_rgb(outport, note, 0, 0, 0)
	# Also clear control pads
	for pad_idx in range(4):
		set_control_pad_rgb(outport, pad_idx, 0, 0, 0)

	set_control_pad_rgb(outport, 99, 0, 0, 0)


def scale_palette_for_launchpad(palette: np.ndarray) -> list[tuple[int, int, int]]:
	"""Scale a 6-colour RGB palette from 0–255 values down to Launchpad 0–127 values."""
	palette = np.asarray(palette)

	if palette.shape != (6, 3):
		raise ValueError(f"Palette must be a NumPy array with shape (6, 3), got {palette.shape}")

	scaled_palette = np.clip(palette, 0, 255)
	scaled_palette = np.rint((scaled_palette / 255) * 127).astype(int)

	return [tuple(map(int, colour)) for colour in scaled_palette]


def set_colour_palette(palette: np.ndarray, outport=None, light_states=None):
	"""Replace the 6-colour palette using a NumPy RGB array.

	Expected input:
		np.array([
			[255, 0, 0],
			[0, 255, 0],
			[0, 0, 255],
			[255, 255, 0],
			[0, 255, 255],
			[255, 0, 255],
		])

	Input colours are 0–255 RGB and are scaled to Launchpad's 0–127 RGB range.
	If outport is provided, the Launchpad UI is redrawn immediately.
	"""
	scaled_palette = scale_palette_for_launchpad(palette)

	for row_index, rgb in enumerate(scaled_palette):
		notes, _, label = COLOUR_ROWS[row_index]
		COLOUR_ROWS[row_index] = (notes, rgb, label)

	for note, (_, label) in BOTTOM_ROW_ACTIONS.items():
		if note in range(12, 18):
			BOTTOM_ROW_ACTIONS[note] = (scaled_palette[note - 12], label)

	rebuild_colour_lookup()

	if outport is not None and light_states is not None:
		draw_ui(outport, light_states)


def choose_sync_colour(current_colour: tuple[int, int, int]) -> tuple[int, int, int]:
	"""Pick a random colour for Sync Mode.

	If Auto-Dim is enabled, any configured colour is valid.
	If Auto-Dim is disabled, avoid choosing the light's current colour.
	"""
	if options_enabled.get(89, False):  # Auto-Dim enabled
		return random.choice(SYNC_COLOURS)

	available_colours = [colour for colour in SYNC_COLOURS if colour != current_colour]

	if not available_colours:
		return current_colour

	return random.choice(available_colours)


def start_led_chase(outport, origin_column: int, rgb: tuple[int, int, int]):
	"""Start a chase ripple from origin_column outward in both directions.

	The colour ripples left and right from the triggered light, fading with
	each step via the existing fade system. It does not bounce back.
	"""
	def chase_thread():
		r, g, b = rgb

		# Light the origin column immediately
		set_light_with_fade(outport, origin_column, rgb)

		# Ripple outward step by step
		for step in range(1, CHASE_TRAIL_STEPS + 1):
			time.sleep(CHASE_STEP_DELAY_MS / 1000.0)

			# brightness = CHASE_BRIGHTNESS_FALLOFF ** step
			# dimmed = (min(127, int(r * brightness)), min(127, int(g * brightness)), min(127, int(b * brightness)))

			dimmed = rgb

			left_col  = origin_column - step
			right_col = origin_column + step

			if 0 <= left_col < NUM_LIGHTS:
				set_light_with_fade(outport, left_col, dimmed)
			if 0 <= right_col < NUM_LIGHTS:
				set_light_with_fade(outport, right_col, dimmed)

	t = threading.Thread(target=chase_thread, daemon=True)
	t.start()
