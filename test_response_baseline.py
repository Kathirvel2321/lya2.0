"""Check the baseline report without starting LYA or contacting any device."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools.response_baseline import COLUMNS, main, read_samples, summarize


HEADER = ','.join(COLUMNS) + '\n'


class ResponseBaselineChecks(unittest.TestCase):
    def test_groups_and_counts_outcomes_without_fabricating_timings(self):
        rows = (
            'laptop,typed,warm,ok,,100,\n'
            'laptop,typed,warm,ok,,300,700\n'
            'laptop,typed,warm,error,,,\n'
            'iphone,spoken,cold,ok,400,500,600\n'
            'iphone,spoken,warm,retry,,,\n'
        )
        cold, retry, laptop = summarize(read_samples(io.StringIO(HEADER + rows)))
        self.assertEqual(cold['timings']['transcript_ms']['median_ms'], 400)
        self.assertEqual(retry['timings'], {})
        self.assertEqual(laptop['outcomes'], {'ok': 2, 'error': 1})
        self.assertEqual(laptop['timings']['text_ms'], {
            'samples': 2, 'median_ms': 200.0, 'p95_ms': None,
        })
        self.assertEqual(laptop['timings']['audio_ms']['samples'], 1)

    def test_p95_uses_nearest_rank(self):
        rows = ''.join(f'iphone,typed,warm,ok,,{value},\n' for value in range(1, 21))
        report = summarize(read_samples(io.StringIO(HEADER + rows)))
        self.assertEqual(report[0]['timings']['text_ms']['p95_ms'], 19)

    def test_rejects_invalid_and_content_bearing_rows(self):
        for row in (
            'laptop,typed,warm,ok,50,100,\n',
            'iphone,spoken,warm,retry,100,,\n',
            'iphone,spoken,warm,ok,,,\n',
            'iphone,spoken,warm,ok,NaN,,\n',
            'iphone,spoken,warm,ok,-1,,\n',
            'iphone,spoken,warm,ok,1e99,,\n',
            'iphone,spoken,warm,ok,invalid-value,,\n',
            'iphone,spoken,warm,ok,10,,,extra\n',
            'iphone,spoken,warm,ok,10,\n',
        ):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, 'Line 2:'):
                list(read_samples(io.StringIO(HEADER + row)))
        with self.assertRaisesRegex(ValueError, 'Expected columns'):
            list(read_samples(io.StringIO(HEADER.strip() + ',reply\n')))
        with self.assertRaisesRegex(ValueError, 'no samples'):
            summarize(read_samples(io.StringIO(HEADER)))

    def test_cli_reports_revision_and_sanitizes_bad_input(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / 'runs.csv'
            args = [str(file), '--revision', '55b6c30+dirty', '--source', 'fixture']
            file.write_text(HEADER + 'iphone,spoken,cold,ok,100,200,300\n', encoding='utf-8-sig')
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(args), 0)
            report = json.loads(output.getvalue())
            self.assertEqual((report['revision'], report['source']), ('55b6c30+dirty', 'fixture'))
            file.write_text(HEADER + 'laptop,typed,warm,ok,,SYNTHETIC_SECRET,\n', encoding='utf-8')
            with redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit) as exit_info:
                main(args)
            self.assertEqual(exit_info.exception.code, 2)
            self.assertNotIn('SYNTHETIC_SECRET', error.getvalue())
