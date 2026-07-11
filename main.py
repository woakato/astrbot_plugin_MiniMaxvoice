import base64
import os
import random
import uuid
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star
from astrbot.core import AstrBotConfig
from astrbot.core.message.components import File, Plain, Record
from astrbot.core.platform import AstrMessageEvent
from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path

from .core.client import MiniMaxClient, MiniMaxResult
from .core.config import PluginConfig
from .core.emotion import EmotionJudger
from .core.local_data import LocalDataManager
from .core.service import MiniMaxService
from .core.voice import VoiceManager


class MiniMaxVoicePlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.cfg = PluginConfig(config, context)
        self.local_data = LocalDataManager(self.cfg)
        self.voice_mgr = VoiceManager(self.cfg)
        self.client = MiniMaxClient(self.cfg)
        self.judger = EmotionJudger(self.cfg)
        self.service = MiniMaxService(self.cfg, self.client, self.local_data)

    async def initialize(self):
        if not self.cfg.enabled:
            return

        if not self.cfg.api.api_key:
            logger.warning("MiniMax API Key 未设置，请在插件配置中填写 api_key")
            return

        auth_desc = "Token Plan 订阅模式" if self.client.is_token_plan else "按量计费模式"
        logger.info(f"MiniMax 语音插件已启用 ({auth_desc})")

        # 自动执行音色克隆
        if self.cfg.clone_settings.auto_clone:
            try:
                await self._auto_clone_from_config()
            except Exception as e:
                logger.error(f"自动克隆失败，但不影响插件加载: {e}")
                logger.exception("自动克隆异常详情:")

    def _apply_cloned_voice_id(self, voice_id: str):
        """克隆成功后，将音色ID自动填入配置项"""
        changed = False

        # 确保 default_params 是 dict（防止配置文件损坏）
        if not isinstance(self.cfg.default_params, dict):
            self.cfg.default_params = {}

        # 1. 填入 default_params.voice_id
        if self.cfg.default_params.get("voice_id") != voice_id:
            self.cfg.default_params["voice_id"] = voice_id
            changed = True

        # 2. 添加到 voice_storage（按 voice_id 去重）
        existing_ids = {e.voice_id for e in self.voice_mgr.entries}
        if voice_id not in existing_ids:
            new_entry = {
                "name": f"克隆_{voice_id}",
                "keywords": [],
                "voice_id": voice_id,
                "emotion": "",
                "speed": 1.0,
                "vol": 1.0,
                "pitch": 0,
            }
            self.voice_mgr.add_entry([new_entry])
            # add_entry 内部已调用 save_config
        elif changed:
            self.cfg.save_config()

        if changed:
            logger.info(
                f"已将克隆音色ID '{voice_id}' 自动填入配置 "
                f"(default_params.voice_id)"
            )

    def _resolve_audio_path(self, raw_path: str) -> str | None:
        """将配置中的音频文件路径解析为可用的绝对路径。

        AstrBot 的 file 类型配置项保存的是相对路径，形如
        ``files/clone_audio_files/xxx.wav``，实际文件存储在
        ``data/plugins_data/{plugin_name}/`` 下。
        """
        if not raw_path:
            return None

        p = raw_path.replace("\\", "/").strip()

        # 已经是绝对路径且存在
        if os.path.isabs(p) and os.path.isfile(p):
            return p

        # 尝试相对于插件数据目录解析（AstrBot file 配置的标准存储位置）
        if p.startswith("files/"):
            base = Path(get_astrbot_plugin_data_path()) / self.cfg._plugin_name
            candidate = base / p
            if candidate.is_file():
                return str(candidate)

        # 尝试相对于当前工作目录解析
        if os.path.isfile(p):
            return os.path.abspath(p)

        # 尝试相对于插件目录解析
        candidate = self.cfg.plugin_dir / p
        if candidate.is_file():
            return str(candidate)

        return None

    async def _auto_clone_from_config(self):
        """从配置中上传的音频文件自动执行音色克隆"""
        voice_id = self.cfg.clone_settings.voice_id.strip()
        if not voice_id:
            return

        audio_files = self.cfg.clone_audio_files or []
        if not audio_files:
            return

        # 查找第一个存在的音频文件
        audio_path = None
        for f in audio_files:
            resolved = self._resolve_audio_path(f)
            if resolved:
                audio_path = resolved
                break

        if not audio_path:
            logger.warning(
                f"克隆音频文件不存在，跳过自动克隆。已配置的路径: {audio_files}"
            )
            return

        logger.info(f"开始自动克隆音色，voice_id={voice_id}, audio={audio_path}")

        # 上传音频文件
        file_id, err = await self.client.upload_file(audio_path, "voice_clone")
        if err:
            logger.error(f"自动克隆 - 音频上传失败: {err}")
            return

        # 调用音色克隆接口
        params = self.cfg.default_params if isinstance(self.cfg.default_params, dict) else {}
        model = params.get("model", "speech-02-hd")
        demo_text = "你好，这是自动克隆的音色试听。"
        clone_prompt = None
        prompt_text = self.cfg.clone_settings.prompt_text.strip()
        if prompt_text:
            # 上传示例音频（从单独的 prompt_audio_files 中获取）
            prompt_audio_files = self.cfg.prompt_audio_files or []
            prompt_audio_path = None
            for pf in prompt_audio_files:
                resolved = self._resolve_audio_path(pf)
                if resolved:
                    prompt_audio_path = resolved
                    break

            if prompt_audio_path:
                prompt_file_id, prompt_err = await self.client.upload_file(
                    prompt_audio_path, "prompt_audio"
                )
                if prompt_err:
                    logger.warning(f"自动克隆 - 示例音频上传失败: {prompt_err}")
                else:
                    clone_prompt = {
                        "prompt_audio": prompt_file_id,
                        "prompt_text": prompt_text,
                    }
            else:
                logger.warning(
                    "自动克隆 - 已填写示例音频文本但未找到示例音频文件，跳过 clone_prompt"
                )

        demo_url, err = await self.client.voice_clone(
            file_id,
            voice_id,
            model=model,
            text=demo_text,
            clone_prompt=clone_prompt,
        )

        if err:
            logger.error(f"自动克隆失败: {err}")
            return

        logger.info(f"音色克隆成功！voice_id={voice_id}")

        # 自动将克隆结果填入配置
        self._apply_cloned_voice_id(voice_id)

        # 下载试听音频
        if demo_url:
            demo_data = await self.client.download_audio(demo_url)
            if demo_data:
                demo_filename = f"clone_demo_{voice_id}_{uuid.uuid4().hex[:8]}.mp3"
                demo_path = self.local_data.audio_dir / demo_filename
                demo_path.write_bytes(demo_data)
                logger.info(f"试听音频已保存: {demo_path}")

    async def terminate(self):
        await self.client.close()

    @staticmethod
    def _to_record(res: MiniMaxResult) -> Record:
        if res.file_path:
            try:
                return Record.fromFileSystem(res.file_path)
            except Exception:
                logger.warning(f"无法读取文件：{res.file_path}, 已忽略")
                pass

        if not res.data:
            raise ValueError("无法获取结果数据")

        b64 = base64.urlsafe_b64encode(res.data).decode()
        return Record.fromBase64(b64)

    async def _get_voice_params(
        self, event: AstrMessageEvent, text: str
    ) -> dict | None:
        entry = None

        if self.cfg.judge.enabled_llm:
            labels = self.voice_mgr.get_names()
            emotion = await self.judger.judge_emotion(event, text=text, labels=labels)
            if emotion:
                entry = self.voice_mgr.get_entry(emotion)

        if entry is None:
            entry = self.voice_mgr.match_entry(text)

        return entry.to_params() if entry else None

    @filter.on_decorating_result(priority=14)
    async def on_decorating_result(self, event: AstrMessageEvent):
        """消息入口"""
        if not self.cfg.enabled:
            return
        cfg = self.cfg.auto

        result = event.get_result()
        if not result:
            return
        chain = result.chain
        if not chain:
            return
        if cfg.only_llm_result and not result.is_llm_result():
            return
        if random.random() > cfg.tts_prob:
            return

        # 收集所有Plain文本片段
        plain_texts = []
        for seg in chain:
            if isinstance(seg, Plain):
                plain_texts.append(seg.text)

        # 仅允许只含有Plain的消息链通过
        if len(plain_texts) != len(chain):
            return

        # 合并所有Plain文本
        combined_text = "\n".join(plain_texts)

        # 仅允许一定长度以下的文本通过
        if len(combined_text) > cfg.max_msg_len:
            return

        params = await self._get_voice_params(event, combined_text)
        res = await self.service.inference(combined_text, extra_params=params)
        if not bool(res):
            return
        chain.clear()
        chain.append(self._to_record(res))

    @filter.command("mm说", alias={"minimax说", "MM说"})
    async def on_say(self, event: AstrMessageEvent):
        """mm说 <内容>, 直接调用MiniMax合成语音"""
        if not self.cfg.enabled:
            return

        text = event.message_str.partition(" ")[2]
        res = await self.service.inference(text)

        if not bool(res):
            yield event.plain_result(res.error)
            return

        yield event.chain_result([self._to_record(res)])

    @filter.command("mm试听", alias={"minimax试听", "MM试听"})
    async def on_preview(self, event: AstrMessageEvent):
        """mm试听 <voice_id> [text], 试听指定音色"""
        if not self.cfg.enabled:
            return

        args = event.message_str.partition(" ")[2]
        parts = args.split(maxsplit=1)
        voice_id = parts[0].strip() if parts else ""
        text = parts[1].strip() if len(parts) > 1 else "你好，这是试听音频。"

        if not voice_id:
            yield event.plain_result(
                "请提供音色ID，例如: mm试听 male-qn-qingse 你好世界"
            )
            return

        res = await self.service.inference(text, extra_params={"voice_id": voice_id})

        if not bool(res):
            yield event.plain_result(res.error)
            return

        yield event.chain_result([self._to_record(res)])

    @filter.command("mm克隆", alias={"minimax克隆", "MM克隆"})
    async def on_clone(self, event: AstrMessageEvent):
        """mm克隆 <voice_id>, 从附带的音频文件或配置中上传的音频克隆音色"""
        if not self.cfg.enabled:
            return

        args = event.message_str.partition(" ")[2].split()
        voice_id = args[0] if args else ""

        # 如果未提供 voice_id，尝试使用配置中的 voice_id
        if not voice_id:
            voice_id = self.cfg.clone_settings.voice_id.strip()

        if not voice_id:
            yield event.plain_result(
                "请提供自定义音色ID，例如: mm克隆 MyVoice001\n"
                "voice_id 规则: 长度8~256, 首字符为字母, 仅含字母/数字/-/_\n"
                "也可在插件配置的 clone_settings.voice_id 中预先填写"
            )
            return

        # 优先从消息中查找音频文件
        audio_path = None
        for comp in event.get_messages():
            if isinstance(comp, Record):
                try:
                    audio_path = await comp.convert_to_file_path()
                except Exception as e:
                    logger.error(f"获取音频文件失败: {e}")
                break
            elif isinstance(comp, File):
                try:
                    audio_path = await comp.get_file()
                except Exception as e:
                    logger.error(f"获取文件失败: {e}")
                break

        # 如果消息中没有音频，尝试使用配置中上传的音频
        if not audio_path:
            config_audio_files = self.cfg.clone_audio_files or []
            for f in config_audio_files:
                resolved = self._resolve_audio_path(f)
                if resolved:
                    audio_path = resolved
                    break

        if not audio_path:
            yield event.plain_result(
                "请附带一段音频文件用于音色克隆，或在插件配置中上传音频文件\n"
                "要求: 10秒~5分钟, mp3/m4a/wav格式, 不超过20MB"
            )
            return

        yield event.plain_result("正在上传音频并克隆音色，请稍候...")

        # 上传音频文件
        file_id, err = await self.client.upload_file(audio_path, "voice_clone")
        if err:
            yield event.plain_result(f"音频上传失败: {err}")
            return

        # 调用音色克隆接口
        demo_text = "你好，这是我的克隆音色试听。"
        params = self.cfg.default_params if isinstance(self.cfg.default_params, dict) else {}
        model = params.get("model", "speech-02-hd")

        # 如果配置了示例音频文本，上传示例音频
        clone_prompt = None
        prompt_text = self.cfg.clone_settings.prompt_text.strip()
        if prompt_text:
            # 从单独的 prompt_audio_files 中获取示例音频
            prompt_audio_files = self.cfg.prompt_audio_files or []
            prompt_audio_path = None
            for pf in prompt_audio_files:
                resolved = self._resolve_audio_path(pf)
                if resolved:
                    prompt_audio_path = resolved
                    break

            if prompt_audio_path:
                prompt_file_id, prompt_err = await self.client.upload_file(
                    prompt_audio_path, "prompt_audio"
                )
                if prompt_err:
                    logger.warning(f"示例音频上传失败: {prompt_err}")
                else:
                    clone_prompt = {
                        "prompt_audio": prompt_file_id,
                        "prompt_text": prompt_text,
                    }
            else:
                logger.warning(
                    "已填写示例音频文本但未找到示例音频文件，跳过 clone_prompt"
                )

        demo_url, err = await self.client.voice_clone(
            file_id,
            voice_id,
            model=model,
            text=demo_text,
            clone_prompt=clone_prompt,
        )

        if err:
            yield event.plain_result(err)
            return

        # 自动将克隆结果填入配置
        self._apply_cloned_voice_id(voice_id)

        if not demo_url:
            yield event.plain_result(
                f"音色克隆成功！音色ID: {voice_id}\n"
                "已自动填入配置，无需手动填写\n"
                "（无试听音频返回，请手动测试）"
            )
            return

        # 下载试听音频
        demo_data = await self.client.download_audio(demo_url)
        if demo_data:
            demo_filename = f"clone_demo_{voice_id}_{uuid.uuid4().hex[:8]}.mp3"
            demo_path = self.local_data.audio_dir / demo_filename
            demo_path.write_bytes(demo_data)

            yield event.chain_result([
                Plain(f"音色克隆成功！音色ID: {voice_id}\n"
                      "已自动填入 default_params.voice_id 和音色参数配置"),
                Record.fromFileSystem(str(demo_path)),
            ])
        else:
            yield event.plain_result(
                f"音色克隆成功！音色ID: {voice_id}\n"
                "已自动填入配置，无需手动填写\n"
                "（试听音频下载失败）"
            )

    @filter.llm_tool()
    async def mm_tts(self, event: AstrMessageEvent, message: str = ""):
        """
        用语音输出要讲的话
        Args:
            message(string): 要讲的话
        """
        try:
            params = await self._get_voice_params(event, message)
            res = await self.service.inference(message, extra_params=params)
            if not bool(res):
                return res.error
            seg = self._to_record(res)
            await event.send(event.chain_result([seg]))
        except Exception as e:
            return str(e)
