from pathlib import Path
from typing import Dict, Union

from acs.shared_memory.ac import cars
from acs.shared_memory.ac.combined import COMBINED_DATA_TYPES
import cv2
import numpy as np
import yaml

STRING_KEYS = [
    "tyre_compound",
    "last_time",
    "best_time",
    "split",
    "current_time",
]


def load_yaml(filepath: Union[Path, str]) -> Dict:
    """
    Loads a yaml file as a dictionary.

    :param filepath: Path to yaml file to be loaded.
    :type filepath: Union[Path,str]
    :return: Load yaml file as a dictionary.
    :rtype: Dict
    """
    with open(filepath) as file:
        yaml_dict = yaml.load(file, Loader=yaml.FullLoader)
    return yaml_dict


def load_game_state(filepath: Union[Path, str]) -> Dict:
    """
    Loads recorded game state as a dictionary of observations see
        aci.game_capture.state.shared_memory.ac for a list of keys.

    :param filepath: Path to game state binary file to be loaded.
    :type filepath: Union[Path,str]
    :return: Game state loaded as a dictionary.
    :rtype: Dict
    """
    with open(filepath, "rb") as file:
        data = file.read()
    return state_bytes_to_dict(data)


def state_bytes_to_dict(data: bytes) -> Dict:
    """
    Converts a byte array game state to a dictionary of observations see
        aci.game_capture.state.shared_memory for a list of keys.


    :param data: Byte array of game state.
    :type data: bytes
    :return: Game state as a dictionary.
    :rtype: Dict
    """
    state_array = np.frombuffer(data, COMBINED_DATA_TYPES, count=1)
    state_dict = {
        key[0]: value.tobytes().decode("utf-8") if key[0] in STRING_KEYS else value
        for key, value in zip(COMBINED_DATA_TYPES, state_array[0])
    }
    return state_dict


def load_car_table(filepath: Union[Path, str]) -> np.ndarray:
    """
    Loads the car table recorded after the game state in a `.bin` file: every car's index, model
        transform, car ID and model file (see acs.shared_memory.ac.cars). Recordings made without
        Custom Shaders Patch, or before the table existed, give an empty table.

    :param filepath: Path to the `.bin` file.
    :type filepath: Union[Path, str]
    :return: Structured array with fields index, transform (4x4, row vector convention), id and model.
    :rtype: np.ndarray
    """
    with open(filepath, "rb") as file:
        data = file.read()
    return car_table_from_bytes(data[np.dtype(COMBINED_DATA_TYPES).itemsize :])


def car_table_from_bytes(table: bytes) -> np.ndarray:
    """
    Decodes a car table as recorded, the header followed by one record per car.

    :param table: Car table bytes, empty if no table was recorded.
    :type table: bytes
    :return: Structured array with fields index, transform, id and model.
    :rtype: np.ndarray
    """
    car_dtype = np.dtype(cars.CAR_DTYPE)
    if len(table) < cars.HEADER_BYTES:
        return np.zeros(0, car_dtype)
    header = np.frombuffer(table, np.dtype(cars.HEADER_DTYPE), count=1)[0]
    if header["version"] != cars.VERSION:
        return np.zeros(0, car_dtype)
    return np.frombuffer(
        table, car_dtype, count=int(header["count"]), offset=cars.HEADER_BYTES
    )


def load_image(filepath: Union[Path, str]) -> np.array:
    """
    Loads an image from file.

    :param filepath: Path to image file to be loaded.
    :type filepath: Union[Path,str]
    :return: Image loaded as a numpy array.
    :rtype: np.array
    """
    if isinstance(filepath, Path):
        filepath = str(filepath)
    return cv2.imread(filepath)
