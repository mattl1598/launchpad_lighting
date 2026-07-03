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
import random
import math

import numpy as np
import sounddevice as sd
import pywinctl as pwc
from now_playing import get_current_track_palette
from dmx_output import OpenDmxOutput, send_light_states_to_dmx

from config import *

# Flat lookup: note number → (column_index, colour) for colour-row pads
NOTE_TO_COLOUR: dict[int, tuple[int, tuple[int, int, int]]] = {}

SYNC_COLOURS = []

def scale_palette_for_launchpad(palette: np.ndarray) -> list[tuple[int, int, int]]:
	"""Scale a 6-colour RGB palette from 0–255 values down to Launchpad 0–127 values."""
	palette = np.asarray(palette)

	if palette.shape != (6, 3):
		raise ValueError(f"Palette must be a NumPy array with shape (6, 3), got {palette.shape}")

	scaled_palette = np.clip(palette, 0, 255)
	scaled_palette = np.rint((scaled_palette / 255) * 127).astype(int)

	return [tuple(map(int, colour)) for colour in scaled_palette]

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

def set_colour_palette(palette: np.ndarray, outport=None, light_states=None):
	"""Replace the 6-colour palette using a NumPy RGB array.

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

rebuild_colour_lookup()

def scale_palette_for_launchpad(palette: np.ndarray) -> list[tuple[int, int, int]]:
	"""Scale a 6-colour RGB palette from 0–255 values down to Launchpad 0–127 values."""
	palette = np.asarray(palette)

	if palette.shape != (6, 3):
		raise ValueError(f"Palette must be a NumPy array with shape (6, 3), got {palette.shape}")

	scaled_palette = np.clip(palette, 0, 255)
	scaled_palette = np.rint((scaled_palette / 255) * 127).astype(int)

	return [tuple(map(int, colour)) for colour in scaled_palette]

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

rebuild_colour_lookup()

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


def find_clock_port():
	in_names = mido.get_input_names()

	clock_in = next(
		(n for n in in_names if CLOCK_PORT_KEYWORD in n),
		None
	)

	if not clock_in:
		print(f"⚠ No MIDI clock input found matching {CLOCK_PORT_KEYWORD!r}.")
		print("  Sync Mode will toggle, but no external MIDI clock will be received.")
		print(f"  Available MIDI inputs: {in_names}")
		return None

	return clock_in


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


def trigger_full_colour_flash(outport, light_states: list[tuple[int, int, int]]):
	"""Set all 8 lights to one random colour, like pressing a bottom-row colour pad."""
	rgb = random.choice(SYNC_COLOURS)

	for column in range(NUM_LIGHTS):
		light_states[column] = rgb
		set_light_with_fade(outport, column, rgb)

	debug(f"⚡ Loud flash: all lights set to {rgb}")


def should_trigger_loud_flash(
		volume: int,
		last_volume_state: dict[str, float | int | None],
) -> bool:
	"""Detect a large, fast increase in incoming audio volume CC."""
	now_ms = time.time() * 1000
	previous_volume = last_volume_state["volume"]
	previous_time_ms = last_volume_state["time_ms"]
	last_flash_ms = last_volume_state["last_flash_ms"]

	last_volume_state["volume"] = volume
	last_volume_state["time_ms"] = now_ms

	if previous_volume is None or previous_time_ms is None:
		return False

	volume_jump = volume - previous_volume
	time_delta_ms = now_ms - previous_time_ms
	time_since_flash_ms = now_ms - last_flash_ms

	return (
			volume_jump >= LOUD_FLASH_VOLUME_JUMP_THRESHOLD
			and time_delta_ms <= LOUD_FLASH_WINDOW_MS
			and time_since_flash_ms >= LOUD_FLASH_COOLDOWN_MS
	)


def trigger_sync_beat(outport, light_states: list[tuple[int, int, int]]):
	"""Change up to SYNC_LIGHTS_PER_BEAT random lights on each Sync Mode beat."""
	light_count = max(1, min(SYNC_LIGHTS_PER_BEAT, NUM_LIGHTS))
	columns = random.sample(range(NUM_LIGHTS), light_count)

	for column in columns:
		rgb = choose_sync_colour(light_states[column])
		light_states[column] = rgb
		set_light_with_fade(outport, column, rgb)

	debug(f"🎵 Sync beat: changed lights {[column + 1 for column in columns]}")
	
	
def find_audio_volume_midi_out_port():
	out_names = mido.get_output_names()

	audio_volume_out = next(
		(n for n in out_names if AUDIO_VOLUME_MIDI_OUT_KEYWORD in n),
		None
	)

	if not audio_volume_out:
		print(f"⚠ No MIDI output found matching {AUDIO_VOLUME_MIDI_OUT_KEYWORD!r}.")
		print("  Audio loud-flash volume messages will not be sent.")
		print(f"  Available MIDI outputs: {out_names}")
		return None

	return audio_volume_out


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


def update_fades(dmx_out, light_states):
	"""Background thread to continuously update fading lights."""
	while True:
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
				r = int(state['r'] * remaining_ratio)
				g = int(state['g'] * remaining_ratio)
				b = int(state['b'] * remaining_ratio)

				set_led_rgb(state['outport'], INDICATOR_ROW[column], r, g, b)
				light_states[column] = (r, g, b)
				dmx_needs_update = True

		if dmx_needs_update:
			output_light_states_to_dmx(dmx_out, light_states)


def fade_thread_func(dmx_out, light_states):
	"""Thread function for auto-fade updates."""
	update_fades(dmx_out, light_states)


def audio_volume_thread_func(audio_volume_midi_out_name):
	"""Capture bass and overall audio volume, then send them as MIDI CCs into the virtual MIDI loop."""
	last_sent_bass_volume = None
	last_sent_overall_volume = None

	def send_volume_cc(control: int, value: int):
		audio_volume_outport.send(
			mido.Message(
				"control_change",
				control=control,
				value=value,
			)
		)

	def audio_callback(indata, frames, time_info, status):
		nonlocal last_sent_bass_volume, last_sent_overall_volume

		if status:
			debug(f"⚠ Audio input status: {status}")

		# Mix all channels to mono.
		mono_audio = np.mean(indata, axis=1)

		# ── Overall/full-spectrum RMS volume ─────────────────────────────
		overall_level = math.sqrt(float(np.mean(np.square(mono_audio))))

		if overall_level < AUDIO_OVERALL_NOISE_FLOOR:
			overall_volume_cc = 0
		else:
			scaled_overall_volume = min(1.0, overall_level * AUDIO_OVERALL_VOLUME_GAIN)
			overall_volume_cc = int(scaled_overall_volume * 127)

		# ── Bass-only FFT volume ─────────────────────────────────────────
		windowed_audio = mono_audio * np.hanning(len(mono_audio))
		spectrum = np.fft.rfft(windowed_audio)
		frequencies = np.fft.rfftfreq(len(windowed_audio), d=1.0 / AUDIO_SAMPLE_RATE)

		bass_bins = frequencies <= AUDIO_BASS_MAX_FREQUENCY_HZ
		bass_magnitude = np.abs(spectrum[bass_bins])

		if len(bass_magnitude) == 0:
			bass_level = 0.0
		else:
			bass_level = float(np.sqrt(np.mean(np.square(bass_magnitude)))) / len(windowed_audio)

		if bass_level < AUDIO_NOISE_FLOOR:
			bass_volume_cc = 0
		else:
			scaled_bass_volume = min(1.0, bass_level * AUDIO_VOLUME_GAIN)
			bass_volume_cc = int(scaled_bass_volume * 127)

		# Send bass volume CC for loud flash detection.
		if (
			last_sent_bass_volume is None
			or abs(bass_volume_cc - last_sent_bass_volume) >= AUDIO_VOLUME_SEND_DELTA
		):
			send_volume_cc(AUDIO_VOLUME_CC, bass_volume_cc)
			last_sent_bass_volume = bass_volume_cc
			debug(f"🎚 Bass volume CC {AUDIO_VOLUME_CC}: {bass_volume_cc}")

		# Send overall volume CC for sync beat gating.
		if (
			last_sent_overall_volume is None
			or abs(overall_volume_cc - last_sent_overall_volume) >= AUDIO_VOLUME_SEND_DELTA
		):
			send_volume_cc(AUDIO_OVERALL_VOLUME_CC, overall_volume_cc)
			last_sent_overall_volume = overall_volume_cc
			debug(f"🎚 Overall volume CC {AUDIO_OVERALL_VOLUME_CC}: {overall_volume_cc}")

	try:
		with (
			mido.open_output(audio_volume_midi_out_name) as audio_volume_outport,
			sd.InputStream(
				channels=2,
				samplerate=AUDIO_SAMPLE_RATE,
				blocksize=AUDIO_BLOCK_SIZE,
				callback=audio_callback,
			),
		):
			print(f"✓ Audio volume MIDI output opened: {audio_volume_midi_out_name}")
			print("✓ Bass + overall audio analyser started")
			while True:
				time.sleep(1)

	except Exception as exc:
		print(f"⚠ Audio volume analyser stopped: {exc}")


def clock_thread_func(clock_port_name, daw_outport, light_states):
	"""Listen for external MIDI clock, bass volume CC, and overall volume CC."""
	sync_clock_ticks = 0
	overall_volume = 0
	last_volume_state = {
		"volume": None,
		"time_ms": None,
		"last_flash_ms": 0,
	}

	with mido.open_input(clock_port_name) as clock_inport:
		print(f"✓ MIDI clock input opened: {clock_port_name}")

		for msg in clock_inport:
			if msg.type == "clock":
				if options_enabled.get(79, False):  # Sync Mode enabled
					sync_clock_ticks += 1
					# print(f"clock {sync_clock_ticks}")

					ticks_per_sync_beat = SYNC_CLOCK_TICKS_PER_BEAT
					if options_enabled.get(19, False):  # Double BPM enabled
						ticks_per_sync_beat = max(1, SYNC_CLOCK_TICKS_PER_BEAT // 2)

					if sync_clock_ticks >= ticks_per_sync_beat:
						sync_clock_ticks = 0

						if overall_volume >= SYNC_BEAT_MIN_OVERALL_VOLUME:
							trigger_sync_beat(daw_outport, light_states)
						else:
							debug(
								f"🔇 Sync beat skipped: overall volume "
								f"{overall_volume} < {SYNC_BEAT_MIN_OVERALL_VOLUME}"
							)
				else:
					sync_clock_ticks = 0

			elif msg.type == "control_change" and msg.control == AUDIO_OVERALL_VOLUME_CC:
				overall_volume = msg.value
				debug(f"🎚 Overall volume gate CC {AUDIO_OVERALL_VOLUME_CC}: {overall_volume}")

			elif msg.type == "control_change" and msg.control == AUDIO_VOLUME_CC:
				if options_enabled.get(79, False) and options_enabled.get(49, False):
					if should_trigger_loud_flash(msg.value, last_volume_state):
						last_volume_state["last_flash_ms"] = time.time() * 1000
						trigger_full_colour_flash(daw_outport, light_states)

			elif msg.type == "start":
				sync_clock_ticks = 0
				debug("▶ MIDI clock START")

			elif msg.type == "continue":
				debug("▶ MIDI clock CONTINUE")

			elif msg.type == "stop":
				sync_clock_ticks = 0
				debug("▶ MIDI clock STOP")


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


def trigger_sync_beat(outport, light_states: list[tuple[int, int, int]]):
	"""Change up to SYNC_LIGHTS_PER_BEAT random lights on each Sync Mode beat."""
	light_count = max(1, min(SYNC_LIGHTS_PER_BEAT, NUM_LIGHTS))
	columns = random.sample(range(NUM_LIGHTS), light_count)

	for column in columns:
		rgb = choose_sync_colour(light_states[column])
		light_states[column] = rgb
		set_light_with_fade(outport, column, rgb)

	debug(f"🎵 Sync beat: changed lights {[column + 1 for column in columns]}")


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

	# set_bpm_flash(outport, 99)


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
		
	
def output_light_states_to_dmx(dmx_out, light_states):
	"""Send the current 8 RGB light states to DMX."""
	if not DMX_ENABLED or dmx_out is None:
		return

	send_light_states_to_dmx(
		dmx=dmx_out,
		light_states=light_states,
		start_channel=DMX_START_CHANNEL,
		channels_per_light=DMX_CHANNELS_PER_LIGHT,
		input_max=DMX_INPUT_MAX,
	)


def spotify_now_playing_thread_func(daw_outport, light_states):
	"""Watch Spotify's window title and update the Launchpad palette when the track changes."""
	last_title = None
	update_lock = threading.Lock()

	def update_palette_from_now_playing(title: str):
		nonlocal last_title

		title = title.strip()

		if title == "Spotify Premium":
			debug("Spotify title ignored: Spotify Premium")
			return

		if title == last_title:
			return

		last_title = title
		print(f"♫ Spotify title changed: {title}")

		with update_lock:
			try:
				palette = get_current_track_palette(colour_count=6)
				set_colour_palette(palette, daw_outport, light_states)
				print("✓ Updated Launchpad colour palette from current Spotify track")
			except Exception as exc:
				print(f"⚠ Could not update Spotify palette: {exc}")

	def changedTitleCB(title):
		update_palette_from_now_playing(title)

	try:
		spotify_windows = pwc.getWindowsWithTitle("Spotify Premium")

		if not spotify_windows:
			print("⚠ Spotify window not found. Now-playing palette updates disabled.")
			return

		spotify_window = spotify_windows[0]
		print(f"✓ Watching Spotify window title: {spotify_window.title}")

		if spotify_window.title and spotify_window.title != "Spotify Premium":
			update_palette_from_now_playing(spotify_window.title)

		spotify_window.watchdog.start(changedTitleCB=changedTitleCB)

		while True:
			time.sleep(1)

	except Exception as exc:
		print(f"⚠ Spotify title watcher stopped: {exc}")


# ─── Main loop ─────────────────────────────────────────────────────────────────

def main():
	daw_out_name, midi_in_name = find_launchpad_ports()
	clock_in_name = find_clock_port()
	audio_volume_midi_out_name = find_audio_volume_midi_out_port()

	print(f"\nDAW  output (SysEx/LEDs): {daw_out_name}")
	print(f"MIDI input  (buttons)  : {midi_in_name}\n")

	print(f"Clock input (MIDI clock): {clock_in_name}")
	print(f"Audio volume MIDI output: {audio_volume_midi_out_name}")

	light_states = [COLOUR_OFF] * NUM_LIGHTS

	dmx_out = None
	if DMX_ENABLED:
		try:
			dmx_out = OpenDmxOutput(
				port=DMX_SERIAL_PORT,
				universe_size=DMX_UNIVERSE_SIZE,
				refresh_hz=DMX_REFRESH_HZ,
			)
			dmx_out.open()
			output_light_states_to_dmx(dmx_out, light_states)
		except Exception as exc:
			print(f"⚠ Could not open DMX output: {exc}")
			dmx_out = None

	with (
		mido.open_input(midi_in_name) as midi_inport,
		mido.open_output(daw_out_name) as daw_outport,
	):
		enter_programmer_mode(daw_outport)
		time.sleep(0.2)
		draw_ui(daw_outport, light_states)

		spotify_now_playing_thread = threading.Thread(
			target=spotify_now_playing_thread_func,
			args=(daw_outport, light_states),
			daemon=True,
		)
		spotify_now_playing_thread.start()

		print("── Launchpad X RGB Light Controller ──")
		print("Colour rows (2–7): press a pad to set that column's light.")
		print("Top row: press a pad to turn that light off.")
		print("Bottom row — 1: all White  |  2–7: all <colour>  |  8: all Off")
		print("\nOptions (right-side control pads, top to bottom):")
		for pad_idx, label in OPTIONS.items():
			print(f"  • Pad {pad_idx + 1}: Toggle {label}")
		print("Press Ctrl+C to quit.\n")

		# Start auto-fade background thread
		fade_thread = threading.Thread(
			target=fade_thread_func,
			args=(dmx_out, light_states),
			daemon=True,
		)
		fade_thread.start()

		# Start audio analyser, if available
		if AUDIO_VOLUME_TO_MIDI_ENABLED and audio_volume_midi_out_name:
			audio_volume_thread = threading.Thread(
				target=audio_volume_thread_func,
				args=(audio_volume_midi_out_name,),
				daemon=True,
			)
			audio_volume_thread.start()

		# Start external MIDI clock listener, if available
		if clock_in_name:
			clock_thread = threading.Thread(
				target=clock_thread_func,
				args=(clock_in_name, daw_outport, light_states),
				daemon=True,
			)
			clock_thread.start()

		# sync_clock_ticks = 0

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
						fade_state[column] = None
						light_states[column] = COLOUR_OFF
						set_led_rgb(daw_outport, INDICATOR_ROW[column], *COLOUR_OFF)
						output_light_states_to_dmx(dmx_out, light_states)
						print(f"  ★ Light {column + 1}: OFF")

					# ── Colour rows: set individual light ────────────────────────
					elif note in NOTE_TO_COLOUR.keys():
						column, rgb = NOTE_TO_COLOUR[note]
						light_states[column] = rgb
						set_light_with_fade(daw_outport, column, rgb)  # Start auto-fade for this light
						output_light_states_to_dmx(dmx_out, light_states)
						label = next(lbl for n, _, lbl in COLOUR_ROWS if note in n)
						# print(f"  ★ Light {column + 1}: {label}")

					# ── Bottom row: global controls ──────────────────────────────
					elif note in BOTTOM_ROW_ACTIONS:
						rgb, label = BOTTOM_ROW_ACTIONS[note]

						for column in range(NUM_LIGHTS):
							light_states[column] = rgb
							set_light_with_fade(daw_outport, column, rgb)  # Start auto-fade for all lights

						output_light_states_to_dmx(dmx_out, light_states)
						# print(f"  ★ All lights: {label}")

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
			if dmx_out is not None:
				dmx_out.close()


if __name__ == "__main__":
	main()
