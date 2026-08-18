import tempfile
import unittest
from pathlib import Path

from configobj import ConfigObj

from loris import user_commands


class TestCreateFilesAndDirectories(unittest.TestCase):
    def test_1(self) -> None:
        config = ConfigObj(user_commands._config_file_path(), unrepr=True, interpolation=False)
        with tempfile.TemporaryDirectory() as working_dir:
            image_cache = str(Path(working_dir) / "image_cache")
            info_cache = str(Path(working_dir) / "info_cache")
            log_dir = str(Path(working_dir) / "logs")
            www_dir = str(Path(working_dir) / "www")
            config["img.ImageCache"]["cache_dp"] = image_cache
            config["img_info.InfoCache"]["cache_dp"] = info_cache
            config["logging"]["log_dir"] = log_dir
            config["loris.Loris"]["www_dp"] = www_dir
            user_commands.create_default_files_and_directories(config)
            for d in [image_cache, info_cache, log_dir, www_dir]:
                assert Path(d).exists()
