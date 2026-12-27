"""Movie receipts and return pictures without retail inputs."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_player_ending as ending
from campaign import CampaignError, FRAME_BYTES


def movie(name, count):
    return f'[avi] opened "C:/Movies/{name}.avi"\n[avi] closed (decoded {count} video frames)\n'


def snap(label):
    return f"[snap] {label} -> snap.ppm (640x480 8bpp, nonblack=10000, colors=11, t=2.0s)\n"


def receipt():
    return (movie("pub", 244) + movie("tdl", 301) + movie("gigawatt", 121)
            + snap("load_dialog") + snap("load_preview")
            + '[io] READ  "C:\\SAVES\\Save0000.MiB"\n'
            + movie("sf_ej", 593) + snap("after_ending")
            + "[script] +70.08s click (164, 333)\n" + movie("Credits", 1059)
            + snap("after_credits")
            + "[mib-host] Script completed after 220.12s: flips=780 (3.5 avg FPS), "
              "audio=600/900 nonzero frames (peak=100 @ 44100Hz)\n")


class PlayerEnding(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.menus = bytes(range(256)) * (FRAME_BYTES // 256), bytes((4, 7, 1)) * (FRAME_BYTES // 3)
        for (label, (x, y)), reference in zip(ending.MENUS, self.menus):
            live = bytearray(reference)
            live[3 * (y * 640 + x)] ^= 1
            (self.root / (label + ".ppm")).write_bytes(b"P6\n640 480\n255\n" + live)

    def test_movie_counts_and_guests(self):
        for language, count in (("en", 593), ("it", 626)):
            log = receipt().replace("593 video", f"{count} video")
            for prefix in ("", "guest "):
                result = ending.verify_player(0, log.replace("(640", "(" + prefix + "640"),
                                              f"retail-{language}-1.00", self.root, self.menus)
                self.assertEqual(result["decoded_frames"]["SF_EJ.AVI"], count)
                self.assertEqual(result["menu_pixels_checked_each"], 306176)

    def test_partial_movie_missing_load_or_swapped_title(self):
        good = receipt()
        for wrong in (good.replace("593", "592"), good.replace("Save0000", "Save0001"),
                      good.replace("Credits", "sf_ej"), good.replace("click", "move"),
                      good.replace(snap("after_ending"), ""), good.replace("600/900", "0/900"),
                      good.replace("Script completed", "Guest exited")):
            with self.assertRaises(CampaignError):
                ending.verify_player(0, wrong, "retail-en-1.00", self.root, self.menus)
        with self.assertRaisesRegex(CampaignError, "menu pixels"):
            ending.verify_player(0, good, "retail-en-1.00", self.root, self.menus[::-1])

    def test_cursor_mask_has_exact_edges(self):
        original = bytes(FRAME_BYTES)
        changed = bytearray(original)
        for dx, dy in ((-16, -16), (15, 15), (-17, 0), (16, 0), (0, -17), (0, 16)):
            pos = ((200 + dy) * 640 + 320 + dx) * 3 + 2
            changed[pos] = 1
            if -16 <= dx < 16 and -16 <= dy < 16:
                ending.match_menu(changed, original, (320, 200))
            else:
                with self.assertRaisesRegex(CampaignError, "menu pixels"):
                    ending.match_menu(changed, original, (320, 200))
            changed[pos] = 0
