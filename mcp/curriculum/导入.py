"""往课标核查资料库里导入资料（命令行版；MCP 里也有同样的导入工具）。
用法：
  python 导入.py --预装北大             预装北大 K12-KGraph（人教版数理化生 48 册）
  python 导入.py <文件> --名称 "香港初中科学课程框架 2025" [--类型 课纲] [--学科 物理] [--学段 初中] [--年级 …] [--版本 …]
  python 导入.py --列出 | --删除 <名称或id>
  python 导入.py --补向量             给还没有向量的条目算语义向量（没有 key 时导入的资料，有 key 后补）
资料库：环境变量 CURRICULUM_DB；没设的，老师导入过资料就用 ~/教学视频/课标资料/，否则用本目录的 资料库/（导入、删除时先复制到老师文件夹）"""
import argparse, json, os, time
from pathlib import Path
from 资料库 import 资料库, 库目录, 要写的库

HERE = Path(__file__).resolve().parent
DB = 库目录()
ap = argparse.ArgumentParser()
ap.add_argument('文件', nargs='?'); ap.add_argument('--名称'); ap.add_argument('--类型', default='教材')
for k in ('学科', '学段', '年级', '版本'): ap.add_argument(f'--{k}')
ap.add_argument('--预装北大', action='store_true'); ap.add_argument('--补向量', action='store_true'); ap.add_argument('--列出', action='store_true'); ap.add_argument('--删除')
a = ap.parse_args(); K = 资料库(DB); t = time.time()
if a.删除 or a.文件: K = 要写的库(K)   # 老师的导入、删除写进老师文件夹；预装、补向量是维护随包的库
if a.补向量: print(f'补了 {K.fill_vectors(progress=True)} 条的向量')
elif a.预装北大:
    for n, c in K.import_k12kgraph(HERE.parent.parent / '参考资料' / 'K12-KGraph'): print(f'{n}：{c} 条')
elif a.删除: print(f'删掉 {K.delete(a.删除)} 条')
elif a.列出:
    for s in K.sources(): print(s)
else:
    if not a.文件 or not a.名称: ap.error('要给文件和 --名称')
    print(json.dumps(K.import_document(a.名称, a.类型, 文件=a.文件, 学科=a.学科, 学段=a.学段, 年级=a.年级, 版本=a.版本), ensure_ascii=False, indent=1))
print(f'用时 {time.time() - t:.1f} 秒；资料库 {K.path}（{sum(f.stat().st_size for f in K.path.rglob("*") if f.is_file()) / 1e6:.0f} MB）')
