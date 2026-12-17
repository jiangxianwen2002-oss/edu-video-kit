"""课标核查的资料库：教材、课纲、讲义 →「资料 → 章 → 节 → 页 → 句子」，存在本地一个 SQLite 文件（资料库/资料库.sqlite，Python 自带，不用另装数据库）。
  读文件：只收 txt / md / 直接给的文本，按标题行切、按 <!-- 第N页 --> 记页码；PDF、Word、PPT、图片由调用的 agent 自己读，逐字抄成 md 再导入。
  查找：全文检索（SQLite FTS5 的 BM25，中文先用 jieba 切词）+ 语义向量（百炼 qwen3.7-text-embedding，numpy 直接算相似度）按名次融合（RRF），
        只按学科 / 学段 / 资料过滤，再交给重排模型（qwen3.7-text-rerank）。没有百炼 key 或设 CURRICULUM_CLOUD=0 时只用全文检索。
  做法和 12-01 横向对比里最准的 LanceDB 方案一样（见 项目决定.md）；12-17 为了轻便换成 SQLite。
  这是给个人用的本地库：要接学校、企业自己的检索系统，照着本类的方法（导入、删除、列资料、查找、查整节）另写一个实现，MCP 的工具不用动。"""
import json, os, re, sqlite3, sys, threading, time
from pathlib import Path

def 配置(键, 默认):
    """各 Skill 调的模型和服务统一写在 模型配置.json（见那个文件的「说明」），没写就用默认。"""
    import json as _json
    here = Path(__file__).resolve().parent
    cands = [os.environ.get('EDU_MODEL_CONFIG')] + [d / '模型配置.json' for d in (Path.cwd(), *Path.cwd().parents, here, *here.parents)]
    for f in cands:
        if f and Path(f).is_file():
            try: return _json.loads(Path(f).read_text(encoding='utf-8')).get(键, 默认)
            except Exception: return 默认
    return 默认

def 百炼key():
    kf = Path(配置('百炼key文件', '~/.dashscope_key')).expanduser()
    return os.environ.get('DASHSCOPE_API_KEY') or (kf.read_text(encoding='utf-8').strip() if kf.exists() else '')

import jieba, numpy as np

jieba.setLogLevel(60)
EMB_MODEL, RERANK_MODEL, DIM = 配置('检索向量模型', 'qwen3.7-text-embedding'), 配置('检索重排模型', 'qwen3.7-text-rerank'), 512
BAILIAN = 配置('百炼地址', 'https://dashscope.aliyuncs.com')
POOL = 40                      # 两路融合后交给重排的条数
RRF_K = 60                     # 名次融合的常数（和 LanceDB 的 RRFReranker 默认一样）

def tok(s: str) -> str:
    """jieba 切词（搜索引擎模式），空格隔开，给全文索引用；纯标点去掉"""
    return ' '.join(w for w in jieba.cut_for_search(str(s).lower()) if re.search(r'\w', w))

def as_text(x) -> str:
    """图谱里的字段有时是列表或字典，统一成文字"""
    if isinstance(x, dict): return '；'.join(as_text(v) for v in x.values() if v)
    if isinstance(x, (list, tuple)): return '；'.join(as_text(v) for v in x if v)
    return '' if x is None else str(x)

# ---------------- 百炼：向量和重排（没有 key 就跳过） ----------------
def api_key():
    if os.environ.get('CURRICULUM_CLOUD') == '0': return None
    return 百炼key() or None

def embed(texts: list) -> np.ndarray:
    """每段文字一个 512 维单位向量；10 段一批、8 批同时发"""
    import concurrent.futures as cf, requests
    def one(batch):
        for k in range(3):
            try:
                r = requests.post(f'{BAILIAN}/compatible-mode/v1/embeddings', timeout=60, headers={'Authorization': f'Bearer {api_key()}'},
                                  json={'model': EMB_MODEL, 'input': [t[:2000] or ' ' for t in batch], 'dimensions': DIM}).json()
                return [d['embedding'] for d in sorted(r['data'], key=lambda d: d['index'])]
            except Exception:
                if k == 2: raise
                time.sleep(2)
    with cf.ThreadPoolExecutor(8) as ex: out = [v for part in ex.map(one, [texts[i:i + 10] for i in range(0, len(texts), 10)]) for v in part]
    v = np.asarray(out, dtype=np.float32).reshape(-1, DIM)
    return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)

def rerank(query: str, docs: list) -> list:
    """重排模型给每段文字和 query 的相关度打分（0–1），按原顺序返回"""
    import requests
    r = requests.post(f'{BAILIAN}/api/v1/services/rerank/text-rerank/text-rerank', timeout=60, headers={'Authorization': f'Bearer {api_key()}'},
                      json={'model': RERANK_MODEL, 'input': {'query': query, 'documents': [d or ' ' for d in docs]}, 'parameters': {'top_n': len(docs), 'return_documents': False}}).json()
    sc = [0.0] * len(docs)
    for x in r['output']['results']: sc[x['index']] = x['relevance_score']
    return sc

# ---------------- 表结构 ----------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v INTEGER);
CREATE TABLE IF NOT EXISTS sources (id INTEGER PRIMARY KEY, 名称 TEXT UNIQUE, 类型 TEXT, 学科 TEXT, 学段 TEXT, 年级 TEXT, 版本 TEXT, 文件 TEXT,
                                    导入时间 TEXT, 条数 INTEGER DEFAULT 0, 状态 TEXT);
CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, 资料id INTEGER, 序号 INTEGER, 资料 TEXT, 类型 TEXT, 学科 TEXT, 学段 TEXT, 章 TEXT, 节 TEXT,
                                  页 INTEGER, 种类 TEXT, 名称 TEXT, 文本 TEXT, 外部id TEXT, 检索词 TEXT, 有向量 INTEGER DEFAULT 0, vector BLOB);
CREATE INDEX IF NOT EXISTS items_资料 ON items(资料id, 序号);
CREATE INDEX IF NOT EXISTS items_学科 ON items(学科, 学段);
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(检索词, content='items', content_rowid='id', tokenize='unicode61 remove_diacritics 0');
CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN INSERT INTO items_fts(rowid, 检索词) VALUES (new.id, new.检索词); END;
CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN INSERT INTO items_fts(items_fts, rowid, 检索词) VALUES ('delete', old.id, old.检索词); END;
CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE OF 检索词 ON items BEGIN
  INSERT INTO items_fts(items_fts, rowid, 检索词) VALUES ('delete', old.id, old.检索词); INSERT INTO items_fts(rowid, 检索词) VALUES (new.id, new.检索词); END;
"""
ICOLS = ['id', '资料', '类型', '学科', '学段', '章', '节', '页', '种类', '名称', '文本', '外部id']
SEL = ', '.join(f'i.{c}' for c in ICOLS)

def fts_query(words: str) -> str:
    """切好的词 → FTS5 查询：任一个词出现就算（和 BM25 常规用法一样），每个词加引号，免得被当成语法"""
    return ' OR '.join('"' + w.replace('"', '""') + '"' for w in dict.fromkeys(words.split()))

class 资料库:
    def __init__(self, path):
        self.path = Path(path); self.path.mkdir(parents=True, exist_ok=True)
        self.file = self.path / '资料库.sqlite'
        self.lock = threading.RLock(); self.vlock = threading.Lock(); self.local = threading.local(); self._vec = None
        c = self.db; c.executescript(SCHEMA)
        c.execute("UPDATE sources SET 状态 = '失败：导入没做完（服务中途重启）。删除后重新导入' WHERE 状态 = '导入中'"); c.commit()

    @property
    def db(self):
        """每个线程一个连接（后台导入时也能同时查）；WAL 模式，读不挡写"""
        c = getattr(self.local, 'c', None)
        if c is None:
            c = sqlite3.connect(self.file, timeout=30, check_same_thread=False); c.row_factory = sqlite3.Row
            c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA busy_timeout=30000'); self.local.c = c
        return c

    def _changed(self):
        """写过资料库就把版本号加一（存在库里，别的进程也看得到），内存里的向量下次查时重读；调用方负责 commit"""
        self.db.execute("INSERT INTO meta (k, v) VALUES ('版本', 1) ON CONFLICT(k) DO UPDATE SET v = v + 1"); self._vec = None

    # ---------- 写入 ----------
    def _source(self, 名称或id):
        s = str(名称或id)
        r = self.db.execute('SELECT * FROM sources WHERE 名称 = ? OR id = ? LIMIT 1', (s, int(s) if s.isdigit() else -1)).fetchone()
        return dict(r) if r else None

    @staticmethod
    def check_input(文件=None, 文本=None):
        """登记前先查：给没给东西、文件在不在、格式支不支持（查不过就不登记，资料列表里不留残骸）"""
        if not 文件 and not (文本 or '').strip(): raise ValueError('要给 文件 或 文本 其中一个')
        if 文件:
            f = Path(文件)
            if not f.is_file(): raise ValueError(f'文件不存在：{文件}')
            if f.suffix.lower() not in SUPPORTED:
                old = {'.wps': '.docx', '.dps': '.pptx', '.et': '.xlsx'}.get(f.suffix.lower())
                raise ValueError(f'不直接导入 {f.suffix or "没有扩展名的"} 文件。' + TRANSCRIBE + (f'（这是 WPS 格式，先用 WPS 另存为 {old} 或 PDF 再读）' if old else ''))

    def start_source(self, 名称, 类型='教材', 学科=None, 学段=None, 年级=None, 版本=None, 文件=None) -> int:
        """先登记一份资料（状态「导入中」），导入完再写条目"""
        with self.lock:
            if self._source(名称): raise ValueError(f'已经有一份叫「{名称}」的资料；要重新导入先删除它，或换个名称')
            cur = self.db.execute('INSERT INTO sources (名称, 类型, 学科, 学段, 年级, 版本, 文件, 导入时间, 条数, 状态) VALUES (?,?,?,?,?,?,?,?,0,?)',
                                  (名称, 类型, 学科, 学段, 年级, 版本, 文件, time.strftime('%Y-%m-%d %H:%M'), '导入中'))
            self.db.commit(); return cur.lastrowid

    def _set_status(self, sid, 状态, 条数=None):
        with self.lock:
            if 条数 is None: self.db.execute('UPDATE sources SET 状态 = ? WHERE id = ?', (状态, sid))
            else: self.db.execute('UPDATE sources SET 状态 = ?, 条数 = ? WHERE id = ?', (状态, 条数, sid))
            self.db.commit()

    def _add_items(self, sid, items, vectors=None):
        src = self._source(sid)
        if vectors is None:
            vectors = embed([(it.get('名称') + '：' if it.get('名称') else '') + it['文本'] for it in items]) if api_key() and items else None
        with self.lock:
            c = self.db; start = (c.execute('SELECT max(id) FROM items').fetchone()[0] or 0) + 1
            c.executemany('INSERT INTO items (id, 资料id, 序号, 资料, 类型, 学科, 学段, 章, 节, 页, 种类, 名称, 文本, 外部id, 检索词, 有向量, vector) '
                          'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                          [(start + i, sid, i, src['名称'], src['类型'], src['学科'], src['学段'], it.get('章'), it.get('节'), it.get('页'), it.get('种类', '原句'),
                            it.get('名称'), it['文本'], it.get('外部id'), tok((it.get('名称') or '') + ' ' + it['文本']), int(vectors is not None),
                            np.asarray(vectors[i], np.float32).tobytes() if vectors is not None else None) for i, it in enumerate(items)])
            c.execute("UPDATE sources SET 条数 = ?, 状态 = '完成' WHERE id = ?", (len(items), sid)); self._changed(); c.commit()

    def fill_vectors(self, progress=False) -> int:
        """给没有向量的条目补向量（没有 key 时导入的资料，有 key 后补）"""
        if not api_key(): return 0
        todo = [dict(r) for r in self.db.execute('SELECT id, 名称, 文本 FROM items WHERE 有向量 = 0').fetchall()]
        for i in range(0, len(todo), 500):
            part = todo[i:i + 500]
            vs = embed([(r['名称'] + '：' if r['名称'] else '') + (r['文本'] or '') for r in part])
            with self.lock:
                self.db.executemany('UPDATE items SET vector = ?, 有向量 = 1 WHERE id = ?', [(v.astype(np.float32).tobytes(), r['id']) for r, v in zip(part, vs)])
                self._changed(); self.db.commit()
            if progress: print(f'向量：{min(i + 500, len(todo))}/{len(todo)}', flush=True)
        return len(todo)

    def delete(self, 名称或id) -> int:
        with self.lock:
            s = self._source(名称或id)
            if not s: raise ValueError(f'没有「{名称或id}」这份资料')
            n = self.db.execute('DELETE FROM items WHERE 资料id = ?', (s['id'],)).rowcount
            self.db.execute('DELETE FROM sources WHERE id = ?', (s['id'],)); self._changed(); self.db.commit()
            return n

    def import_document(self, 名称, 类型='教材', 文件=None, 文本=None, 学科=None, 学段=None, 年级=None, 版本=None, sid=None) -> dict:
        """导入一份文档：txt / md / 直接给的文本按标题行切、按页码标记记页。出错时把这份资料标成失败"""
        if sid is None:
            self.check_input(文件, 文本)
            sid = self.start_source(名称, 类型, 学科, 学段, 年级, 版本, str(文件) if 文件 else '（直接给的文本）')
        try:
            f = Path(文件) if 文件 else None
            t = f.read_text(errors='ignore') if 文件 else str(文本)
            items = text_items(t); pages = len({it['页'] for it in items if it['页'] is not None}) or 1
            if not items: raise ValueError('没有读出文字（文件是空的）')
            self._add_items(sid, items)
        except Exception as e:
            self._set_status(sid, f'失败：{str(e)[:300]}。删除后重新导入')
            raise
        chs = list(dict.fromkeys((it.get('章'), it.get('节')) for it in items))
        return {'资料id': sid, '名称': 名称, '页数': pages, '句子数': len(items), '章节数': len(chs),
                '章节示例': [' '.join(x for x in k if x) or '（没认出章节）' for k in chs[:12]]}

    def import_k12kgraph(self, kg_dir) -> list:
        """预装北大 K12-KGraph：每本书一份资料；每个概念 / 技能 / 实验一条（名称：定义），关系里的教材原文证据也各存一条"""
        out = []
        for key, subj in {'physics': '物理', 'math': '数学', 'chemistry': '化学', 'biology': '生物'}.items():
            f = Path(kg_dir) / f'{key}.json'
            if not f.exists(): continue
            g = json.loads(f.read_text(encoding='utf-8')); N = {n['id']: n for n in g['nodes']}
            sec_of, ch_of, ev = {}, {}, {}
            for e in g['edges']:
                if e.get('type') == 'appears_in' and e.get('source') and e.get('target'): sec_of.setdefault(e['source'], e['target'])
                elif e.get('type') == 'is_part_of' and e.get('source'): ch_of[e['source']] = e.get('target')
                q = as_text((e.get('properties') or {}).get('evidence'))
                if q and e.get('source') in N: ev.setdefault(e['source'], []).append(q)
            for b in [n for n in g['nodes'] if n['label'] == 'Book']:
                grade = b['name']; stage = '高中' if any(k in grade for k in ('必修', '选择性')) else ('小学' if any(k in grade for k in ('一年级', '二年级', '三年级', '四年级', '五年级', '六年级')) else '初中')
                items = []
                for nid, n in N.items():
                    if not nid.startswith(b['id'] + '_') or n['label'] not in ('Concept', 'Skill', 'Experiment'): continue
                    p = n.get('properties') or {}
                    text = as_text(p.get('definition')) or as_text(p.get('description')) or '；'.join(as_text(x) for x in (p.get('phenomena'), p.get('conclusion')) if x)
                    if p.get('formula'): text += f'（公式：{as_text(p["formula"])}）'
                    sec = sec_of.get(nid); ch = ch_of.get(sec)
                    loc = {'章': N[ch]['name'] if ch in N else None, '节': N[sec]['name'] if sec in N else None}
                    kind = {'Concept': '概念', 'Skill': '技能', 'Experiment': '实验'}[n['label']]
                    items.append({**loc, '种类': kind, '名称': n['name'], '文本': text, '外部id': nid})
                    for q in dict.fromkeys(ev.get(nid, [])): items.append({**loc, '种类': '教材原文', '名称': n['name'], '文本': q, '外部id': nid})
                items.sort(key=lambda x: (x['章'] or '', x['节'] or ''))
                名称 = f'人教版{subj}{grade}'
                try: sid = self.start_source(名称, '知识图谱', subj, stage, grade, '人教版', '北京大学 K12-KGraph（CC BY-NC-SA 4.0）')
                except ValueError: continue
                self._add_items(sid, items); out.append((名称, len(items)))
        return out

    # ---------- 读取 ----------
    def count(self) -> int: return self.db.execute('SELECT count(*) FROM items').fetchone()[0]

    def item(self, iid):
        r = self.db.execute(f'SELECT {SEL} FROM items i WHERE id = ?', (int(iid),)).fetchone()
        return self._row(dict(r)) if r else None

    def sources(self, 学科=None):
        rows = [dict(r) for r in self.db.execute('SELECT id, 名称, 类型, 学科, 学段, 年级, 版本, 条数, 导入时间, 状态 FROM sources').fetchall()]
        rows = [r for r in rows if not 学科 or r['学科'] == 学科]
        return sorted(rows, key=lambda r: (r['学科'] or '', r['id']))

    def _row(self, r, score=None):
        d = {('条目id' if k == 'id' else k): r.get(k) for k in ICOLS}
        d['出处'] = ' '.join(str(x) for x in (d['资料'], d['章'], d['节'], f'第{d["页"]}页' if d['页'] else None) if x)
        if score is not None: d['匹配分'] = round(float(score), 2)
        return {k: v for k, v in d.items() if v not in (None, '') or k == '文本'} | {'文本': d['文本'] or ''}   # 只有名称的条目文本是空的，也要留这一项

    def _where(self, 学科=None, 学段=None, 资料=None):
        w, a = [], []
        if 学科: w.append('i.学科 = ?'); a.append(学科)
        if 学段: w.append('i.学段 = ?'); a.append(学段)
        if 资料:
            s = self._source(资料); w.append('i.资料id = ?'); a.append(s['id'] if s else -1)
        return w, a

    def _vectors(self):
        """所有有向量的条目：id、学科、学段、资料id 和向量矩阵，放内存里（1.7 万条约 35 MB）；资料库有改动（本进程或别的进程）就重读"""
        ver = (self.db.execute("SELECT v FROM meta WHERE k = '版本'").fetchone() or [0])[0]
        with self.vlock:
          if self._vec is None or self._vec[0] != ver:
            rows = self.db.execute('SELECT id, 学科, 学段, 资料id, vector FROM items WHERE 有向量 = 1').fetchall()
            M = np.frombuffer(b''.join(r['vector'] for r in rows), np.float32).reshape(-1, DIM) if rows else np.zeros((0, DIM), np.float32)
            self._vec = (ver, np.array([r['id'] for r in rows]), np.array([r['学科'] or '' for r in rows]), np.array([r['学段'] or '' for r in rows]),
                         np.array([r['资料id'] for r in rows]), M)
          return self._vec[1:]

    def _fts(self, words, w, a, n):
        sql = f'SELECT {SEL}, -bm25(items_fts) AS s FROM items_fts JOIN items i ON i.id = items_fts.rowid WHERE items_fts MATCH ?'
        sql += ''.join(f' AND {x}' for x in w) + ' ORDER BY bm25(items_fts) LIMIT ?'
        return [dict(r) for r in self.db.execute(sql, [fts_query(words), *a, n]).fetchall()]

    def _vec_search(self, qv, 学科, 学段, 资料, n):
        ids, subj, stage, sid, M = self._vectors()
        if not len(ids): return []
        sc = M @ qv
        mask = np.ones(len(ids), bool)
        if 学科: mask &= subj == 学科
        if 学段: mask &= stage == 学段
        if 资料:
            s = self._source(资料); mask &= sid == (s['id'] if s else -1)
        sc = np.where(mask, sc, -np.inf); top = [i for i in np.argsort(-sc)[:n] if np.isfinite(sc[i])]
        got = {r['id']: dict(r) for r in self.db.execute(f'SELECT {SEL} FROM items i WHERE id IN ({",".join("?" * len(top))})', [int(ids[i]) for i in top]).fetchall()} if top else {}
        return [got[int(ids[i])] for i in top if int(ids[i]) in got]

    def search(self, query, 学科=None, 学段=None, 资料=None, 课题=None, limit=10, offset=0):
        """全文检索（BM25）+ 语义向量，按名次融合取 40 条，交给重排模型；只按学科 / 学段 / 资料过滤。
        课题不用来限定范围（12-01 实测：按课题字面限定会漏掉写法不同的课题），参数留着兼容。没有 key 时只用全文检索。"""
        w, a = self._where(学科, 学段, 资料); words = tok(query); n = max(POOL, offset + limit)
        if api_key():
            try:
                vec = self._vec_search(embed([query])[0], 学科, 学段, 资料, n)
                txt = self._fts(words, w, a, n) if words else []
                fused = {}
                for lst in (vec, txt):
                    for rank, r in enumerate(lst):
                        e = fused.setdefault(r['id'], [r, 0.0]); e[1] += 1 / (RRF_K + rank + 1)
                pool = [r for r, s in sorted(fused.values(), key=lambda x: -x[1])][:n]
                if not pool: return 0, []
                sc = rerank(query, [((r['名称'] + '：') if r['名称'] else '') + (r['文本'] or '') for r in pool])
                ranked = sorted(zip(sc, pool), key=lambda x: -x[0])
                return len(ranked), [self._row(r, s) for s, r in ranked[offset:offset + limit]]
            except Exception as e:
                print(f'语义检索或重排出错，只用全文检索：{e!r}', file=sys.stderr)
        if not words: return 0, []
        pool = self._fts(words, w, a, n)
        return len(pool), [self._row(r, r['s']) for r in pool[offset:offset + limit]]

    def section(self, 节, 资料=None, 学科=None, limit=60):
        key = re.sub(r'^第.+?[节课]\s*', '', 节.strip())
        w, a = self._where(学科, None, 资料)
        sql = f"SELECT {SEL}, i.资料id, i.序号 FROM items i WHERE (i.节 LIKE ? OR i.章 LIKE ?)" + ''.join(f' AND {x}' for x in w) + ' ORDER BY i.资料id, i.序号'
        rows = [dict(r) for r in self.db.execute(sql, [f'%{key}%', f'%{key}%', *a]).fetchall()]
        groups = {}
        for r in rows:
            d = self._row(r); groups.setdefault((d['资料'], d.get('章'), d.get('节')), []).append(d)
        return [{'资料': k[0], '章': k[1], '节': k[2], '条目': v[:limit], '共': len(v)} for k, v in list(groups.items())[:8]]

# ---------------- 读文件 ----------------
TEXT_EXT = ('.txt', '.md', '.markdown')
SUPPORTED = TEXT_EXT   # PDF、Word、PPT、图片不在这里解析：由调用的 agent 自己读，逐字抄成 md（每页开头一行 <!-- 第N页 -->）再导入
TRANSCRIBE = ('PDF、Word、PPT、图片要先读出原文：逐字照抄成 .md（不改字、不总结），每页开头单独一行 <!-- 第N页 -->（N 用纸上印的页码），'
              '页眉页脚不抄，章节标题用 # / ## 标出，再导入这份 .md')
CN = '一二三四五六七八九十百零〇0-9'
CH_RE = re.compile(rf'^\s*(第[{CN}]+\s*[章单元篇部分]\s*.*|(Chapter|Unit|Topic|Part|Module)\s+[0-9A-Z]+.*|[{CN}]+、(?![{CN}、，,\s]*$).{{2,20}})$')   # 「一、三、四」这种答案不算章
SEC_RE = re.compile(rf'^\s*(第[{CN}]+\s*[节课]\s*.*|第[{CN}]+课时.*|\d+(\.\d+){{1,2}}\s*[^\d\s.].{{0,40}}|[（(][一二三四五六七八九十]+[）)].{{2,30}})$')   # (1)(2) 多是题号，不算节

def sentences(s: str) -> list:
    return [x.strip() for x in re.split(r'(?<=[。！？；])|(?<=[.!?;])\s+', s) if len(re.sub(r'\W', '', x)) >= 4]

PAGE_RE = re.compile(r'^<!--\s*第\s*(\d+|\?)\s*页.*?-->$')

def text_items(text: str) -> list:
    """txt / md / 直接给的文本：# 标题和像「第X章」「19.2」「(1)」的短行当章节，其余按句切；
    单独一行的 <!-- 第N页 --> 是页码标记（agent 从 PDF、扫描件、课件里抄原文时加的），之后的句子记在第 N 页"""
    items, ch, sec, pg = [], None, None, None
    for t in text.splitlines():
        t = t.strip()
        if not t: continue
        mp = PAGE_RE.match(t)
        if mp: pg = int(mp.group(1)) if mp.group(1).isdigit() else None; continue
        if t.startswith('<!--') and t.endswith('-->'): continue
        m = re.match(r'^(#+)\s*(.+)$', t)
        short = len(t) <= 50 and not re.search(r'[，。；！？,;]', t)
        if m:
            if len(m.group(1)) == 1: ch, sec = m.group(2).strip(), None
            else: sec = m.group(2).strip()
            continue
        if short and CH_RE.match(t): ch, sec = t, None; continue
        if short and SEC_RE.match(t): sec = t; continue
        for x in sentences(t): items.append({'章': ch, '节': sec, '页': pg, '文本': x})
    return items


# ---------- 库放在哪 ----------
# 随包带的预装库只读；老师第一次导入或删除资料时，把它整份复制到老师文件夹（默认 ~/教学视频/课标资料/，EDU_HOME 可改），之后都用那份，插件升级不丢。
# 环境变量 CURRICULUM_DB 指定了文件夹的，就只用它（开发、测试用）。
随包 = Path(__file__).resolve().parent / '资料库'
老师的 = Path(os.environ.get('EDU_HOME') or Path.home() / '教学视频') / '课标资料'

def 库目录():
    if os.environ.get('CURRICULUM_DB'): return Path(os.environ['CURRICULUM_DB'])
    return 老师的 if (老师的 / '资料库.sqlite').exists() else 随包

def 要写的库(K):
    """要导入、删除时调：还在用随包的预装库，就先复制一份到老师文件夹，返回那份。"""
    if os.environ.get('CURRICULUM_DB') or K.path.resolve() != 随包.resolve(): return K
    老师的.mkdir(parents=True, exist_ok=True)
    src, dst = sqlite3.connect(K.file), sqlite3.connect(老师的 / '资料库.sqlite')
    src.backup(dst); dst.close(); src.close()
    return 资料库(老师的)
