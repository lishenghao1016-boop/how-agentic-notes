"""Freeze a six-turn topic before calls; keep older session plans unchanged."""
import argparse
import json
from pathlib import Path
import shutil

import prepare_session
import session_adapter
from protocol import sha, write

base = prepare_session.base
SOURCE_IDS = tuple(f'D1:{i}' for i in range(11, 17))
QUESTION_ID = 'conv-47-q69'


def prepare(folder, model, output_cap=8192):
    folder = Path(folder).resolve()
    records, _ = prepare_session.material()
    selected = [r for r in records if r['source_id'] in SOURCE_IDS]
    if [r['source_id'] for r in selected] != list(SOURCE_IDS):
        raise ValueError('Topic must preserve all six consecutive source turns')
    sample = base.read(base.HERE.parent / 'data/raw/locomo10.json')[6]
    if not set(sample['qa'][69]['evidence']).issubset(SOURCE_IDS):
        raise ValueError('Answer evidence is outside the selected topic')
    # This creates new, unexecuted plans only. Existing directories are rejected.
    prepare_session.prepare(folder, model, output_cap)
    def finalize(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
    selection = {'kind': 'complete_pet_app_topic', 'source_ids': list(SOURCE_IDS),
                 'question_ids': [QUESTION_ID], 'session_ids': [1],
                 'rule': 'Keep consecutive proposal, response, clarification and feature turns D1:11-16; '
                         'select q69 before calls. This is a local topic, not a complete session or random sample.'}
    policy = {'kind': 'explicit_decimal_connection_conversion', 'replay_sha256': {},
              'rule': 'Convert only canonical decimal strings to supplied integer neighbor indices. '
                      'Keep raw responses unchanged.', 'resampling': False}
    write(folder / 'adaptation.json', policy)
    memory, qa = folder / 'memory', folder / 'qa'
    finalize(memory / 'records.json', selected)
    plan = base.read(memory / 'plan.json')
    plan.update(records=6, maximum_calls=12, records_sha256=sha(memory / 'records.json'),
                selection=selection, adaptation_sha256=sha(folder / 'adaptation.json'),
                scope='Six-turn topic construction with explicit connection-index normalization; no paper score claim.')
    plan['adaptations'].append(policy['rule'])
    sources = ('prepare_topic.py', *session_adapter.SOURCES)
    for name in sources:
        shutil.copyfile(base.HERE / name, memory / 'source' / name)
        plan['source_hashes'][name] = sha(base.HERE / name)
    finalize(memory / 'plan.json', plan)
    finalize(memory / 'ready.json', {'plan_sha256': sha(memory / 'plan.json')})
    recovery = base.read(memory / 'recovery_policy.json')
    recovery['maximum_http_attempts'] = 24
    finalize(memory / 'recovery_policy.json', recovery)
    finalize(memory / 'recovery_ready.json', {'policy_sha256': sha(memory / 'recovery_policy.json')})
    questions = base.read(qa / 'questions.json')
    labels = base.read(qa / 'labels.json')
    finalize(qa / 'questions.json', [q for q in questions if q['id'] == QUESTION_ID])
    finalize(qa / 'labels.json', {QUESTION_ID: labels[QUESTION_ID]})
    qplan = base.read(qa / 'plan.json')
    qplan.update(questions=1, maximum_http_calls=2, retrieve_k=5, selection=selection,
                 questions_sha256=sha(qa / 'questions.json'), labels_sha256=sha(qa / 'labels.json'),
                 construction_plan_sha256=sha(memory / 'plan.json'),
                 recovery_policy_sha256=sha(memory / 'recovery_policy.json'),
                 construction_adaptation=policy['kind'],
                 scope='One within-topic question; no accuracy or method-improvement claim.')
    for name in sources:
        shutil.copyfile(base.HERE / name, qa / 'source' / name)
        qplan['source_sha256'][name] = sha(base.HERE / name)
    finalize(qa / 'plan.json', qplan)
    finalize(qa / 'ready.json', {'plan_sha256': sha(qa / 'plan.json')})
    summary = {'records': 6, 'questions': 1, 'construction_stages': 12, 'qa_stages': 2,
               'normal_calls': 14, 'maximum_http_attempts': 26, 'api_calls': 0,
               'selection': selection, 'adaptation': policy,
               'complete_before_qa': 'All six original turns require verified commits before binding.'}
    finalize(folder / 'lesson_plan.json', summary)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--model', required=True)
    parser.add_argument('--output-cap', type=int, default=8192)
    args = parser.parse_args()
    print(json.dumps(prepare(args.folder, args.model, args.output_cap), ensure_ascii=False, indent=2))
