"""Render a verified reading/edge-removal comparison for learners; zero model calls."""
import argparse
import html
import json
from pathlib import Path

from inspect_paths import inspect
from protocol import read, sha, write


def safe(value):
    return html.escape(str(value), quote=True)


def identifiers(values):
    return '、'.join(safe(v) for v in values) or '无'


def record_block(record):
    header = ' · '.join(safe(record.get(key, '')) for key in ('id', 'speaker', 'date'))
    # Source text stays source text, including markup-looking content.
    body = safe(record['text']).replace('\n', '<br>')
    caption = ('\n\n图片描述：' + safe(record['caption'])) if record.get('caption') else ''
    return f'<strong>{header}</strong>\n\n<blockquote>{body}</blockquote>{caption}\n'


def render(report):
    question = report['question']
    before, after = report['content'], report['automatic']
    change = report['change_from_content']
    rows = {r['id']: r for section in ('content', 'automatic') for r in report[section]['records']}
    lines = [f"# {safe(question['id'])}：一条连接改变了哪些输入", '',
             safe(question['question']), '',
             f"输入上限为 {report['budget']} 个估算 token；此次生成说明调用模型 0 次。",
             ('图是部分快照，仍有 ' + str(report['graph_pending_batches']) + ' 个建连批次未开始。'
              if report['graph_partial'] else '该图的建连批次均已尝试；失败批次仍需单独检查。'), '',
             '这里比较取得的原文，没有生成新答案。标注来源只用于诊断覆盖，不进入建连请求。', '',
             '## 先看起点，再预测会缺什么', '',
             '两组相同的读取起点：' + identifiers(before['roots']) + '。', '']
    if before['roots'] != after['roots']:
        raise ValueError('Cannot describe unequal roots as a controlled comparison')
    for identifier in before['roots']:
        lines += [record_block(rows[identifier]) if identifier in rows else
                  safe(identifier) + ' 因预算约束未进入最终输入。\n']
    lines += ['先仅依据这些原文判断：是否知道问题所问的具体事实，还是只读到了感谢、指代或背景？', '',
              '## 展开连接后，材料怎样变化', '',
              '| 输入条件 | 实际估算 token | 原文条数 | 取得全部标注来源 |',
              '| --- | ---: | ---: | --- |',
              f"| 内容检索 | {before['input_estimate']} | {len(before['records'])} | {'是' if change['complete_before'] else '否'} |",
              f"| 自动关联 | {after['input_estimate']} | {len(after['records'])} | {'是' if change['complete_after'] else '否'} |", '',
              '两组共享预算上限，实际长度可以不同。覆盖标注来源不等于答案正确，标注也可能不完备。', '',
              '新增记录：' + identifiers(change['added_ids']) + '。',
              '移出记录：' + identifiers(change['removed_ids']) + '。',
              '其中新增标注来源：' + identifiers(change['added_annotated_sources']) + '；移出标注来源：'
              + identifiers(change['removed_annotated_sources']) + '。', '']
    for label, ids in [('新增原文', change['added_ids']), ('移出原文', change['removed_ids'])]:
        if ids:
            lines += [f'<details><summary>{label}：对照具体内容</summary>', '']
            lines += [record_block(rows[i]) for i in ids]
            lines += ['</details>', '']
    admitted = [t for t in after['selection_trace'] if t['accepted'] and t['reason'] == 'neighbor']
    lines += ['本次真正用于引入邻居的路径：', '']
    lines += [f"- {safe(t['parent'])} → {safe(t['id'])}" for t in admitted] or ['未引入邻居。']
    lines += ['', '## 撤掉一条边，区分贡献与替代路径', '',
              '每次只从同一张原图撤去指定边，再按原规则重新读取；不是连续删边，也没有重建模型关系。', '']
    for alternative in report['one_edge_removals']:
        change = alternative['change_from_automatic']
        lines += ['<strong>撤去 ' + identifiers(alternative['removed_edge']) + '</strong>', '',
                  '相对原自动输入，新增 ' + identifiers(change['added_ids']) + '；移出 '
                  + identifiers(change['removed_ids']) + '。',
                  '移出的标注来源：' + identifiers(change['removed_annotated_sources']) + '。', '']
        if not change['added_ids'] and not change['removed_ids']:
            lines += ['本次输入集合不变。被测试的边并非这次读取不可替代的入口；下面的重读轨迹保留替代路径。', '']
        alternative_paths = [t for t in alternative['reading']['selection_trace']
                             if t['accepted'] and t['reason'] == 'neighbor']
        lines += ['重读时的邻居路径：' + ('；'.join(safe(t['parent']) + ' → ' + safe(t['id'])
                                              for t in alternative_paths) or '无') + '。', '']
    if not report['one_edge_removals']:
        lines += ['当前输入没有经邻居路径引入记录，因此没有本次逐边撤除项。这不证明整张图没有作用。', '']
    lines += ['## 保留完整输入，核对解释', '',
              '上面的比较只说明当前快照、问题和预算下的读取变化。问答收益仍需同题模型对照，不能由来源覆盖推算。', '']
    for label, reading in [('内容检索输入', before), ('自动关联输入', after)]:
        text = json.dumps(reading['request'], ensure_ascii=False, indent=2)
        lines += [f'<details><summary>{label}（未发送）</summary>', '', '<pre>' + safe(text) + '</pre>', '', '</details>', '']
    lines += ['图快照 SHA-256：`' + report['snapshot_sha256'] + '`。', '']
    return '\n'.join(lines)


def explain(folder, graph, question, output, budget=1024):
    if output.suffix != '.md':
        raise ValueError('Use a Markdown output file')
    evidence = output.with_suffix('.json')
    if output.exists() or evidence.exists() or output.resolve().is_relative_to(folder.resolve()):
        raise ValueError('Use fresh report paths outside the frozen run')
    report = inspect(folder, graph, question, budget)
    document = render(report)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding='utf-8')
    report['explanation'] = {'source_sha256': sha(Path(__file__)), 'markdown_sha256': sha(output)}
    write(evidence, report)
    return {'question': question, 'markdown': str(output), 'evidence': str(evidence), 'model_calls': 0}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--graph', type=Path, required=True)
    parser.add_argument('--question', required=True)
    parser.add_argument('--budget', type=int, default=1024)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(explain(args.folder, args.graph, args.question, args.output, args.budget), ensure_ascii=False))
