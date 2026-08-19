#!/usr/bin/env python
import shutil
from pathlib import Path

from configobj import ConfigObj

CONFIG_FILE_NAME = "loris.conf"
CONFIG_DIR_TARGET_DEFAULT = "/etc/loris"
WSGI_FILE_NAME = "loris.wsgi"


def _data_directory_path() -> str:
    return str(Path(__file__).resolve().parent / "data")


def _config_file_path() -> str:
    return str(Path(_data_directory_path()) / CONFIG_FILE_NAME)


def _get_default_config_content() -> str:
    with Path(_config_file_path()).open("rb") as f:
        return f.read().decode("utf8")


def _get_default_wsgi() -> str:
    return f"""#!/usr/bin/env python
from loris.webapp import create_app
# Uncomment and configure below if you are using virtualenv
# import site
# site.addsitedir('/path/to/my/virtualenv/lib/python2.x/site-packages')
application = create_app(config_file_path='{_config_file_path()}')
"""


def _write_wsgi(config: dict) -> None:
    wsgi_content = _get_default_wsgi()
    www_target = config["loris.Loris"]["www_dp"]
    wsgi_file_path = Path(www_target) / WSGI_FILE_NAME
    with wsgi_file_path.open("w") as f:
        f.write(wsgi_content)


def _write_config() -> None:
    config_file_target = Path(CONFIG_DIR_TARGET_DEFAULT) / CONFIG_FILE_NAME
    with config_file_target.open("wb") as f:
        f.write(_get_default_config_content().encode("utf8"))


def _copy_index_and_favicon(config: dict) -> None:
    www_target = config["loris.Loris"]["www_dp"]
    www_src = Path(_data_directory_path()) / "www"
    index_src = www_src / "index.txt"
    favicon_src = www_src / "icons/favicon.ico"
    index_target = Path(www_target) / "index.txt"
    favicon_target_dir = Path(www_target) / "icons"
    favicon_target = favicon_target_dir / "favicon.ico"
    favicon_target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(index_src, index_target)
    shutil.copyfile(favicon_src, favicon_target)


def _make_directories(config: dict) -> None:
    image_cache = config["img.ImageCache"]["cache_dp"]
    info_cache = config["img_info.InfoCache"]["cache_dp"]
    log_dir = config["logging"]["log_dir"]
    tmp_dir = config["transforms"]["jp2"]["tmp_dp"]
    www_target = config["loris.Loris"]["www_dp"]
    loris_directories = [
        image_cache,
        info_cache,
        tmp_dir,
        www_target,
        log_dir,
    ]
    for d in loris_directories:
        Path(d).mkdir(parents=True, exist_ok=True)


def display_default_config_file() -> None:
    print(_get_default_config_content())


def display_default_wsgi_file() -> None:
    wsgi_content = _get_default_wsgi()
    print(wsgi_content)


def create_default_files_and_directories(config: dict | None = None) -> None:
    if not config:
        config = ConfigObj(_config_file_path(), unrepr=True, interpolation=False)
    _make_directories(config)
    _write_wsgi(config)
    _copy_index_and_favicon(config)
