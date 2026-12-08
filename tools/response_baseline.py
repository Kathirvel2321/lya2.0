"""Summarize content-free response timings from a CSV file."""
import argparse
import csv
import json
import math
import re
from collections import Counter, defaultdict
from statistics import median


TIMINGS = ('transcript_ms', 'text_ms', 'audio_ms')
COLUMNS = ('device', 'input', 'run', 'status', *TIMINGS)
MAX_TURN_MS = 60 * 60 * 1000
CATEGORIES = {
    'device': {'laptop', 'iphone'},
    'input': {'typed', 'spoken'},
    'run': {'cold', 'warm'},
    'status': {'ok', 'retry', 'error'},
}


def read_samples(stream):
    rows = csv.DictReader(stream, strict=True)
    if rows.fieldnames != list(COLUMNS):
        raise ValueError('Expected columns: ' + ','.join(COLUMNS))
    for row in rows:
        line = rows.line_num
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f'Line {line}: unexpected number of columns.')
        for column, choices in CATEGORIES.items():
            if row[column] not in choices:
                raise ValueError(f'Line {line}: invalid {column}.')
        timings = {}
        for column in TIMINGS:
            value = row[column]
            if value == '':
                continue
            try:
                duration = float(value)
            except ValueError:
                raise ValueError(f'Line {line}: {column} must be a number.') from None
            if not math.isfinite(duration) or not 0 <= duration <= MAX_TURN_MS:
                raise ValueError(f'Line {line}: {column} must be between 0 and {MAX_TURN_MS} ms.')
            timings[column] = duration
        if row['input'] == 'typed' and 'transcript_ms' in timings:
            raise ValueError(f'Line {line}: typed requests do not have transcripts.')
        if bool(timings) != (row['status'] == 'ok'):
            raise ValueError(f'Line {line}: record timings only for successful turns.')
        yield tuple(row[column] for column in ('device', 'input', 'run')), row['status'], timings


def summarize(samples):
    groups = defaultdict(list)
    for group, status, timings in samples:
        groups[group].append((status, timings))
    if not groups:
        raise ValueError('The baseline contains no samples.')

    report = []
    for (device, input_mode, run), rows in sorted(groups.items()):
        outcomes = Counter(status for status, _ in rows)
        metrics = {}
        for metric in TIMINGS:
            values = sorted(timings[metric] for _, timings in rows if metric in timings)
            if values:
                count = len(values)
                metrics[metric] = {
                    'samples': count,
                    'median_ms': median(values),
                    # With fewer than 20 samples, p95 is only the maximum.
                    'p95_ms': values[math.ceil(count * .95) - 1] if count >= 20 else None,
                }
        report.append({'device': device, 'input': input_mode, 'run': run,
                       'outcomes': dict(outcomes), 'timings': metrics})
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv_file')
    parser.add_argument('--revision', required=True, help='Git commit, optionally followed by +dirty.')
    parser.add_argument('--source', required=True, choices=('live', 'fixture'))
    args = parser.parse_args(argv)
    if not re.fullmatch(r'[0-9a-f]{7,40}(?:\+dirty)?', args.revision):
        parser.error('--revision must be a Git commit hash, optionally followed by +dirty.')
    try:
        with open(args.csv_file, encoding='utf-8-sig', newline='') as stream:
            groups = summarize(read_samples(stream))
    except (OSError, UnicodeError, csv.Error):
        parser.error('Could not read a valid UTF-8 CSV file.')
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps({'revision': args.revision, 'source': args.source, 'groups': groups},
                     indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
