import csv
import time

from aci.utils.load import load_game_state, load_image
from aci.utils.recording import CaptureRecorder
from acs.shared_memory.ac.combined import COMBINED_DATA_TYPES
import numpy as np
import pytest


def _state_bytes(x: float) -> bytes:
    state = np.zeros(1, COMBINED_DATA_TYPES)
    state["ego_location_x"] = x
    return state.tobytes()


def _image(value: int) -> np.array:
    image = np.full((8, 12, 4), value, dtype=np.uint8)
    image[..., 3] = 0
    return image


@pytest.mark.parametrize("image_format", ["png", "jpeg"])
def test_records_fresh_captures_with_state(tmp_path, image_format):
    recorder = CaptureRecorder(
        {"save_path": tmp_path / "rec", "image_format": image_format}
    )
    recorder.record(_image(10), _state_bytes(1.5), is_image_stale=False)
    recorder.record(_image(10), _state_bytes(2.0), is_image_stale=True)
    recorder.record(_image(20), _state_bytes(3.5), is_image_stale=False)
    recorder.stop()
    rows = sorted(
        csv.DictReader(open(tmp_path / "rec" / "index.csv")),
        key=lambda r: int(r["frame"]),
    )
    assert [r["frame"] for r in rows] == ["0", "1"]
    assert load_game_state(tmp_path / "rec" / "1.bin")["ego_location_x"] == 3.5
    image = load_image(tmp_path / "rec" / f"1.{image_format}")
    assert image.shape == (8, 12, 3)
    if image_format == "png":
        assert np.all(image == 20)


def test_every_n_keeps_subset(tmp_path):
    recorder = CaptureRecorder({"save_path": tmp_path / "rec", "every_n": 2})
    for i in range(5):
        recorder.record(_image(i), _state_bytes(float(i)), is_image_stale=False)
    recorder.stop()
    rows = sorted(
        csv.DictReader(open(tmp_path / "rec" / "index.csv")),
        key=lambda r: int(r["frame"]),
    )
    assert [r["fresh_image_count"] for r in rows] == ["1", "3", "5"]


def test_refuses_to_overwrite_existing_recording(tmp_path):
    CaptureRecorder({"save_path": tmp_path / "rec"}).stop()
    with pytest.raises(FileExistsError):
        CaptureRecorder({"save_path": tmp_path / "rec"})


def test_full_resolution_keeps_up_with_60hz(tmp_path):
    """
    Full resolution frames arriving at 60 Hz are all written. The frame is smooth like a
        rendered one, as noise is far slower to PNG-encode.
    """
    recorder = CaptureRecorder({"save_path": tmp_path / "rec", "max_queue": 8})
    ramp = np.linspace(0, 255, 1280, dtype=np.uint8)
    image = np.zeros((736, 1280, 4), dtype=np.uint8)
    image[..., 0] = ramp
    image[..., 1] = ramp[::-1]
    image[..., 2] = np.linspace(0, 255, 736, dtype=np.uint8)[:, None]
    for i in range(120):
        recorder.record(image.copy(), _state_bytes(float(i)), is_image_stale=False)
        time.sleep(1 / 60)
    recorder.stop()
    assert recorder._n_dropped == 0
