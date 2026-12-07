from aci.utils.load import load_car_table, load_game_state
from acs.shared_memory.ac import cars
from acs.shared_memory.ac.combined import COMBINED_DATA_TYPES
import numpy as np


def _state_bytes(x: float) -> bytes:
    state = np.zeros(1, COMBINED_DATA_TYPES)
    state["ego_location_x"] = x
    return state.tobytes()


def _car_table(n_cars: int) -> bytes:
    header = np.zeros(1, cars.HEADER_DTYPE)
    header["version"] = cars.VERSION
    header["count"] = n_cars
    records = np.zeros(n_cars, cars.CAR_DTYPE)
    for i in range(n_cars):
        records[i]["index"] = i
        records[i]["transform"] = np.eye(4)
        records[i]["transform"][3, :3] = [i, 0.5, -i]
        records[i]["id"] = f"car_{i}".encode()
        records[i]["model"] = f"car_{i}.kn5".encode()
    return header.tobytes() + records.tobytes()


def test_load_car_table_reads_cars_after_state(tmp_path):
    path = tmp_path / "0.bin"
    path.write_bytes(_state_bytes(2.5) + _car_table(3))
    table = load_car_table(path)
    assert load_game_state(path)["ego_location_x"] == 2.5
    assert list(table["index"]) == [0, 1, 2]
    assert table[2]["id"] == b"car_2"
    assert table[2]["model"] == b"car_2.kn5"
    np.testing.assert_allclose(table[1]["transform"][3, :3], [1.0, 0.5, -1.0])


def test_load_car_table_without_table_is_empty(tmp_path):
    path = tmp_path / "0.bin"
    path.write_bytes(_state_bytes(1.0))
    assert len(load_car_table(path)) == 0


def test_trimmed_table_matches_record_count():
    raw = _car_table(2) + bytes(cars.TABLE_BYTES - len(_car_table(2)))
    assert len(cars.trim(raw)) == cars.HEADER_BYTES + 2 * cars.CAR_BYTES
