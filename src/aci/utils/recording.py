"""
Record captures (raw game state + image) to disk while any agent is driving.

Enable by adding an ``agent_recording`` section to the interface config:

    agent_recording:
      save_path: /path/to/new/folder   # must not already contain a recording
      image_format: png                # png (lossless, default) or jpeg
      every_n: 1                       # keep every n-th fresh image
      png_compression: 1               # 0-9, lower is faster
      jpeg_quality: 95
      max_queue: 256                   # captures buffered before dropping
      workers: 6                       # parallel writer threads

Each kept capture ``i`` is written as ``i.bin`` (the raw combined shared-memory
state, readable with ``aci.utils.load.load_game_state``; it holds ego_location_*,
heading/pitch/roll, velocities and timing) and ``i.png``/``i.jpeg``. When Custom Shaders
Patch runs the AARKCars app, ``i.bin`` continues with the car table, every car's model
transform, car ID and model file, readable with ``aci.utils.load.load_car_table``. ``index.csv``
lists frame, wall-clock time the capture was handed to the agent, and the count of
fresh images seen so far. The state is recorded before any INS simulation or dict
conversion, so it is the true game state.

This is a separate key from ``recording`` on purpose: ``recording`` keeps the
user's controls.ini for manual driving, which would break agent gamepad control.
Writing runs on background threads so the control loop is not blocked (OpenCV
releases the GIL while encoding; a 1280x736 PNG takes ~40 ms at compression 1, so
60 fps needs several workers). index.csv rows may be out of order; sort by frame.
If the queue fills the capture is dropped: its frame number is skipped in
index.csv and the total is logged on stop.
"""

import csv
from pathlib import Path
import queue
import threading
import time
from typing import Dict

import cv2
from loguru import logger
import numpy as np


class CaptureRecorder:
    def __init__(self, config: Dict):
        self._path = Path(config["save_path"])
        self._format = str(config.get("image_format", "png")).lower()
        if self._format not in ("png", "jpeg"):
            raise ValueError(f"Unsupported image_format {self._format!r}")
        self._every_n = max(1, int(config.get("every_n", 1)))
        self._png_params = [
            cv2.IMWRITE_PNG_COMPRESSION,
            int(config.get("png_compression", 1)),
        ]
        self._jpeg_params = [
            cv2.IMWRITE_JPEG_QUALITY,
            int(config.get("jpeg_quality", 95)),
        ]
        self._queue = queue.Queue(maxsize=int(config.get("max_queue", 256)))
        self._n_seen = 0
        self._n_dropped = 0
        self._next_frame = 0
        self._index_lock = threading.Lock()
        self._open_index()
        self._threads = [
            threading.Thread(target=self._work, name=f"aci-recorder-{i}", daemon=True)
            for i in range(max(1, int(config.get("workers", 6))))
        ]
        for thread in self._threads:
            thread.start()
        logger.info(f"Recording captures to {self._path} as {self._format}")

    def _open_index(self):
        self._path.mkdir(parents=True, exist_ok=True)
        index_path = self._path / "index.csv"
        if index_path.exists():
            raise FileExistsError(
                f"{index_path} exists; refusing to overwrite a recording"
            )
        self._index_file = open(index_path, "w", newline="")
        self._index = csv.writer(self._index_file)
        self._index.writerow(["frame", "wall_time", "fresh_image_count"])

    def record(self, image: np.array, state: bytes, is_image_stale: bool):
        """Queue a capture for writing. Stale (repeated) images are skipped."""
        if image is None or is_image_stale:
            return
        self._n_seen += 1
        if (self._n_seen - 1) % self._every_n:
            return
        item = (self._next_frame, time.time(), self._n_seen, image, state)
        self._next_frame += 1
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            self._n_dropped += 1

    def _work(self):
        while True:
            item = self._queue.get()
            if item is None:
                return
            self._write(*item)

    def _write(
        self, frame: int, wall_time: float, n_seen: int, image: np.array, state: bytes
    ):
        stem = self._path / str(frame)
        with open(f"{stem}.bin", "wb") as file:
            file.write(state)
        bgr = np.ascontiguousarray(image[:, :, :3])
        if self._format == "png":
            cv2.imwrite(f"{stem}.png", bgr, self._png_params)
        else:
            cv2.imwrite(f"{stem}.jpeg", bgr, self._jpeg_params)
        with self._index_lock:
            self._index.writerow([frame, f"{wall_time:.6f}", n_seen])
            self._index_file.flush()

    def stop(self):
        """Write everything still queued, then close the index."""
        for _ in self._threads:
            self._queue.put(None)
        for thread in self._threads:
            thread.join()
        self._index_file.close()
        logger.info(
            f"Recorded {self._next_frame - self._n_dropped} captures to {self._path}"
            f" ({self._n_dropped} dropped)"
        )
