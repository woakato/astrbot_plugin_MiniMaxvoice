import os
from dataclasses import dataclass
from pathlib import Path

from aiohttp import ClientError, ClientSession, ClientTimeout, FormData

from astrbot.api import logger

from .config import PluginConfig


@dataclass
class MiniMaxResult:
    ok: bool
    data: bytes | None = None
    error: str = ""
    text: str = ""
    file_path: str = ""

    @property
    def size(self) -> int:
        """音频数据大小（字节）"""
        return len(self.data) if self.data else 0

    @property
    def is_empty(self) -> bool:
        """是否无数据"""
        return self.size == 0

    def __bool__(self) -> bool:
        return self.ok and not self.is_empty


class MiniMaxClient:
    """
    MiniMax API 客户端（HTTP 通信）
    """

    def __init__(self, config: PluginConfig):
        self.cfg = config.api
        self.auth_mode = self.cfg.auth_mode
        self.base_url = self.cfg.base_url.rstrip("/")
        self.api_key = self.cfg.api_key
        self.timeout = self.cfg.timeout

        # TTS endpoint
        self.tts_url = f"{self.base_url}/v1/t2a_v2"
        if self.cfg.group_id:
            self.tts_url += f"?GroupId={self.cfg.group_id}"

        # Voice cloning endpoints
        self.clone_url = f"{self.base_url}/v1/voice_clone"
        self.upload_url = f"{self.base_url}/v1/files/upload"

        self.session = ClientSession(timeout=ClientTimeout(total=self.timeout))

    async def close(self):
        if self.session:
            await self.session.close()

    def _headers(self, json_content: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {
            "Authorization": f"Bearer {self.api_key}",
        }
        if json_content:
            headers["Content-Type"] = "application/json"
        return headers

    @property
    def is_token_plan(self) -> bool:
        """是否为 Token Plan 订阅模式"""
        return self.auth_mode == "token_plan"

    async def tts(self, text: str, params: dict) -> MiniMaxResult:
        """
        同步语音合成（非流式）

        :param text: 要合成语音的文本
        :param params: 包含 model, voice_id, speed, vol, pitch, emotion,
                       audio_format, sample_rate, language_boost 等参数
        """
        body: dict[str, object] = {
            "model": params.get("model", "speech-02-hd"),
            "text": text,
            "stream": False,
            "voice_setting": {
                "voice_id": params.get("voice_id", ""),
                "speed": params.get("speed", 1.0),
                "vol": params.get("vol", 1.0),
                "pitch": params.get("pitch", 0),
            },
            "audio_setting": {
                "sample_rate": params.get("sample_rate", 32000),
                "bitrate": 128000,
                "format": params.get("audio_format", "mp3"),
                "channel": 1,
            },
        }

        emotion = str(params.get("emotion", "")).strip()
        if emotion and emotion != "auto":
            body["voice_setting"]["emotion"] = emotion  # type: ignore

        language_boost = str(params.get("language_boost", "")).strip()
        if language_boost:
            body["language_boost"] = language_boost

        request_text = str(text)
        try:
            async with self.session.post(
                self.tts_url, json=body, headers=self._headers(json_content=True)
            ) as resp:
                data = await resp.json()
                base_resp = data.get("base_resp", {})
                status_code = base_resp.get("status_code", -1)

                if status_code != 0:
                    error_msg = base_resp.get("status_msg", "未知错误")
                    logger.error(f"[MiniMax] TTS 请求失败: {status_code} - {error_msg}")
                    return MiniMaxResult(
                        ok=False,
                        error=f"MiniMax API错误({status_code}): {error_msg}",
                        text=request_text,
                    )

                audio_hex = data.get("data", {}).get("audio", "")
                if not audio_hex:
                    return MiniMaxResult(
                        ok=False,
                        error="MiniMax API 返回空音频数据",
                        text=request_text,
                    )

                audio_bytes = bytes.fromhex(audio_hex)
                return MiniMaxResult(
                    ok=True,
                    data=audio_bytes,
                    text=request_text,
                )

        except ClientError as e:
            logger.error(f"[HTTP] TTS 请求失败: {e}")
            return MiniMaxResult(False, error=str(e), text=request_text)
        except Exception as e:
            logger.exception(f"[HTTP] TTS 未知异常")
            return MiniMaxResult(False, error=str(e), text=request_text)

    async def upload_file(
        self,
        file_path: str,
        purpose: str = "voice_clone",
    ) -> tuple[int | None, str]:
        """
        上传音频文件

        :param file_path: 本地音频文件路径
        :param purpose: 上传用途，voice_clone 或 prompt_audio
        :return: (file_id, error_msg)
        """
        try:
            with open(file_path, "rb") as f:
                form = FormData()
                form.add_field("purpose", purpose)
                form.add_field(
                    "file",
                    f,
                    filename=os.path.basename(file_path),
                )

                async with self.session.post(
                    self.upload_url,
                    headers=self._headers(),
                    data=form,
                ) as resp:
                    data = await resp.json()
                    file_id_raw = data.get("file", {}).get("file_id")
                    if file_id_raw is None:
                        return None, f"上传失败: {data}"
                    return int(file_id_raw), ""

        except Exception as e:
            logger.exception(f"[HTTP] 文件上传异常")
            return None, str(e)

    async def voice_clone(
        self,
        file_id: int,
        voice_id: str,
        *,
        model: str = "speech-02-hd",
        text: str = "",
        clone_prompt: dict | None = None,
    ) -> tuple[str | None, str]:
        """
        音色快速复刻

        :param file_id: 待复刻音频的 file_id
        :param voice_id: 自定义的音色 ID
        :param model: 合成试听音频使用的语音模型
        :param text: 试听文本
        :param clone_prompt: 示例音频信息 {"prompt_audio": file_id, "prompt_text": "..."}
        :return: (demo_audio_url, error_msg)
        """
        body: dict[str, object] = {
            "file_id": file_id,
            "voice_id": voice_id,
            "model": model,
        }

        if text:
            body["text"] = text

        if clone_prompt:
            body["clone_prompt"] = clone_prompt

        try:
            async with self.session.post(
                self.clone_url,
                json=body,
                headers=self._headers(json_content=True),
            ) as resp:
                data = await resp.json()
                base_resp = data.get("base_resp", {})
                status_code = base_resp.get("status_code", -1)

                if status_code != 0:
                    error_msg = base_resp.get("status_msg", "未知错误")
                    logger.error(
                        f"[MiniMax] 音色克隆失败: {status_code} - {error_msg}"
                    )
                    return None, f"音色克隆失败({status_code}): {error_msg}"

                demo_audio = data.get("demo_audio", "")
                return demo_audio, ""

        except Exception as e:
            logger.exception(f"[HTTP] 音色克隆异常")
            return None, str(e)

    async def download_audio(self, url: str) -> bytes | None:
        """
        下载音频文件
        """
        try:
            async with self.session.get(url) as resp:
                if resp.status != 200:
                    logger.error(f"[HTTP] 下载音频失败: HTTP {resp.status}")
                    return None
                return await resp.read()
        except Exception as e:
            logger.error(f"[HTTP] 下载音频异常: {e}")
            return None
