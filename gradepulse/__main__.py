import argparse
import json
import os
import time
from pathlib import Path
from .engine import check, deliver, Telegram, Console
from .providers import JsonProvider
from .store import Store


def main():
    p = argparse.ArgumentParser(prog='gradepulse')
    p.add_argument('command', choices=['demo-init', 'demo-change', 'check', 'worker'])
    p.add_argument('--source', default=os.getenv('GRADEPULSE_SOURCE', 'data/demo.json'))
    p.add_argument('--db', default=os.getenv('GRADEPULSE_DB', 'data/grades.db'))
    p.add_argument('--interval', type=int, default=900)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--telegram', action='store_true')
    mode.add_argument('--demo', action='store_true')
    args = p.parse_args()
    path = Path(args.source)
    if args.command.startswith('demo-'):
        if args.command == 'demo-init':
            rows = [dict(course_id='CS101', course_name='Algorithms', assessment_id='midterm', assessment_name='Midterm', value=None),
                    dict(course_id='MA101', course_name='Mathematics', assessment_id='final', assessment_name='Final', value='82')]
        else:
            rows = json.loads(path.read_text())
            if not rows or rows[0].get('course_id') != 'CS101' or rows[0].get('assessment_id') != 'midterm':
                p.error('demo-change is only for the synthetic fixture')
            rows[0]['value'] = '92' if rows[0]['value'] != '92' else '95'
        path.parent.mkdir(parents=True, exist_ok=True)
        if args.command == 'demo-init' and path.exists():
            p.error('Source already exists; refusing overwrite')
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(rows, indent=2), encoding='utf-8')
        temp.replace(path)
        return
    if args.interval < 15:
        p.error('Minimum interval is 15 seconds')
    if not (args.telegram or args.demo):
        p.error('Choose --demo or --telegram explicitly')
    store = Store(Path(args.db))
    store.set_delivery_mode('telegram' if args.telegram else 'demo')
    provider = JsonProvider(path)
    notifier = Telegram(os.getenv('TG_TOKEN'), os.getenv('TG_CHAT_ID')) if args.telegram else Console()
    while True:
        start = time.monotonic()
        failed = False
        try:
            print(f'New events: {check(provider, store)}', flush=True)
        except Exception as exc:
            print(f'Check failed: {type(exc).__name__}', flush=True)
            failed = True
        print(f'Notifications delivered: {deliver(store, notifier)}', flush=True)
        if args.command == 'check':
            return int(failed or store.status()['pending_notifications'] > 0)
        time.sleep(max(0, args.interval - (time.monotonic() - start)))


if __name__ == '__main__':
    raise SystemExit(main())
