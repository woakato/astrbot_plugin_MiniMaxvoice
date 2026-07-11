# voice.py
from __future__ import annotations

from typing import Any

import yaml

from astrbot.api import logger

from .config import ConfigNode, PluginConfig


class VoiceEntry(ConfigNode):
    name: str
    keywords: list[str]
    voice_id: str
    emotion: str
    speed: float
    vol: float
    pitch: int

    def to_params(self) -> dict[str, Any]:
        return {
            "voice_id": self.voice_id,
            "emotion": self.emotion,
            "speed": self.speed,
            "vol": self.vol,
            "pitch": self.pitch,
        }


class VoiceManager:
    def __init__(self, config: PluginConfig):
        self.cfg = config
        self.entries: list[VoiceEntry] = []
        for item in self.cfg.voice_storage:
            if not isinstance(item, dict):
                logger.warning(f"跳过无效的音色条目（非字典类型）: {item!r}")
                continue
            self.entries.append(VoiceEntry(item))
        self.load_builtin_voice()
        logger.debug(f"已注册音色：{self.get_names()}")

    def load_builtin_voice(self) -> None:
        file = self.cfg.builtin_voice_file
        try:
            with file.open("r", encoding="utf-8") as f:
                data: list[dict[str, Any]] = yaml.safe_load(f) or []
                self.add_entry(data)
        except Exception as e:
            logger.error(e)

    def add_entry(self, data: list[dict[str, Any]], key="name") -> None:
        existed = {e.name for e in self.entries}
        new_items: list[dict[str, Any]] = []

        for item in data:
            if not isinstance(item, dict):
                logger.warning(f"跳过无效的音色条目（非字典类型）: {item!r}")
                continue
            if key not in item or item[key] in existed:
                continue
            self.cfg.voice_storage.append(item)
            new_items.append(item)
            self.entries.append(VoiceEntry(item))

        if new_items:
            self.cfg.save_config()
            logger.info(f"已加载音色：{[item[key] for item in new_items]}")

    def get_names(self) -> list[str]:
        """获取所有条目名称"""
        return [entry.name for entry in self.entries]

    def get_entry(self, name: str) -> VoiceEntry | None:
        """获取条目"""
        for entry in self.entries:
            if entry.name == name:
                return entry

    def match_entry(self, message: str) -> VoiceEntry | None:
        """匹配条目"""
        for entry in self.entries:
            for keyword in entry.keywords:
                if keyword in message:
                    return entry
