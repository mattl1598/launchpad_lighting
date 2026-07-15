import time
import random

import mido

from config import *
from dmx_output import output_light_states_to_dmx
from globals import *
from launchpad import set_light_with_fade, choose_sync_colour, start_led_chase, set_led_rgb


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
