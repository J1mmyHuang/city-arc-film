# CityArcFilm · 城市圆弧短片

**让城市本身长出一条弧。** 先找到在当地成立的形状和动作，再决定在哪里切。可以从零构思，也可以给已有影片做一处可回退的修订。

这是一个 [Agent Skill](skills/city-arc-film/SKILL.md)，配套离线工具处理分镜、逐帧对位、低分辨率合成和复核。它不会用城市名批量套模板，也不会从一句提示词自动得到真实城市素材。

## 交给 Agent

把整个 [`skills/city-arc-film`](skills/city-arc-film) 目录复制到支持 Agent Skills 的宿主技能目录下，保持目录名和相对路径；不要只复制 SKILL.md。也可直接让编程 Agent 在当前仓库读取该文件并以它为工作流程。

> 用 $city-arc-film 给一座港城设计 18 秒横版短片。先查清港口哪座设施真正有辨识度，再给我两个转场小样。只做低分预览。

> 用 $city-arc-film 修订现有工程。只改 dial 这段的镜头运动，保留时长和声音。给我修改前后相邻四帧和改动范围，不覆盖旧版。

## 跑一遍独立演示

从仓库根目录执行。清单与分镜只需 Python 3.10+ 标准库。视频操作另需 FFmpeg 6+（含 libx264、AAC、PNG）及 ffprobe。**只有 demo.py** 需要 Pillow 9.1+。工具不联网、不安装依赖、不覆盖输出。重复试跑请换新目录。

```sh
S=skills/city-arc-film
python3 "$S/scripts/arc.py" check "$S/assets/tidelock.json"
python3 "$S/scripts/demo.py" work/tide
python3 "$S/scripts/arc.py" seams work/tide/film.json work/tide/preview.mp4 work/tide/cuts.png
python3 "$S/scripts/arc.py" inspect work/tide/preview.mp4 work/tide/overview.png
```

虚构潮港「汐屿」的 **日轮 → 验潮仪 → 石闸**。脚本生成原创程序图形、合成音、三段独立镜头、`film.json`、`sheet.csv` 和 6 秒、144 帧的 `preview.mp4`。打开 `cuts.png`，每行中间两格分别是旧镜最后一帧、新镜第一帧。这个样片验证工作流，不是成片审美标准。

## 把它用在已有项目

先读[分镜与文件格式](skills/city-arc-film/references/manifest.md)，为现有剪辑登记原始帧率、镜头源区间、片长和授权。以下命令继续使用上面生成的工程：

```sh
S=skills/city-arc-film
T=work/tide
python3 "$S/scripts/arc.py" revise "$T/film.json" "$T/v2.json" --shots dial --intent "改变照明，保留切点"
# 另存修改后的等长镜头，把 v2.json 里该镜头的 asset.path 指向新文件。
python3 "$S/scripts/arc.py" check "$T/v2.json" --files
python3 "$S/scripts/arc.py" preview "$T/v2.json" "$T/v2.mp4"
python3 "$S/scripts/arc.py" compare "$T/v2.json" "$T/preview.mp4" "$T/v2.mp4"
python3 "$S/scripts/arc.py" audit "$T/v2.json" "$T/v2.mp4"
```

**修改范围与画面变化是两件事。** 前者核对帧表、素材哈希和原始文件；后者逐帧比较两个视频，超过阈值的锁定区差异会报错。若跳过注释中的实拍、建模或渲染步骤，`review_unseen` 会提示未观察到明显变化。抽样、转码误差、细小动作和局部修饰都要人眼复核。

- [导演与节奏](skills/city-arc-film/references/direction.md)：参考片拆解、地域辨识、匹配剪辑、动势与声音。
- [制作与修订](skills/city-arc-film/references/production.md)：Blender、图形或实拍路线，版本保护与交付。
- [命令与限制](skills/city-arc-film/references/manifest.md)：固定帧率、镜头源裁切、授权、检查与失败处理。
- [设计参考](docs/sources.md)：公开项目的启发与差异。未打包第三方素材。

合成器只连接**已完成**的镜头和一条预混音轨，不会生成城市模型、自动抠图、烧录字幕或代替调色、肖像与许可审核。只输出短边不超过 540、长边不超过 1280 的预览，母版由原制作工程在确认后另行渲染。不要将未获公开授权的客户工程、参考片或媒体提交至仓库。

## 测试

```sh
python3 -m unittest discover -s tests -v
```

回归测试只使用独立虚构数据。没有媒体依赖时将跳过媒体集成测试；这不代表视频验证通过。

原始代码和文档沿用本仓库 [MIT 许可证](LICENSE)。引用来源与用户素材的权利不随仓库许可证转移。
