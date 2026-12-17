#!/usr/bin/env python3
"""课标核查 MCP（curriculum_mcp）：一个能装资料的核查员。
  ① 导入：老师 / 学校交来的教材、课纲、讲义 → 拆成「章 / 节 / 页 / 句子」存进本地资料库。
     只收 txt、md 和直接给的文本：按标题行切章节，按单独一行的 <!-- 第N页 --> 记页码。PDF（文字版、扫描版）、Word、PPT、图片由调用的 agent
     自己读，逐字抄成 md 再导入（多模态模型看图识字已经够准，不用另装文档解析）。大文件在后台导入，过程中可以用 curriculum_list_sources 看状态。
  ② 查找 / 核查：稿子里的一句话 → 在资料里找最相关的原句，返回「哪份资料、哪章哪节哪页、原话」。
预装：北京大学 K12-KGraph（人教版数学 23 册、物理 9 册、化学 7 册、生物 9 册的知识点和教材原文；CC BY-NC-SA 4.0，比赛用）。
  改动：物理八下「压强公式 p = ρgh」「液体压强」两条原数据挂在第三、四节，按教材改到「第二节 液体的压强」。

核查口径（比赛：「知识点输出带出处标注，未覆盖内容显式标未校验」）：
  已校验 = 资料里有说法一致的原句（附出处）；未校验 = 资料里没有；矛盾 = 资料里的原句说法相反 → 稿子要改。
  本服务只存和找；「这句话和原句是不是一个意思」由调用方判断。

存储：SQLite（Python 自带；文件夹里一个 资料库.sqlite）。随包带的预装库在本目录 资料库/；老师第一次导入或删除资料时整份复制到 ~/教学视频/课标资料/（EDU_HOME 可改），之后都用那份。环境变量 CURRICULUM_DB 可直接指定文件夹。12-17 从 LanceDB 换过来，检索做法和准确率不变。
查找：全文检索（BM25，中文 jieba 切词）+ 语义向量（百炼 qwen3.7-text-embedding）按名次融合，交给重排模型（qwen3.7-text-rerank）打匹配分 0–1；
  只按学科 / 学段 / 资料过滤。没有百炼 key 或设 CURRICULUM_CLOUD=0 时只用全文检索。
运行：python server.py（stdio）。资料都在本地，谁导入谁负责版权。
"""
import json, os, threading
from enum import Enum
from pathlib import Path
from typing import Optional

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from 资料库 import 资料库, 库目录, 要写的库, TRANSCRIBE as K_TRANSCRIBE

HERE = Path(__file__).resolve().parent
K = 资料库(库目录())
threading.Thread(target=K.fill_vectors, daemon=True).start()   # 没 key 时导入的资料，有 key 后自动补向量
WAIT = int(os.environ.get('CURRICULUM_IMPORT_WAIT', 50))     # 导入最多等这么多秒；没做完就转到后台，先回话
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
RULE = '判断规则：有原句和这句话说法一致 → 已校验（出处用那条原句的出处）；都不相关 → 未校验；有原句说法相反 → 矛盾（稿子要改）。只凭返回的原句判断，不要凭自己的知识补；拿不准就判未校验。'
mcp = MCPServer('curriculum_mcp')

class Fmt(str, Enum):
    markdown = 'markdown'
    json = 'json'

def out(data, fmt, md):
    return json.dumps(data, ensure_ascii=False, indent=1) if fmt == Fmt.json else md

def coverage_note(学科):
    if 学科 and not any(s['学科'] == 学科 for s in K.sources()):
        have = sorted({s['学科'] for s in K.sources() if s['学科']})
        return f'资料库里没有「{学科}」的资料（现有：{"、".join(have)}）。这个学科的说法一律标「未校验」；要核查就先导入该学科的教材或课纲。'

def line(x):
    return f'- [{x.get("种类", "原句")}] {("**" + x["名称"] + "**：") if x.get("名称") else ""}{x["文本"]}\n  出处：{x["出处"]}（条目 {x["条目id"]}，匹配 {x.get("匹配分", "")}）'

# ---------- ① 导入 / 删除 ----------
class ImportInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(..., description='资料名称，会出现在出处里，例如「香港初中科学课程框架 2025」「王老师光的折射讲义」', min_length=2, max_length=80)
    file_path: Optional[str] = Field(None, description='文件的绝对路径，只收 .md / .txt。' + K_TRANSCRIBE)
    text: Optional[str] = Field(None, description='直接给文本（老师贴进来的课本段落、教案）。和 file_path 二选一', max_length=200000)
    kind: str = Field('教材', description='资料类型：教材 / 课纲 / 讲义 / 教案 / 其他')
    subject: Optional[str] = Field(None, description='学科，例如 物理、数学、语文、科学')
    stage: Optional[str] = Field(None, description='学段：小学 / 初中 / 高中')
    grade: Optional[str] = Field(None, description='年级或册，例如 八年级上册、S1–S3')
    edition: Optional[str] = Field(None, description='版本，例如 人教版、香港教育局')

@mcp.tool(name='curriculum_import_document', annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def curriculum_import_document(params: ImportInput) -> str:
    """把一份教材 / 课纲 / 讲义导入资料库：认出章、节、页，拆成句子，建索引。导入后查找和核查会一起搜它。
    小文件当场导完，返回句子数和认出的章节，请看一眼章节示例对不对（没认出章节也能用，只是出处只到页）。
    大文件（如整本扫描教材）超过 50 秒会转到后台继续，先返回「正在导入」；之后用 curriculum_list_sources 看状态（导入中 / 完成 / 失败）。
    同名资料不能重复导入，要换就先 curriculum_delete_source。"""
    global K
    try:
        K = 要写的库(K)
        K.check_input(params.file_path, params.text)
        sid = K.start_source(params.name, params.kind, params.subject, params.stage, params.grade, params.edition, params.file_path or '（直接给的文本）')
    except Exception as e:
        return f'导入失败：{e}'
    box = {}
    def run():
        try: box['r'] = K.import_document(params.name, params.kind, 文件=params.file_path, 文本=params.text, 学科=params.subject, 学段=params.stage, 年级=params.grade, 版本=params.edition, sid=sid)
        except Exception as e: box['e'] = e
    th = threading.Thread(target=run, daemon=True); th.start(); th.join(WAIT)
    if th.is_alive():
        return f'「{params.name}」比较大，已转到后台继续导入（资料 id {sid}）。过几分钟用 curriculum_list_sources 看状态，显示「完成」后就能查；导入完成前核查不会用到它。'
    if 'e' in box: return f'导入失败：{box["e"]}（这份资料已标成失败，用 curriculum_delete_source 删掉后可以重新导入）'
    r = box['r']
    return f'导入了「{r["名称"]}」（资料 id {r["资料id"]}）：{r["页数"]} 页，{r["句子数"]} 句，{r["章节数"]} 个章节。\n章节示例：\n' + '\n'.join('- ' + c for c in r['章节示例'])

class DeleteInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: str = Field(..., description='要删除的资料名称或 id（用 curriculum_list_sources 看）')

@mcp.tool(name='curriculum_delete_source', annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False))
def curriculum_delete_source(params: DeleteInput) -> str:
    """从资料库删除一份资料（导入错了、要换新版时用）。删除后核查不再用它。"""
    global K
    try: K = 要写的库(K); n = K.delete(params.source)
    except Exception as e: return f'删除失败：{e}'
    return f'删除了「{params.source}」，共 {n} 条。'

# ---------- ② 查看 / 核查 ----------
class ListInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    subject: Optional[str] = Field(None, description='只看某个学科；不写就看全部')
    response_format: Fmt = Field(Fmt.markdown, description='markdown 或 json')

@mcp.tool(name='curriculum_list_sources', annotations=READ)
def curriculum_list_sources(params: ListInput) -> str:
    """列出资料库里有哪些资料（名称、类型、学科、学段、条数、状态）。核查前先看有没有对口的资料；没有的学科一律标未校验。状态不是「完成」的资料（导入中、失败）不参与查找。"""
    S = K.sources(params.subject)
    note = coverage_note(params.subject)
    md = [f'# 资料库：{len(S)} 份'] + ([f'> {note}'] if note else []) + [f'- {s["名称"]}（id {s["id"]}，{s["类型"]}，{s["学科"] or "未标学科"}，{s["学段"] or ""}，{s["条数"]} 条）' + ('' if s['状态'] == '完成' else f'　**{s["状态"]}**') for s in S]
    return out({'资料': S, '说明': note}, params.response_format, '\n'.join(md))

class SearchInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(..., description='关键词、知识点名称或一句话，例如「光的折射」「折射角小于入射角」', min_length=1, max_length=300)
    subject: Optional[str] = Field(None, description='学科：物理 / 数学 / 化学 / 生物 / …')
    stage: Optional[str] = Field(None, description='学段：小学 / 初中 / 高中')
    source: Optional[str] = Field(None, description='只在某份资料里找（名称或 id）')
    topic: Optional[str] = Field(None, description='课题，例如「一次函数」「浮力」。只作记录，不用来限定范围（按课题字面限定会漏掉写法不同的课题）；限定范围用 subject / stage / source')
    limit: int = Field(10, description='最多返回几条', ge=1, le=50)
    offset: int = Field(0, description='跳过前几条（翻页）', ge=0)
    response_format: Fmt = Field(Fmt.markdown, description='markdown 或 json')

@mcp.tool(name='curriculum_search', annotations=READ)
def curriculum_search(params: SearchInput) -> str:
    """在所有资料里查知识点和原句，返回原文和出处（资料 / 章 / 节 / 页）。给脚本找知识点用；核查一句话用 curriculum_find_evidence。"""
    note = coverage_note(params.subject)
    n, rows = K.search(params.query, params.subject, params.stage, params.source, params.topic, params.limit, params.offset)
    more = params.offset + len(rows) < n
    md = [f'# 查「{params.query}」：共 {n} 条，显示 {len(rows)} 条'] + ([f'> {note}'] if note else []) + [line(x) for x in rows]
    if more: md.append(f'还有更多：offset={params.offset + len(rows)}')
    if not rows: md.append('没有查到。换个说法再查；仍然没有 → 资料库未覆盖，标「未校验」。')
    return out({'总数': n, '结果': rows, 'has_more': more, 'next_offset': params.offset + len(rows), '说明': note}, params.response_format, '\n'.join(md))

class SectionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    section: str = Field(..., description='节或章的名称（可以只写关键词），例如「光的折射」「阿基米德原理」「第十九章」', min_length=2)
    source: Optional[str] = Field(None, description='只看某份资料（名称或 id）')
    subject: Optional[str] = Field(None, description='学科，用来区分同名的节')
    response_format: Fmt = Field(Fmt.markdown, description='markdown 或 json')

@mcp.tool(name='curriculum_get_section', annotations=READ)
def curriculum_get_section(params: SectionInput) -> str:
    """看某份资料某一节（或某一章）的全部内容，按原顺序列出。用来确认「这一节确实存在、确实讲了这个」。同名的节会分别列出（最多 8 组）。"""
    G = K.section(params.section, params.source, params.subject)
    if not G: return f'没有找到章节名含「{params.section}」的内容。先用 curriculum_search 查，结果里有它所在的章节。'
    md = []
    for g in G:
        md.append(f'# {g["资料"]} {g.get("章") or ""} {g.get("节") or ""}（共 {g["共"]} 条{"，只列前 60 条" if g["共"] > 60 else ""}）')
        md += [f'- [{x.get("种类")}] {("**" + x["名称"] + "**：") if x.get("名称") else ""}{x["文本"]}' + (f'（第{x["页"]}页）' if x.get('页') else '') for x in g['条目']]
    return out({'章节': G}, params.response_format, '\n'.join(md))

class EvidenceInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    statement: str = Field(..., description='要核查的一句话（稿子里讲知识的句子），例如「光从空气斜射入水中，折射角小于入射角」', min_length=2, max_length=300)
    subject: Optional[str] = Field(None, description='学科（写了资料库没有的学科会直接提示标未校验）')
    stage: Optional[str] = Field(None, description='学段：小学 / 初中 / 高中')
    topic: Optional[str] = Field(None, description='课题，例如「一次函数」「光的折射」。只作记录，不用来限定范围（按课题字面限定会漏掉写法不同的课题）')
    source: Optional[str] = Field(None, description='只用某份资料核查（名称或 id），例如老师指定以学校教材为准')
    limit: int = Field(6, description='返回几条候选原句', ge=1, le=15)
    response_format: Fmt = Field(Fmt.markdown, description='markdown 或 json')

@mcp.tool(name='curriculum_find_evidence', annotations=READ)
def curriculum_find_evidence(params: EvidenceInput) -> str:
    """核查一句话：在资料库里找最相关的原句（原文 + 出处）。由你按返回里的判断规则下结论：已校验 / 未校验 / 矛盾。本工具只找证据，不下结论。"""
    note = coverage_note(params.subject)
    if note: return out({'候选': [], '说明': note, '建议状态': '未校验'}, params.response_format, f'> {note}\n建议状态：未校验')
    n, rows = K.search(params.statement, params.subject, params.stage, params.source, params.topic, params.limit)
    md = [f'# 核查：{params.statement}', RULE] + [line(x) for x in rows]
    if not rows: md.append('没有相关原句 → 建议状态：未校验')
    return out({'句子': params.statement, '候选': rows, '判断规则': RULE}, params.response_format, '\n'.join(md))

if __name__ == '__main__':
    mcp.run()
