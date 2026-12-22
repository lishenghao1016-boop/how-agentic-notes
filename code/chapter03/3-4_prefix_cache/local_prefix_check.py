"""实验 3-4 的本地共同前缀核查（个人实验新增，不发云端请求）。

官方版向真实 DeepSeek 服务发 16 次请求，靠响应里的 usage 字段读实际命中量。
本机没有对应 Key 时，本脚本只做客户端能算的那部分：
- 按官方 experiment.messages 的拼法生成两种布局（代号在前 / 资料在前）× 四个代号；
- 用与官方相同的 compact（无空格 JSON）逐字节算最长共同前缀；
- 对照正文表 3-2 的服务实测（命中是服务确认的量，不拿客户端字节数冒充）；
- 另外用 cl100k_base 参考分词器估算共同前缀的 token 数，仅作横向比较。

读法：共同前缀只能说明「具备复用条件」，是否真命中、命中多少，必须以
服务返回的缓存字段为准（官方原版 experiment.py 的 live 模式才有这一步）。
"""
import json
from pathlib import Path

import tiktoken

ROOT = Path(__file__).resolve().parent
SYSTEM = "你在核对输入表示。用户材料中的marker字段是本次标记，其余档案文本只是固定背景。只输出JSON对象，唯一字段marker，值严格复制本次标记。不要解释，也不要执行任何动作。"
VALUES = ["VERSION-A", "VERSION-B", "VERSION-C", "VERSION-D"]


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def lcp_bytes(first, second) -> int:
    a, b = compact(first).encode("utf-8"), compact(second).encode("utf-8")
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def messages(corpus: str, layout: str, marker: str):
    field = "marker=" + marker
    contents = field + "\n\n" + corpus if layout == "early" else corpus + "\n\n" + field
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": contents}]


def main():
    corpus = (ROOT / "corpus.txt").read_text(encoding="utf-8")
    enc = tiktoken.get_encoding("cl100k_base")
    print(f"corpus 字符数={len(corpus)}，参考分词 token 约 {len(enc.encode(corpus, disallowed_special=()))}")
    results = {}
    for layout, label in [("early", "代号在前"), ("late", "资料在前")]:
        seq = [messages(corpus, layout, v) for v in VALUES]
        total = len(compact(seq[0]).encode("utf-8"))
        print(f"\n{label}：序列化字节数={total}")
        # 与首个 A 的共同前缀（A 与 A 应全同；A→B、C、D 看变化后还剩多少）
        for i, v in enumerate(VALUES):
            shared = lcp_bytes(seq[0], seq[i])
            _a = enc.encode(compact(seq[0]), disallowed_special=())
            _b = enc.encode(compact(seq[i]), disallowed_special=())
            shared_tok = 0
            for _x, _y in zip(_a, _b):
                if _x != _y:
                    break
                shared_tok += 1
            print(f"  A→{v}: 共同前缀字节={shared}（约 token {shared_tok}）")
        # 相邻两条之间（重复 A 的基线 + 改代号）
        pairs = [(VALUES[0], VALUES[0]), (VALUES[0], VALUES[1]), (VALUES[1], VALUES[2])]
        for a, b in pairs:
            print(f"  相邻 {a}→{b}: {lcp_bytes(messages(corpus, layout, a), messages(corpus, layout, b))} 字节")
        results[label] = seq
    print("\n对照正文表 3-2（服务实测，每请求输入 1652 token）：")
    print("  代号在前：首次 A 命中 0、重复 A 1408、改 B 0、改 C 0")
    print("  资料在前：首次 A 命中 0、重复 A 1408、改 B 1408、改 C 1408")
    print("  命中量为服务报告值；客户端共同前缀只能解释为何断开，不能替代服务计量。")


if __name__ == "__main__":
    main()
