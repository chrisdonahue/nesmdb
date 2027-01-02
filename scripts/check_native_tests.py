#!/usr/bin/env python3
"""Fail unless a pytest run really exercised the native renderer.

    pytest --junitxml=report.xml
    python scripts/check_native_tests.py report.xml [--no-skips]

The native tests skip themselves when no ``vgm2wav`` is found, so a green run
does not by itself show that anything was rendered. This reads the JUnit
report and fails if the native tests are missing, or were skipped for lack of
a renderer. ``--no-skips`` rejects every skipped native test, including those
that need librosa.
"""

import argparse
import sys
import xml.etree.ElementTree as ET

NATIVE_MODULES = ('tests.test_render_native', 'tests.test_cli_render')


def check(path, no_skips=False):
  """Return ``(summary, problems)`` for the JUnit report at ``path``."""
  total = {'passed': 0, 'failed': 0, 'skipped': 0}
  native = dict(total)
  problems = []
  for case in ET.parse(path).getroot().iter('testcase'):
    name = '{}::{}'.format(case.get('classname'), case.get('name'))
    is_native = name.startswith(NATIVE_MODULES)
    skip = case.find('skipped')
    if case.find('failure') is not None or case.find('error') is not None:
      outcome = 'failed'
      problems.append('failed: ' + name)
    elif skip is not None:
      outcome = 'skipped'
      reason = skip.get('message') or ''
      if is_native and (no_skips or 'renderer' in reason):
        problems.append('skipped: {} ({})'.format(name, reason))
    else:
      outcome = 'passed'
    total[outcome] += 1
    if is_native:
      native[outcome] += 1
  if not native['passed']:
    problems.append('no native rendering test passed')
  text = '{passed} passed, {failed} failed, {skipped} skipped'
  return 'suite: {}; native rendering: {}'.format(
      text.format(**total), text.format(**native)), problems


def main():
  parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
  parser.add_argument('report')
  parser.add_argument('--no-skips', action='store_true')
  args = parser.parse_args()
  summary, problems = check(args.report, args.no_skips)
  print(summary)
  for problem in problems:
    print(problem, file=sys.stderr)
  return 1 if problems else 0


if __name__ == '__main__':
  sys.exit(main())
