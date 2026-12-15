# 清单与命令

完整例子：[tidelock.json](../assets/tidelock.json)。用 `S` 表示技能目录，`T` 表示项目目录。以下命令从仓库根目录运行；安装后改为实际路径。

## 结构

UTF-8 JSON，帧从 0 起算，区间左闭右开。相对路径以清单所在目录为根，只接受项目内的本地文件和正斜杠。清单不执行代码。

| 字段 | 约定 |
|---|---|
| schema / city | 整数 1；项目名或城市名 |
| fps / size | 文本帧率如 `"24"` 或 `"30000/1001"`；[宽, 高]，均为偶数 |
| total_frames | 正整数，必须等于全部镜头的 frames 总和。秒数用累计帧数除以帧率，勿逐镜取整 |
| match_tolerance | 默认 0.025，范围 0…0.25。三对归一化坐标中最大的欧氏距离阈值，非像素数 |
| audio | 贯穿全片的一条已混合音频素材记录；刻意静音填 null，镜头内音频不会混入 |
| extras | 可选，依赖素材记录数组，如贴图、字体、标志和模型。软件内部链接需另查 |
| shots | 按时间顺序排列，不承担自动重排或补帧 |
| revision | 由 revise 创建，记录基线文件名及 SHA-256、原素材哈希、意图和可修改镜头。仅用于防误改，不是签名认证 |

每个镜头用唯一 `id`（英数、短线、下划线）、正整数 `frames`、可选非负整数 `source_in`（源文件起始帧，默认 0），以及 `asset`。写明 `subject` 主体、`local` 地方细节、`evidence` 核实依据、`action` 动作、`join` 接入方式和 `reason` 理由。首镜用 open，其余用 match / cut / occlusion / sound。match 要前镜 exit 和本镜 entry：同向的三个非共线 [x,y] 点，均在 [0,1]。其余按需省略。

素材记录示例：

```json
{"path":"media/arch.mov","rights":"original","source":"自制三维镜头；授权记录见本项目台账","credit_required":false}
```

`rights` 可用 original（原创）、approved（获准使用）、licensed（按许可使用）。`source` 填真实依据，例如创作者、来源、许可名称与版本、核实日期和授权范围。需要署名时将 `credit_required` 设为 true，并在 `credit` 填完整署名。工具只汇总登记项，不会鉴别权属、烧录或核实署名。未获许可的参考只留在分析笔记，不登记为可用素材。

支持常见本地视频 mp4、mov、mkv、webm、m4v 和音频 wav、flac、m4a、mp3、aac、ogg；具体解码能力取决于本机 FFmpeg。清单不是通用工程打包器。未列入的依赖另做台账和复开检查。

## 命令

```sh
S=skills/city-arc-film
T=work/tide
# 可选：只在全新目录生成独立样例。真实工程直接指定自己的 T。
python3 "$S/scripts/demo.py" "$T"
python3 "$S/scripts/arc.py" inspect "$T/preview.mp4" "$T/look.png"
python3 "$S/scripts/arc.py" check "$T/film.json" --files
python3 "$S/scripts/arc.py" sheet "$T/film.json" "$T/board.csv"
python3 "$S/scripts/arc.py" preview "$T/film.json" "$T/check.mp4"
python3 "$S/scripts/arc.py" audit "$T/film.json" "$T/check.mp4"
python3 "$S/scripts/arc.py" seams "$T/film.json" "$T/check.mp4" "$T/join.png" --to dial
python3 "$S/scripts/arc.py" revise "$T/film.json" "$T/edit.json" --shots dial --intent "仅改运镜"
# 在 edit.json 中把已修改的镜头指向新素材，再检查、预览和比较
python3 "$S/scripts/arc.py" check "$T/edit.json" --files
python3 "$S/scripts/arc.py" preview "$T/edit.json" "$T/edit.mp4"
python3 "$S/scripts/arc.py" compare "$T/edit.json" "$T/check.mp4" "$T/edit.mp4"
```

- `inspect` 生成最多九个等帧距定位格，JSON 输出按行从左到右的实际帧号。不能凭九帧判断整片节奏。
- `check` 不传 `--files` 只检查清单结构、帧数、对位和登记。修订版仍需要同目录基线清单。带参数时核验路径、文件存在和修订基线素材哈希。格式与解码另查。
- `sheet` 写出 CSV；`preview` 逐镜读取指定区间，条目必须有足够的帧，画幅与平均帧率要匹配。输入须事先转为恒定帧率。工具不自动缩放、变速、套转场、补静帧或重混声轨。短边上限 540、长边上限 1280。重新编码 H.264 / 可选 AAC，复核通过才写新文件。
- 预览要求镜头使用一致的 SDR 矩阵、原色和传递特性，保留已有标签（如 BT.709）。全范围 YUV 先实际换算为限幅，再标记输出；未标注的色彩属性保持未指定，不从分辨率猜测。混杂标签、HDR 或不支持的色彩属性请先在原工程统一。
- `audit` 逐帧解码，核对尺寸、平均帧率、帧数、音轨有无和时长。同时核对音轨的起点、播放区间和实际解码样本。音长容差为一帧或 50 ms 中的较大值，起点容差取二者中的较小值。仅在播放时长可核对时允许末尾多出至多一个 1024 样本 AAC 编码块的填充，不放宽实际播放时长。按 64×36 灰度平均绝对差 ≥0.5 计变化帧对；连续平静半秒触发复核。静物、指针等细动作会报警，噪点也可能误报有运动。只核技术属性，不评美学或口型同步。
- `seams` 每行显示 t−2、t−1、t、t+1，t 为接镜首帧；边界不足时重复最近一帧。默认 1–24 个切口，长片用 `--to` 逐个看。
- `revise` 先保护原始媒体与分镜。允许多个镜号（`--shots id1 id2`），只能改变入选镜头的内容，不可改顺序、总时长、分镜帧数或声轨。不修改任何媒体；新镜头必须另存，不改原文件。
- `compare` 对两版的同帧 96×54 RGB 样本计算平均绝对差，默认 `--threshold 2.5`（每通道 0…255）。锁定镜头超阈值即失败；`changes` 是每个镜头首末差异的外包区间，不代表中间每帧都变了。`review_unseen` 表示未发现明显变化，需查局部。它不检验音轨、精细纹理、时间戳或原片身份，先分别做 audit。使用同规格导出的两条片；大范围重新编码时先做无改动重压对照。保留原阈值与差异帧，避免靠放宽阈值隐藏问题。

CLI 正常时以 JSON 输出，校验失败非零退出；FFmpeg 的诊断也可能出现在标准错误中。输出文件不可已存在。保存可复现的输入和失败帧再重试，不要清空或覆盖上版。
