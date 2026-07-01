

# Project Summary: Launchpad X RGB Light Controller

## Overview

This is a **Python-based MIDI controller application** that transforms a Novation Launchpad X into an 8-channel RGB lighting control interface. The project uses the `mido` library to communicate with the Launchpad via MIDI SysEx commands, allowing users to control virtual "lights" displayed on the device's LED pads.

The system operates in **Programmer Mode**, which gives direct access to individual pad colors rather than the default note-triggering behavior. It was designed as a stepping stone toward controlling physical DMX lighting fixtures (via USB-DMX adapter), but currently focuses purely on the Launchpad interface layer.

---

## Features List

### Core Functionality
| Feature | Description |
|---------|-------------|
| **8 Virtual Lights** | Each column represents one controllable light channel |
| **Individual Light Control** | Press any color-row pad to set that column's light to the corresponding color |
| **6 Color Options** | Red, Green, Blue, Yellow, Cyan, Magenta (plus White) |