import threading
import time

import serial

from config import DMX_ENABLED, DMX_START_CHANNEL, DMX_CHANNELS_PER_LIGHT, DMX_INPUT_MAX


class OpenDmxOutput:
    """
    Raw OpenDMX/FT232R DMX output.

    The application updates desired light states.
    This class renders and transmits DMX frames at a fixed FPS from one thread.
    """

    def __init__(
        self,
        port: str,
        universe_size: int = 24,
        refresh_hz: int = 40,
    ):
        self.port = port
        self.universe_size = universe_size
        self.refresh_hz = refresh_hz

        self._serial = None
        self._lock = threading.Lock()
        self._running = False
        self._thread = None

        # Desired light state, not the live serial output frame.
        self._light_states = []
        self._start_channel = 1
        self._channels_per_light = 3
        self._input_max = 127

    def open(self):
        self._serial = serial.Serial(
            port=self.port,
            baudrate=250000,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_TWO,
            timeout=0,
            write_timeout=0,
        )

        self._running = True
        self._thread = threading.Thread(target=self._refresh_loop, daemon=True)
        self._thread.start()

        print(f"✓ OpenDMX output opened: {self.port}")

    def close(self):
        if self._serial and self._serial.is_open:
            self.blackout()
            time.sleep(0.15)

        self._running = False

        if self._thread:
            self._thread.join(timeout=1)

        if self._serial and self._serial.is_open:
            self._serial.close()

        print("✓ OpenDMX output closed")

    def set_light_states(
        self,
        light_states,
        start_channel: int,
        channels_per_light: int,
        input_max: int = 127,
    ):
        """
        Store desired RGB fixture states.

        This does not send DMX immediately. The fixed-rate DMX thread will render
        and output these states on its next frame.
        """
        with self._lock:
            self._light_states = [tuple(rgb) for rgb in light_states]
            self._start_channel = start_channel
            self._channels_per_light = channels_per_light
            self._input_max = input_max

    def blackout(self):
        with self._lock:
            self._light_states = [
                (0, 0, 0)
                for _ in self._light_states
            ]

    def _refresh_loop(self):
        frame_interval = 1.0 / self.refresh_hz
        next_frame_time = time.perf_counter()

        while self._running:
            now = time.perf_counter()

            if now < next_frame_time:
                time.sleep(next_frame_time - now)
                continue

            frame = self._build_frame()
            self._send_frame(frame)

            next_frame_time += frame_interval

            # If the process stalls, resync instead of trying to catch up by
            # blasting multiple frames back-to-back.
            if next_frame_time < time.perf_counter() - frame_interval:
                next_frame_time = time.perf_counter() + frame_interval

    def _build_frame(self) -> bytes:
        """
        Build a complete DMX frame from current desired light state.

        Index 0 is DMX start code.
        Index 1 is DMX channel 1.
        """
        with self._lock:
            light_states = list(self._light_states)
            start_channel = self._start_channel
            channels_per_light = self._channels_per_light
            input_max = self._input_max

        # Always rebuild a clean frame so unused channels are zero every time.
        dmx_data = bytearray(self.universe_size + 1)
        dmx_data[0] = 0

        for fixture_index, rgb in enumerate(light_states):
            r, g, b = rgb
            base_channel = start_channel + fixture_index * channels_per_light

            self._set_frame_channel(
                dmx_data,
                base_channel,
                scale_launchpad_to_dmx(r, input_max),
            )
            self._set_frame_channel(
                dmx_data,
                base_channel + 1,
                scale_launchpad_to_dmx(g, input_max),
            )
            self._set_frame_channel(
                dmx_data,
                base_channel + 2,
                scale_launchpad_to_dmx(b, input_max),
            )

        return bytes(dmx_data)

    def _set_frame_channel(self, frame: bytearray, channel: int, value: int):
        """
        Set a 1-based DMX channel in a temporary frame.
        """
        if channel < 1 or channel > self.universe_size:
            return

        frame[channel] = max(0, min(255, int(value)))

    def _send_frame(self, frame: bytes):
        if not self._serial or not self._serial.is_open:
            return

        try:
            # DMX break.
            self._serial.break_condition = True
            time.sleep(0.00012)  # 120 microseconds break

            self._serial.break_condition = False
            time.sleep(0.000012)  # 12 microseconds mark-after-break

            self._serial.write(frame)

        except serial.SerialException as exc:
            print(f"⚠ DMX serial write failed: {exc}")
            self._running = False


def scale_launchpad_to_dmx(value: int, input_max: int = 127) -> int:
    value = max(0, min(input_max, int(value)))
    return round((value / input_max) * 255)


def send_light_states_to_dmx(
    dmx,
    light_states,
    start_channel: int,
    channels_per_light: int,
    input_max: int = 127,
):
    if dmx is None:
        return

    dmx.set_light_states(
        light_states=light_states,
        start_channel=start_channel,
        channels_per_light=channels_per_light,
        input_max=input_max,
    )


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
