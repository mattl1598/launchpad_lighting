from io import BytesIO
import colorsys

import spotipy
from spotipy.oauth2 import SpotifyOAuth
from secrets2 import *
import requests
from PIL import Image
import numpy as np


def circular_hue_distance(a, b):
    distance = abs(a - b)
    return min(distance, 1.0 - distance)


def hsv_to_rgb_8bit(hue, value=1.0):
    r, g, b = colorsys.hsv_to_rgb(hue, 1.0, value)

    return [
        min(255, int(r * 255)),
        min(255, int(g * 255)),
        min(255, int(b * 255)),
    ]


def extract_distinct_hues_from_image(
    img,
    colour_count=6,
    hue_bins=36,
    min_saturation=0.2,
    min_value=0.12,
    max_value=0.95,
    min_hue_distance=0.08,
):
    pixels = np.array(img).reshape(-1, 3)

    hue_scores = {}

    for r, g, b in pixels:
        hue, saturation, value = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)

        if saturation < min_saturation:
            continue

        if value < min_value or value > max_value:
            continue

        hue_bin = round(hue * hue_bins) % hue_bins
        bucket_hue = hue_bin / hue_bins

        # Weight highly saturated, visible colours more strongly.
        score = saturation * value

        if hue_bin not in hue_scores:
            hue_scores[hue_bin] = {
                "hue_total": 0.0,
                "score_total": 0.0,
                "count": 0,
            }

        hue_scores[hue_bin]["hue_total"] += hue * score
        hue_scores[hue_bin]["score_total"] += score
        hue_scores[hue_bin]["count"] += 1

    ranked_hues = []
    for hue_bin, data in hue_scores.items():
        if data["score_total"] == 0:
            continue

        average_hue = data["hue_total"] / data["score_total"]

        ranked_hues.append(
            {
                "hue": average_hue,
                "score": data["score_total"],
                "count": data["count"],
            }
        )

    ranked_hues.sort(key=lambda x: x["score"], reverse=True)

    selected_hues = []

    for hue_data in ranked_hues:
        hue = hue_data["hue"]

        if all(
            circular_hue_distance(hue, selected_hue) >= min_hue_distance
            for selected_hue in selected_hues
        ):
            selected_hues.append(hue)

        if len(selected_hues) >= colour_count:
            break

    # If the image does not contain enough distinct hues, fill remaining slots
    # by spreading extra hues around the colour wheel.
    fallback_hue = 0.0
    while len(selected_hues) < colour_count:
        if all(
            circular_hue_distance(fallback_hue, selected_hue) >= min_hue_distance
            for selected_hue in selected_hues
        ):
            selected_hues.append(fallback_hue)

        fallback_hue = (fallback_hue + 1 / colour_count) % 1.0

    return selected_hues[:colour_count]


def get_current_track_palette(colour_count=6):
    scope = "user-read-currently-playing"
    auth_manager = SpotifyOAuth(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        scope=scope,
        redirect_uri="https://example.com/callback",
    )
    sp = spotipy.Spotify(auth_manager=auth_manager)

    results = sp.current_user_playing_track()
    if results is None:
        return np.array([
            [255, 0, 0],      # Red
            [0, 255, 0],      # Green
            [0, 0, 255],      # Blue
            [255, 255, 0],    # Yellow
            [0, 255, 255],    # Cyan
            [255, 0, 255],    # Magenta
        ])

    image = sorted(
        results.get("item").get("album").get("images"),
        key=lambda x: x.get("height"),
        reverse=True,
    )[0]

    image_url = image.get("url")
    response = requests.get(image_url)
    image_data = BytesIO(response.content)

    img = Image.open(image_data)
    img = img.resize((64, 64))
    img = img.convert("RGB")

    hues = extract_distinct_hues_from_image(img, colour_count=colour_count)

    palette = [
        hsv_to_rgb_8bit(hue, value=1.0)
        for hue in hues
    ]

    return np.array(palette)

def display_color(rgb):
    r, g, b = rgb
    color_block = f"\033[48;2;{r};{g};{b}m    \033[0m"
    return f"{color_block} RGB({r:3d}, {g:3d}, {b:3d})"


def display_palette(palette):
    print("\n6-Color Palette:")
    print("=" * 40)
    for i, color in enumerate(palette, 1):
        print(f"Color {i}: {display_color(color)}")
    print("=" * 40)


if __name__ == "__main__":
    palette = get_current_track_palette()
    print(palette)
    display_palette(palette)