"""Freeze a complete first-session teaching run, separate from full-history plans.

Uses the existing construction, recovery, checkpoint and QA execution protocols.
Only newly created plans are scoped here; no previous plan is opened for editing.
"""
import argparse
import json
from pathlib import Path
import shutil

import build_memory as base
import durable_build
import qa_protocol
from protocol import sha, write

QUESTION_INDICES = (67, 69, 1)
SESSION_ID = 1
SOURCE_NAME = Path(__file__).name


def material():
    dataset = base.HERE.parent / 'data/raw/locomo10.json'
    if sha(dataset) != base.SOURCE_SHA:
        raise ValueError('Expected the pinned public dataset; prepare chapter 5 data first')
    sample = base.read(dataset)[6]
    session = base.original_loader().parse_conversation(sample['conversation']).sessions[SESSION_ID]
    records = [{'source_id': t.dia_id, 'time': session.date_time,
                'content': 'Speaker ' + t.speaker + 'says : ' + t.text} for t in session.turns]
    ids = {r['source_id'] for r in records}
    questions = []
    for index in QUESTION_INDICES:
        question = sample['qa'][index]
        if not question['evidence'] or not set(question['evidence']).issubset(ids):
            raise ValueError('A teaching question needs evidence outside the selected session')
        questions.append(f"{sample['sample_id']}-q{index}")
    return records, questions


def prepare(folder, model, output_cap=8192):
    folder = Path(folder).resolve()
    if not folder.is_relative_to((base.HERE / 'work').resolve()):
        raise ValueError('Use a new directory below work/')
    if not model or type(output_cap) is not int or output_cap < 1:
        raise ValueError('Provide an explicit model and positive output cap')
    records, selected_questions = material()
    base.verify_assets()
    folder.mkdir(parents=True, exist_ok=False)
    # Finalize only the fresh plans created during this preparation; never reopen a run.
    def finalize(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')

    memory, qa = folder / 'memory', folder / 'qa'
    durable_build.prepare(memory, model, output_cap)
    selection = {'kind': 'complete_first_session', 'session_ids': [SESSION_ID],
                 'source_ids': [r['source_id'] for r in records],
                 'question_ids': selected_questions,
                 'rule': 'Keep every turn of the first development session; freeze three within-session questions before calls.'}
    finalize(memory / 'records.json', records)
    plan = base.read(memory / 'plan.json')
    plan.update(records=len(records), sessions=1, maximum_calls=2 * len(records),
                records_sha256=sha(memory / 'records.json'), selection=selection,
                scope='Complete first-session teaching construction, not full-history construction or a paper score.')
    shutil.copyfile(base.HERE / SOURCE_NAME, memory / 'source' / SOURCE_NAME)
    plan['source_hashes'][SOURCE_NAME] = sha(base.HERE / SOURCE_NAME)
    finalize(memory / 'plan.json', plan)
    finalize(memory / 'ready.json', {'plan_sha256': sha(memory / 'plan.json')})
    policy = base.read(memory / 'recovery_policy.json')
    policy['maximum_http_attempts'] = plan['maximum_calls'] * 2
    finalize(memory / 'recovery_policy.json', policy)
    finalize(memory / 'recovery_ready.json', {'policy_sha256': sha(memory / 'recovery_policy.json')})
    qa_protocol.prepare(qa, memory, model, output_cap, repeats=1, retrieve_k=5)
    questions = {q['id']: q for q in base.read(qa / 'questions.json')}
    labels = base.read(qa / 'labels.json')
    finalize(qa / 'questions.json', [questions[i] for i in selected_questions])
    finalize(qa / 'labels.json', {i: labels[i] for i in selected_questions})
    qplan = base.read(qa / 'plan.json')
    qplan.update(questions=len(selected_questions), maximum_http_calls=2 * len(selected_questions),
                 questions_sha256=sha(qa / 'questions.json'), labels_sha256=sha(qa / 'labels.json'),
                 selection=selection, scope='Three first-session teaching questions; one attempt per question, no ranking claim.')
    shutil.copyfile(base.HERE / SOURCE_NAME, qa / 'source' / SOURCE_NAME)
    qplan['source_sha256'][SOURCE_NAME] = sha(base.HERE / SOURCE_NAME)
    finalize(qa / 'plan.json', qplan)
    finalize(qa / 'ready.json', {'plan_sha256': sha(qa / 'plan.json')})
    summary = {'records': len(records), 'sessions': 1, 'questions': len(selected_questions),
               'construction_stages': plan['maximum_calls'], 'qa_stages': qplan['maximum_http_calls'],
               'normal_calls': plan['maximum_calls'] + qplan['maximum_http_calls'],
               'maximum_http_attempts': policy['maximum_http_attempts'] + qplan['maximum_http_calls'],
               'selection': selection, 'api_calls': 0,
               'complete_before_qa': 'Every selected record must have a verified commit; the complete-memory guard is unchanged.'}
    write(folder / 'lesson_plan.json', summary)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--model', required=True)
    parser.add_argument('--output-cap', type=int, default=8192)
    args = parser.parse_args()
    print(json.dumps(prepare(args.folder, args.model, args.output_cap), ensure_ascii=False, indent=2))
