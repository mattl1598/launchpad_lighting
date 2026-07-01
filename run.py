"""
Launchpad X — 8-channel RGB Light Controller
=============================================
Layout (Programmer Mode, 8x8 grid):

Row 8 (notes 81–88): Light indicators — show the current colour of each light
Row 7 (notes 71–78): Colour selector — Red
Row 6 (notes 61–68): Colour selector — Green
Row 5 (notes 51–58): Colour selector — Blue
Row 4 (notes 41–48): Colour selector — Yellow
Row 3 (notes 31–38): Colour selector — Cyan
Row 2 (notes 21–28): Colour selector — Magenta
Row 1 (notes 11–18): Global controls
• Pad 1 (note 11): Set ALL lights to White
• Pads 2–7 (notes 12–17): Set ALL lights to that pad's colour
• Pad 8 (note 18): Clear ALL lights (off)

Controls:
• Press a colour-row pad       → set that column's light to that row's colour
• Press a top-row pad          → turn that individual light OFF
• Press a bottom-row pad 1       → set all lights to White
• Press bottom row pads 2–7   → set all lights to that colour
• Press bottom row pad 8       → turn all lights off

References:
Launchpad X Programmer's Reference Manual
https://fael-downloads-prod.focusrite.com/customer/prod/s3fs-public/downloads/
Launchpad%20X%20-%20Programmers%20Reference%20Manual.pdf
"""

import time
import mido
import threading

from config import *

# Flat lookup: note number → (column_index, colour) for colour-row pads
NOTE_TO_COLOUR: dict[int, tuple[int, tuple[int, int, int]]] = {}
for notes, colour, _ in COLOUR_ROWS:
	for col, note in enumerate(notes):
		NOTE_TO_COLOUR[note] = (col, colour)

# Options state tracking
options_enabled: dict[int, bool] = {pad_idx: False for pad_idx in OPTIONS}

# Auto-fade state per light channel
fade_state: list[dict | None] = [None] * NUM_LIGHTS  # Per-channel fade info or None if not fading


# ─── Port discovery ────────────────────────────────────────────────────────────


def find_launchpad_ports():
	in_names = mido.get_input_names()
	out_names = mido.get_output_names()

	print("Available MIDI inputs :", in_names)
	print("Available MIDI outputs:", out_names)

	midi_in = next(
		(n for n in in_names if MIDI2_PORT_KEYWORD in n),
		next((n for n in in_names if DAW_PORT_KEYWORD in n), None)
	)
	daw_out = next(
		(n for n in out_names if DAW_PORT_KEYWORD in n and MIDIOUT2_PORT_KEYWORD not in n),
		next((n for n in out_names if DAW_PORT_KEYWORD in n), None)
	)

	if not midi_in:
		raise RuntimeError(f"No Launchpad X input found.\nAvailable: {in_names}")
	if not daw_out:
		raise RuntimeError(f"No Launchpad X output found.\nAvailable: {out_names}")

	return daw_out, midi_in


# ─── SysEx helpers ────────────────────────────────────────────────────────────

def enter_programmer_mode(outport):
	outport.send(mido.Message("sysex", data=SYSEX_STANDALONE_PROGRAMMER))
	print("✓ Entered Programmer Mode")


def set_led_rgb(outport, led_index, r, g, b):
	data = SYSEX_HEADER + [LED_LIGHTING_CMD, 0x03, led_index, r, g, b]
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


def update_fades():
	"""Background thread to continuously update fading lights."""
	while True:
		time.sleep(AUTO_FADE_UPDATE_INTERVAL_MS / 1000.0)

		current_time = time.time() * 1000

		for column in range(NUM_LIGHTS):
			state = fade_state[column]
			if state is None:
				continue

			elapsed = current_time - state['start_time']

			if elapsed >= state['duration']:
				# Fade complete — turn off and clear state
				set_led_rgb(state['outport'], INDICATOR_ROW[column], 0, 0, 0)
				fade_state[column] = None
				debug(f"🌙 Light {column + 1}: fade complete")
			else:
				# Calculate remaining brightness (linear fade to black)
				remaining_ratio = max(0.0, (state['duration'] - elapsed) / state['duration'])
				r = int(state['r'] * remaining_ratio)
				g = int(state['g'] * remaining_ratio)
				b = int(state['b'] * remaining_ratio)

				set_led_rgb(state['outport'], INDICATOR_ROW[column], r, g, b)


def fade_thread_func():
	"""Thread function for auto-fade updates."""
	update_fades()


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


def draw_ui(outport, light_states):
	"""Repaint the entire UI:
	- Row 8: each pad shows the current colour of that light
	- Rows 7–2: each row lit uniformly in its own colour
	- Row 1: global controls — White, 6 colours, Off
	- Control pads (right side): indicator lights show enabled/disabled state
	"""
	# Indicator row
	for column, rgb in enumerate(light_states):
		set_led_rgb(outport, INDICATOR_ROW[col], *rgb)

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

	set_bpm_flash(outport, 99)


def clear_all_leds(outport):
	for note in range(11, 99):
		set_led_rgb(outport, note, 0, 0, 0)
	# Also clear control pads
	for pad_idx in range(4):
		set_control_pad_rgb(outport, pad_idx, 0, 0, 0)

	set_control_pad_rgb(outport, 99, 0, 0, 0)


def debug(msg):
	if DEBUG:
		print(msg)


# ─── Main loop ─────────────────────────────────────────────────────────────────

def main():
	daw_out_name, midi_in_name = find_launchpad_ports()
	print(f"\nDAW  output (SysEx/LEDs): {daw_out_name}")
	print(f"MIDI input  (buttons)  : {midi_in_name}\n")

	light_states = [COLOUR_OFF] * NUM_LIGHTS

	with (
		mido.open_input(midi_in_name) as midi_inport,
		mido.open_output(daw_out_name) as daw_outport,
	):
		enter_programmer_mode(daw_outport)
		time.sleep(0.2)
		draw_ui(daw_outport, light_states)

		print("── Launchpad X RGB Light Controller ──")
		print("Colour rows (2–7): press a pad to set that column's light.")
		print("Top row: press a pad to turn that light off.")
		print("Bottom row — 1: all White  |  2–7: all <colour>  |  8: all Off")
		print("\nOptions (right-side control pads, top to bottom):")
		for pad_idx, label in OPTIONS.items():
			print(f"  • Pad {pad_idx + 1}: Toggle {label}")
		print("Press Ctrl+C to quit.\n")

		# Start auto-fade background thread
		fade_thread = threading.Thread(target=fade_thread_func, daemon=True)
		fade_thread.start()

		try:
			debug("🔍 DEBUG MODE: Press any button to see its MIDI message details\n")

			for msg in midi_inport:
				# Print EVERY single message without filtering first

				if DEBUG:
					print(f"▶ RAW MESSAGE: type={msg.type}, full_msg={msg}")

					if hasattr(msg, 'note'):
						print(f"   → Has note attribute: {msg.note}")
					if hasattr(msg, 'control'):
						print(f"   → Has control attribute: {msg.control}")
					if hasattr(msg, 'value'):
						print(f"   → Has value attribute: {msg.value}")

				# Now process based on type
				if msg.type == "note_on" and msg.velocity > 0:
					note = msg.note
					debug(f"▶ NOTE_ON: note={note}, velocity={msg.velocity}")

					# ── Top row: turn individual light off ───────────────────────
					if note in INDICATOR_ROW:
						column = INDICATOR_ROW.index(note)
						light_states[column] = COLOUR_OFF
						set_led_rgb(daw_outport, INDICATOR_ROW[column], *COLOUR_OFF)
						print(f"  ★ Light {column + 1}: OFF")

					# ── Colour rows: set individual light ────────────────────────
					elif note in NOTE_TO_COLOUR.keys():
						column, rgb = NOTE_TO_COLOUR[note]
						light_states[column] = rgb
						set_light_with_fade(daw_outport, column, rgb)  # Start auto-fade for this light
						label = next(lbl for n, _, lbl in COLOUR_ROWS if note in n)
						print(f"  ★ Light {column + 1}: {label}")

					# ── Bottom row: global controls ──────────────────────────────
					elif note in BOTTOM_ROW_ACTIONS:
						rgb, label = BOTTOM_ROW_ACTIONS[note]
						light_states = [rgb] * NUM_LIGHTS
						for column in range(NUM_LIGHTS):
							set_light_with_fade(daw_outport, column, rgb)  # Start auto-fade for all lights
						print(f"  ★ All lights: {label}")

				elif msg.type == "control_change":
					cc_value = msg.control
					debug(f"▶ CONTROL_CHANGE: control={cc_value}, value={msg.value}")

					# ── Options' interface (CC values 89, 79, 69, 59) ────────────────
					if cc_value in OPTIONS and msg.value > 0:
						options_enabled[cc_value] = not options_enabled[cc_value]
						state = "ENABLED" if options_enabled[cc_value] else "DISABLED"

						# Set indicator LED colour based on enabled/disabled state
						if options_enabled[cc_value]:
							set_led_rgb(daw_outport, cc_value, *OPTION_INDICATOR_COLOUR)
						else:
							set_led_rgb(daw_outport, cc_value, *OPTION_DISABLED_COLOUR)

						print(f"  ⚙ {OPTIONS[cc_value]}: {state}")

				elif msg.type == "sysex":
					debug(f"▶ SYSEX: data={[hex(b) for b in msg.data]}")

				else:
					debug(f"▶ OTHER MESSAGE TYPE: {msg.type}")

		except KeyboardInterrupt:
			print("\nShutting down…")
			clear_all_leds(daw_outport)


if __name__ == "__main__":
	main()
