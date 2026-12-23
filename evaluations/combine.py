"""Combine disjoint real run shards; never fill in missing observations."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from evaluations.runner import summarize


def combine(reports):
    records = {}
    for report in reports:
        for record in report['results']:
            if record['id'] in records:
                raise ValueError(f"Duplicate intent ID {record['id']}; do not silently cherry-pick attempts")
            records[record['id']] = record
    combined = dict(reports[0])
    combined['results'] = [records[key] for key in sorted(records)]
    combined['selected_ids'] = sorted(records)
    combined['summary'] = summarize(combined['results'])
    combined['combined_at'] = datetime.now(timezone.utc).isoformat()
    combined.pop('finished_at', None)
    combined['notes'] = [
        'Combined disjoint shards from actual executions, not a single uninterrupted run.',
        'An input shard without finished_at was interrupted; unsaved in-flight work and its cleanup are unknown.',
        'Failures, timeouts and connection errors are retained; no attempts are replaced by this merger.',
        'Usage on failed turns may be partial; cost remains unknown, not zero.',
        'No route ETA is inferred from accelerated order lifecycle simulation.',
    ]
    return combined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', nargs='+')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    report = combine([json.loads(Path(p).read_text(encoding='utf-8')) for p in args.reports])
    report['source_reports'] = args.reports
    Path(args.output).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(report['summary'], indent=2))
    print('Report:', args.output)


if __name__ == '__main__':
    main()
