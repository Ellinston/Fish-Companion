# 小鱼桌宠语音与识屏

本目录给 [dsh-pet-indesktop v4.3.4 Chat 版](https://github.com/MerZlin/dsh-pet-indesktop/tree/v4.3.4) 增加两种语音引擎、按键听写和全局语音对话，修复未打开聊天窗时的识屏记录丢失。无需另开网页或启动常驻服务。

## 在桌宠里使用

1. 右键桌宠，打开「设置 → 语音」。在「语音引擎」中选择服务，在其下方选择音色、填写对应服务的 API Key。点击「立即试听」会应用当前设置，调用所选服务，可能产生费用。最后点「保存并退出」。
2. 「朗读聊天回复」和「朗读识屏回复」分别控制，默认都关。无需开启整点报时。一次读最多 240 字，跳过代码块和链接。识屏朗读遵守免打扰。切换语音引擎也会影响报时等原有语音功能。
3. Windows 全局语音对话在「桌宠设置 → 互动 → 快捷键 → 语音对话」绑定，默认留空。可用 `Ctrl+Alt+Q`，保存后在任何程序里按一次开始录音，再按一次上传识别并自动发送，无需打开聊天窗或按回车。两种聊天界面都可用。小鱼用气泡显示状态和回复摘要，开启「朗读聊天回复」即可听到回答。要放弃录音，右键托盘图标选「取消语音输入」，或等 30 秒自动丢弃。识别中取消会忽略转写结果，已上传的音频无法撤回。已提交的聊天请求不会被取消。
4. 双栏「AI 对话」输入框旁点击「听写 F4」或按 F4 开始录音，再点一次或按 F4 结束并转写。文字插入光标处，检查后按 Enter 发送。录音期间按 Esc、隐藏聊天窗或达到 30 秒会丢弃本次录音。结束后按 Esc 只能放弃返回结果，已经发出的请求无法撤回。
5. 「看看屏幕」的观察结果以文字问答进入当前角色会话。双栏窗口还在生成上一条回答时，最多暂存最近 8 条识屏问答，结束后写入同一会话。清空、删除或切换会话时不会把暂存内容带进新对话。框选「问问肥鱼」仍使用原有独立浮窗，支持朗读。

## 四月的自然语气

在「桌宠设置 → 语音」选择「千问 Flash」和「四月（Maia）」，打开「朗读聊天回复」。「自然语气增强」默认开启，保存后对聊天回复和全局语音对话生效。关掉增强后恢复原来的朗读方式。识屏、报时和其他音色保持原样。

「情绪试听」提供日常、开心、安慰、好奇四个样例。无需开启聊天朗读。只有点击按钮才应用当前语音设置并试听，缓存未命中时可能产生合成费用。

[本地规则](extension/pet/fish_tone.py)参考本轮提问和回复。关心与安慰优先（0.94×），认真解释分层断句（0.98×），开心鼓励（1.05×）和好奇惊讶（1.03×）稍快，判断不明确时保持原速。只调整朗读副本的标点与播放速度，聊天气泡和历史记录保留原文。沿用原有的代码、链接过滤和 240 字上限。遇到数字、英文或引号等内容时，跳过额外的标点改写。

语气判断不调用网络，也不会把提问拼进合成文本。按实际朗读文本和音色复用缓存，每次未命中只向四月提交一次合成。若启用「失败自动回退」，备用引擎按原文和原速处理。播放时使用 Qt 可用的音高补偿，结束后恢复原速。实际语调仍取决于合成模型。

## 选择麦克风

在「桌宠设置 → 语音 → 语音输入 · 麦克风」查看当前设备。全局语音对话和聊天窗 F4 共用这个选项，保存后下次录音生效，不修改系统默认设备。

- 默认「自动选择」。每次开始录音时按设备名称判断，优先耳机，其次是内置麦克风阵列，再考虑其他输入。同级优先系统默认设备。跳过 ToDesk、Steam Streaming、立体声混音等已知虚拟输入。只剩虚拟设备时提示手动选择。
- 可指定一个设备，也可选「跟随系统默认」。指定的设备断开后不会改用其他麦克风。若录音中途设备断开，小鱼丢弃本段录音，下一次按键重新检查设备。
- 「检测音量」只在本机显示电平，最多 10 秒，切换页面或设备会停止。不保存音频，不调用识别或合成服务。
- 硅基流动听写和朗读音色独立。使用千问朗读可同时用硅基流动听写，无需切换到 CosyVoice。

## 选择服务

| 功能 | 模型 | 设置位置 |
| --- | --- | --- |
| 中文朗读 | 阿里云百炼北京地域 `qwen3-tts-flash` | 千问 Flash，可选四月（`Maia`，知性温柔）、苏瑶（`Serena`，温柔）或芊悦（`Cherry`，明快）。[官方试听](https://help.aliyun.com/zh/model-studio/qwen-tts-voice-list)和[接口](https://help.aliyun.com/zh/model-studio/qwen-tts-api) |
| 中文朗读 | 硅基流动 `FunAudioLLM/CosyVoice2-0.5B` | CosyVoice 2，建议先试听 Claire 和 Diana。[官方音色](https://docs.siliconflow.cn/docs/userguide/capabilities/text-to-speech)和[接口](https://docs.siliconflow.cn/docs/api/audio-speech-post) |
| 按键听写和语音对话 | 硅基流动 `FunAudioLLM/SenseVoiceSmall` | 沿用硅基流动凭据。选择其他朗读引擎时，展开「CosyVoice 2」填写即可。[接口](https://docs.siliconflow.cn/docs/api/audio-transcriptions-post) |

已有的小米、豆包等选项继续可用。费用请看[百炼价格表](https://help.aliyun.com/zh/model-studio/model-pricing)和[硅基流动价格表](https://www.siliconflow.cn/pricing)。

### 数据范围

- 聊天模型、百炼与硅基流动的密钥相互独立。新凭据沿用桌宠的系统钥匙串，失败时会提示。请勿提交密钥、日志或个人配置。
- 朗读会把回答文字交给选定语音引擎。自动回退开启时可能转交备用服务。只想用指定服务时请关掉「失败自动回退」。生成的音频沿用原有本地缓存。
- 录音保存在内存中，只有主动结束才会将录音上传到硅基流动。未配置凭据时不会启动录音。全局语音对话第二次按键即确认发送识别文字，沿用当前角色会话和聊天模型。需要先校对时可用聊天窗 F4 听写。
- 原有识屏可能把截图发给视觉模型。本扩展不扩大识屏白名单、不启用主动识屏、不接管键鼠。

## 从源码复现

在 Windows x64、Python 3.11 环境中，从本仓库根目录运行。脚本只接受干净的上游 v4.3.4 检出目录，固定提交 `5d56d291bab02f1400098b1765a34f3568a91739`。

```powershell
git clone --depth 1 --branch v4.3.4 https://github.com/MerZlin/dsh-pet-indesktop.git ../pet-source
python desktop/apply.py ../pet-source
python -m venv ../pet-venv
../pet-venv/Scripts/python.exe -m pip install -r ../pet-source/requirements.txt -c desktop/constraints.txt
Set-Location ../pet-source
$env:QT_QPA_PLATFORM = "offscreen"
../pet-venv/Scripts/python.exe -m pytest -q tests/test_fish_voice.py tests/test_fish_voice_chat.py tests/test_fish_mic.py tests/test_fish_tone.py
Remove-Item Env:QT_QPA_PLATFORM
```

打包沿用[上游 Windows 说明](https://github.com/MerZlin/dsh-pet-indesktop/blob/v4.3.4/docs/ONEDIR_PACKAGING.md)。先备份配置、退出正在运行的桌宠，确认帧序列素材已准备好。上游打包脚本会结束同名进程。本仓库只提供源码变更和测试，不含程序包、角色素材或任何个人数据。

- [应用脚本](apply.py) 和 [接入补丁](integration.patch) 负责连接设置页、聊天窗、识屏回调及原有语音通道。
- [语音服务](extension/pet/tts/fish_cloud.py)、[听写](extension/pet/chat/fish_dictation.py)、[全局语音对话](extension/pet/chat/fish_voice_chat.py)、[朗读](extension/pet/fish_speech.py) 是新增实现。
- [回归测试](extension/tests/test_fish_voice.py) 使用临时会话和模拟音频服务，无须真实密钥或麦克风。
- 上游部分遵守 [MIT 许可](LICENSE.upstream)。
- [验证记录](verification.md) 汇总了测试、打包检查和未验证范围。
