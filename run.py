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

from audio_sync import trigger_sync_beat, should_trigger_loud_flash
from now_playing import get_current_track_palette
from dmx_output import OpenDmxOutput, send_light_states_to_dmx, output_light_states_to_dmx

from config import *
from globals import *
from launchpad import *


rebuild_colour_lookup()

mode_state = "live"  # One of: "live", "record", "playback"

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


def trigger_full_colour_flash(outport, light_states: list[tuple[int, int, int]]):
	"""Set all 8 lights to one random colour, like pressing a bottom-row colour pad."""
	rgb = random.choice(SYNC_COLOURS)

	for column in range(NUM_LIGHTS):
		light_states[column] = rgb
		set_light_with_fade(outport, column, rgb)

	debug(f"⚡ Loud flash: all lights set to {rgb}")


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


# ─── Shared pad message handler ───────────────────────────────────────────────

def process_pad_message(msg, daw_outport, light_states, dmx_out):
	"""Apply a pad note_on message to the lights, exactly as in live mode."""
	if msg.type != "note_on" or msg.velocity == 0:
		return

	note = msg.note

	# ── Top row: turn individual light off ───────────────────────
	if note in INDICATOR_ROW:
		column = INDICATOR_ROW.index(note)
		fade_state[column] = None
		light_states[column] = COLOUR_OFF
		set_led_rgb(daw_outport, INDICATOR_ROW[column], *COLOUR_OFF)
		output_light_states_to_dmx(dmx_out, light_states)

	# ── Colour rows: set individual light ────────────────────────
	elif note in NOTE_TO_COLOUR:
		column, rgb = NOTE_TO_COLOUR[note]
		light_states[column] = rgb
		if options_enabled[59]:
			start_led_chase(daw_outport, column, rgb)
		else:
			set_light_with_fade(daw_outport, column, rgb)
			output_light_states_to_dmx(dmx_out, light_states)

	# ── Bottom row: global controls ──────────────────────────────
	elif note in BOTTOM_ROW_ACTIONS:
		if options_enabled[89] and note == 18:
			trigger_sync_beat(daw_outport, light_states)
		else:
			rgb, label = BOTTOM_ROW_ACTIONS[note]
			for column in range(NUM_LIGHTS):
				light_states[column] = rgb
				set_light_with_fade(daw_outport, column, rgb)
			output_light_states_to_dmx(dmx_out, light_states)


# ─── Thread functions ─────────────────────────────────────────────────────────

def fade_thread_func(dmx_out, light_states):
	"""Thread function for auto-fade updates."""
	update_fades(dmx_out, light_states)


def audio_volume_thread_func(audio_volume_midi_out_name):
	"""Capture bass and overall audio volume, then send them as MIDI CCs into the virtual MIDI loop."""
	global audio_volume_outport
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
		with mido.open_output(audio_volume_midi_out_name) as audio_volume_outport:
			print(f"✓ Audio volume MIDI output opened: {audio_volume_midi_out_name}")

			if AUDIO_VOLUME_TO_MIDI_ENABLED:
				with sd.InputStream(
						channels=2,
						samplerate=AUDIO_SAMPLE_RATE,
						blocksize=AUDIO_BLOCK_SIZE,
						callback=audio_callback,
				):
					print("✓ Bass + overall audio analyser started")
					while not shutdown_event.is_set():
						time.sleep(1)
			else:
				while not shutdown_event.is_set():
					time.sleep(1)

	except Exception as exc:
		audio_volume_outport = None
		print(f"⚠ Audio volume analyser stopped: {exc}")


def clock_thread_func(clock_port_name, daw_outport, light_states, dmx_out):
	"""Listen for external MIDI clock, bass/overall volume CCs, and playback pad messages."""
	sync_clock_ticks = 0
	overall_volume = 0
	last_volume_state = {
		"volume": None,
		"time_ms": None,
		"last_flash_ms": 0,
	}

	with mido.open_input(clock_port_name) as clock_inport:
		print(f"✓ MIDI clock input opened: {clock_port_name}")
		clock_inport.callback = None  # Ensure we can break from the loop

		for msg in clock_inport:
			if shutdown_event.is_set():
				break

			# ── Playback mode: replay recorded note_on presses ────────────
			if mode_state == "playback" and msg.type == "note_on":
				debug(f"▶ Playback: {msg}")
				process_pad_message(msg, daw_outport, light_states, dmx_out)
				continue

			if mode_state == "playback" and msg.type == "control_change" and msg.control in OPTIONS:
				debug(f"▶ Playback: {msg}")
				cc_value = msg.control
				if msg.value > 0:
					options_enabled[cc_value] = not options_enabled[cc_value]
					if options_enabled[cc_value]:
						set_control_pad_rgb(daw_outport, cc_value, *OPTION_INDICATOR_COLOUR)
					else:
						set_control_pad_rgb(daw_outport, cc_value, *OPTION_DISABLED_COLOUR)
					if cc_value == 89 and options_enabled[cc_value]:
						for column in range(NUM_LIGHTS):
							rgb = light_states[column]
							if rgb != COLOUR_OFF:
								start_fade(daw_outport, column, rgb)
					debug(
						f"⚙ Playback option {OPTIONS[cc_value]}: {'ENABLED' if options_enabled[cc_value] else 'DISABLED'}")
				continue

			if msg.type == "clock":
				if options_enabled.get(79, False):  # Sync Mode enabled
					sync_clock_ticks += 1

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
			except Exception as e:
				print(f"⚠ Could not update Spotify palette: {e}")

	def changed_title_cb(title):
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

		spotify_window.watchdog.start(changedTitleCB=changed_title_cb)

		while not shutdown_event.is_set():
			time.sleep(1)

	except Exception as exc:
		print(f"⚠ Spotify title watcher stopped: {exc}")


# ─── Main loop ─────────────────────────────────────────────────────────────────

def main():
	global mode_state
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
		clear_all_leds(daw_outport)
		time.sleep(0.2)
		draw_ui(daw_outport, light_states, current_mode_state="live")

		if SPOTIFY_MODE:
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
		if audio_volume_midi_out_name:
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
				args=(clock_in_name, daw_outport, light_states, dmx_out),
				daemon=True,
			)
			clock_thread.start()

		try:
			debug("🔍 DEBUG MODE: Press any button to see its MIDI message details\n")

			while not shutdown_event.is_set():
				for msg in midi_inport.iter_pending():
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

						# ── Record mode: forward all button presses to the audio volume loopback ──
						if mode_state == "record" and audio_volume_outport is not None:
							audio_volume_outport.send(msg)
							debug(f"⏺ Record: forwarded {msg}")

						process_pad_message(msg, daw_outport, light_states, dmx_out)

					elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
						note = msg.note
						debug(f"▶ NOTE_OFF: note={note}")

						# ── Record mode: forward note off to the loopback ──────────────
						if mode_state == "record" and audio_volume_outport is not None:
							audio_volume_outport.send(msg)
							debug(f"⏺ Record: forwarded {msg}")

					elif msg.type == "control_change":
						cc_value = msg.control
						debug(f"▶ CONTROL_CHANGE: control={cc_value}, value={msg.value}")

						# ── Record mode: forward CC presses to the loopback ──────────
						if mode_state == "record" and audio_volume_outport is not None:
							audio_volume_outport.send(msg)
							debug(f"⏺ Record: forwarded {msg}")

						# ── Options' interface (CC values 89, 79, 69, 59) ────────────────
						if cc_value in OPTIONS and msg.value > 0:
							options_enabled[cc_value] = not options_enabled[cc_value]
							state = "ENABLED" if options_enabled[cc_value] else "DISABLED"

							# Set indicator LED colour based on enabled/disabled state
							if options_enabled[cc_value]:
								set_led_rgb(daw_outport, cc_value, *OPTION_INDICATOR_COLOUR)
							else:
								set_led_rgb(daw_outport, cc_value, *OPTION_DISABLED_COLOUR)

							# When Auto-Dim is enabled, start fading all currently-lit lights
							if cc_value == 89 and options_enabled[cc_value]:
								for column in range(NUM_LIGHTS):
									rgb = light_states[column]
									if rgb != COLOUR_OFF:
										start_fade(daw_outport, column, rgb)
								debug("🌙 Auto-Dim enabled: started fade on all lit lights")

							print(f"  ⚙ {OPTIONS[cc_value]}: {state}")
						elif cc_value == 98 and msg.value > 0:
							# Cycle through modes: live → record → playback → live
							mode_order = ["live", "record", "playback"]
							current_index = mode_order.index(mode_state)
							next_index = (current_index + 1) % len(mode_order)
							mode_state = mode_order[next_index]

							# Update the control pad LED to reflect the current mode
							set_control_pad_rgb(daw_outport, 98, *MODE_COLOURS[mode_state])
							draw_ui(daw_outport, light_states, current_mode_state=mode_state)

							print(f"  ⚙ Mode: {mode_state.upper()}")

					elif msg.type == "sysex":
						debug(f"▶ SYSEX: data={[hex(b) for b in msg.data]}")
					else:
						debug(f"▶ OTHER MESSAGE TYPE: {msg.type}")

				time.sleep(0.001)  # 1ms poll interval — low latency, low CPU

		except KeyboardInterrupt:
			print("\nShutting down…")
			shutdown_event.set()
			time.sleep(0.5)  # Allow threads to finish
			clear_all_leds(daw_outport)
			if dmx_out is not None:
				dmx_out.close()


if __name__ == "__main__":
	main()