"""课标核查的命令行版：MCP 没连上时用，工具名、参数、返回都和 MCP 一样（直接调 server.py 里同一批函数）。
用法：python 查课标.py <工具名> '<JSON 参数>'
  工具名：curriculum_list_sources / curriculum_search / curriculum_get_section / curriculum_find_evidence / curriculum_import_document / curriculum_delete_source
  例：python 查课标.py curriculum_search '{"query": "勾股定理", "subject": "数学"}'"""
import json, os, sys
os.environ.setdefault('CURRICULUM_IMPORT_WAIT', '3600')   # 命令行导入就等它做完
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as S

if len(sys.argv) < 2 or not sys.argv[1].startswith('curriculum_'): sys.exit(__doc__)
fn = getattr(S, sys.argv[1], None)
if fn is None: sys.exit(f'没有工具 {sys.argv[1]}\n' + __doc__)
print(fn(fn.__annotations__['params'](**json.loads(sys.argv[2] if len(sys.argv) > 2 else '{}'))))
