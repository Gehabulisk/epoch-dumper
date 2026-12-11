# EPOCH / EPOCH2 OBB 提取脚本

仅依赖 Python 标准库 + Pillow（DDS→PNG 解码用）。

## 文件

- `epoch_pkg.py` — UE3 包解析器（纯手逆的格式）
  - 外层容器：`[TAG c1832a9e][ver 0x20000][totalComp][totalRaw][N×(comp,raw)][各块 zlib/deflate 流]`
  - 内层包：名字表 FString 链（含 4-8 字节错位尾巴）、导入表 7 字段×28B、导出表**变长字段**——用不变量 `off_i == off_{i-1}+size_{i-1}` 逐记录扫描定位（不同包字段数 10~18 不等，存在 +1 位移记录；LOC 包 size 可为 0）
  - 入口：`parse(path) -> (body, names, imports, exports)`；`logical(path)` 负责把多单元 Map 包的字段值平移回 body 坐标
- `extract.py` — 总提取器（本目录 out/ 即由它生成）
  - SoundNodeWave/SoundWave 负载 → 按 RIFF/OggS 魔数抽出完整 wav/ogg
  - StaticMesh/SkeletalMesh/AnimSet/AnimSequence 负载 → 原始对象 blob
  - `*_DXT.tfc`：每块 = 纹理 mip 链拆散的小→大各 mip；`group_mips` 重组 → 按 DXT1/DXT5 链长精确反解 2 的幂分辨率 → DDS（全 mip）+ PNG（mip0）
  - ETC/PVRTC/ATITC 变体只存重组后的原始链 .bin（分辨率/格式记在 manifest）
  - Music/*.mp3 → audio/music/
  - manifest/exports.csv：每个导出对象一行（包、对象名、类、大小、偏移）

## 用法

```sh
python -I -B extract.py           # 解 epoch1（源: work/epoch1/obb_dir/extracted）
python -I -B extract.py epoch2    # 解 epoch2（源: work/epoch2/obb_x）
```

路径、类名过滤都在 extract.py 顶部 `run(game, root, outroot)` 调用处改。
2048² 的纯 Python PNG 编码较慢：两遍全量约各 20~40 分钟，属正常。

## 反解时踩过的坑（改代码前先看）

- 表字段一律 +1 错位（"None\0" FString 是 5 字节）；Map 包还叠加基址平移 `v' = v - NO + xc`
- 单容器包（UDKBase/Core/…）内部出现的 TAG 字节是假单元，split 时只认 f1∈{868,131072} 且整体取首个容器
- `chain_dims/size 判定传 len 不传 bytes`（int==bytes 永假，静默失配）
