from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, DirectoryPath, FilePath
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, TomlConfigSettingsSource

from loris.exceptions import ConfigError

CONFIG_PATH_ENV_VAR = "LORIS_CONFIG"
DEFAULT_CONFIG_PATH = ".local/config/config.toml"


class LoggingSettings(BaseModel):
    log_to: Literal["console", "file"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    log_dir: DirectoryPath  # rw-
    max_size: int
    max_backups: int
    format: str


class ResolverSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    impl: str
    src_img_root: DirectoryPath  # r--


class AuthorizerSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    impl: str
    cookie_secret: bytes
    token_secret: bytes
    roles_key: str = "roles"
    id_key: str = "sub"


class ImageCacheSettings(BaseModel):
    cache_dp: DirectoryPath  # rwx


class InfoCacheSettings(BaseModel):
    cache_dp: DirectoryPath  # rwx


class JPGTransformSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    impl: str


class TIFTransformSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    impl: str


class PNGTransformSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    impl: str


class JP2TransformSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    impl: str
    tmp_dp: DirectoryPath  # rwx
    kdu_expand: FilePath  # r-x
    kdu_libs: DirectoryPath  # r--
    num_threads: str  # string!
    map_profile_to_srgb: bool = False
    srgb_profile_fp: FilePath | None = None  # r--


class TransformsSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    dither_bitonal_images: bool
    target_formats: list[str]
    # By default PIL throws a DecompressionBombError for images that are larger
    # than 2x its MAX_IMAGE_PIXELS property (this limit is 2 * 89478485 =
    # 178956970px). This property can be overridden by this config value. If set
    # to 0, MAX_IMAGE_PIXELS is set to `None` and there is no limit on image size.
    pil_max_image_pixels: int | None = None
    jpg: JPGTransformSettings
    tif: TIFTransformSettings
    png: PNGTransformSettings
    jp2: JP2TransformSettings


class Settings(BaseSettings):
    # [loris.Loris]
    tmp_dp: DirectoryPath  # r--
    www_dp: DirectoryPath  # r-x
    run_as_user: str
    run_as_group: str
    enable_caching: bool
    redirect_canonical_image_request: bool
    redirect_id_slash_to_info: bool
    # max_size_above_full restricts interpolation of images on the server.
    # Default value 200 means that a user cannot request image sizes greater
    # than 200% of original image size (width or height). Set this value to 100
    # to disallow interpolation. Set to 0 to remove size restriction.
    max_size_above_full: int
    proxy_path: str | None = None
    # If supplied, cors_regex is passed to re.search(); any url_root that
    # matches will be set to the value of Access-Control-Allow-Origin.
    cors_regex: str | None = None

    logging: LoggingSettings
    resolver: ResolverSettings
    authorizer: AuthorizerSettings | None = None
    img_cache: ImageCacheSettings
    info_cache: InfoCacheSettings
    transforms: TransformsSettings

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        config_path = Path(os.environ.get(CONFIG_PATH_ENV_VAR, DEFAULT_CONFIG_PATH))
        if not config_path.is_file():
            raise ConfigError(f"No config file at {config_path}. Set {CONFIG_PATH_ENV_VAR} to its location.")
        return (TomlConfigSettingsSource(settings_cls, toml_file=config_path),)
