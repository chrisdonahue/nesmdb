#!/usr/bin/env python3
"""Measure the discovered ``vgm2wav`` and print the figures as JSON.

    python scripts/qualify_renderer.py [--out report.json]

The test suite asserts that the renderer is within tolerance. This prints by
how much, and a digest of the rendered samples, so that results from
different platforms and compilers can be compared. Every input is synthetic
and generated here; run it from a source checkout with ``nesmdb`` installed.
"""

import argparse
import hashlib
import json
import os
import platform
import sys

import numpy as np

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests'))

import synth  # noqa: E402
from nesmdb import cycle, renderer  # noqa: E402
from nesmdb.vgm import vgm_simplify, vgm_to_wav  # noqa: E402

PULSE_ON = {
    'p1': [(0x15, 0x01), (0x00, 0xbf), (0x01, 0x08)],
    'p2': [(0x15, 0x02), (0x04, 0xbf), (0x05, 0x08)],
    'tr': [(0x15, 0x04), (0x08, 0xff)],
}
TIMER_REGS = {'p1': (0x02, 0x03), 'p2': (0x06, 0x07), 'tr': (0x0a, 0x0b)}
CLOCKS = {'ntsc': synth.NTSC_CLOCK, 'pal': synth.PAL_CLOCK}
TIMERS = (0x07e, 0x0fd, 0x1ab, 0x3f8)


def tone(channel, timer, clock, pre=(), nsamps=44100):
  lo, hi = TIMER_REGS[channel]
  return synth.build_vgm(
      [synth.apu(0x17, 0x40)]
      + [synth.apu(r, v) for r, v in PULSE_ON[channel]] + list(pre)
      + [synth.apu(lo, timer & 0xff), synth.apu(hi, (timer >> 8) | 0x08),
         synth.wait(nsamps)], clock=clock)


def peak_hz(wav):
  """Fundamental via a Hann-windowed FFT with parabolic interpolation."""
  spectrum = np.abs(np.fft.rfft((wav - wav.mean()) * np.hanning(len(wav))))
  k = int(np.argmax(spectrum[1:])) + 1
  a, b, c = np.log(spectrum[k - 1:k + 2] + 1e-30)
  return (k + 0.5 * (a - c) / (a - 2 * b + c)) * 44100. / len(wav)


def pcm(wav):
  """The renderer's 16-bit samples, recovered from nesmdb's float32."""
  return np.rint(wav.astype(np.float64) * 32767.).astype('<i2')


def onset(wav):
  return int(np.argmax(np.abs(wav) > 0))


def measure():
  fixtures = {
      'melody': synth.build_vgm(synth.score_melody_commands()),
      'simple': synth.build_vgm(synth.simple_melody_commands()),
      'all_channels': vgm_simplify(
          synth.build_vgm(synth.all_channel_commands()))[0],
      'silence': synth.build_vgm([synth.apu(0x15, 0x00), synth.wait(4410)]),
  }
  cents = {}
  for region, clock in CLOCKS.items():
    for channel in TIMER_REGS:
      for timer in TIMERS:
        vgm = tone(channel, timer, clock)
        name = '{}_{}_{:03x}'.format(channel, region, timer)
        fixtures[name] = vgm
        expected = clock / ((32 if channel == 'tr' else 16) * (timer + 1))
        cents[name] = float(
            1200 * np.log2(peak_hz(vgm_to_wav(vgm)) / expected))

  base = onset(vgm_to_wav(tone('p1', 0xfd, synth.NTSC_CLOCK, nsamps=4410)))
  timing = {}
  for name, waits, nsamps in [
      ('0x61', [synth.wait(1000)], 1000),
      ('0x61_max', [synth.wait(65535)], 65535),
      ('0x62', [synth.wait_ntsc_frame()] * 3, 3 * 735),
      ('0x63', [synth.wait_pal_frame()] * 2, 2 * 882),
      ('0x7n', [synth.wait_short(n) for n in (16, 7, 1)], 24)]:
    wav = vgm_to_wav(tone('p1', 0xfd, synth.NTSC_CLOCK, waits, 4410))
    timing[name] = onset(wav) - base - nsamps

  full = synth.build_vgm(synth.all_channel_commands(include_filtered=False))
  flags = {'p1': 'nop1', 'p2': 'nop2', 'tr': 'notr', 'no': 'nono'}
  solo = {c: float(np.abs(vgm_to_wav(vgm_simplify(
      full, **{f: True for k, f in flags.items() if k != c})[0])).max())
      for c in flags}
  muted = vgm_simplify(full, **{f: True for f in flags.values()})[0]

  report = {
      'platform': platform.platform(),
      'machine': platform.machine(),
      'python': platform.python_version(),
      'renderer': renderer.find_renderer(),
      'pitch_error_cents': cents,
      'max_abs_pitch_error_cents': max(abs(c) for c in cents.values()),
      'output_latency_samples': base,
      'timing_error_samples': timing,
      'length_minus_declared': len(vgm_to_wav(fixtures['melody'])) - 4 * 5512,
      'solo_peak': solo,
      'all_muted_peak': float(np.abs(vgm_to_wav(muted)).max()),
      'silence_peak': float(np.abs(vgm_to_wav(fixtures['silence'])).max()),
      'distinct_outputs_in_10_renders': len(
          {vgm_to_wav(fixtures['all_channels']).tobytes()
           for _ in range(10)}),
      'pcm_sha256': {
          n: hashlib.sha256(pcm(vgm_to_wav(v)).tobytes()).hexdigest()
          for n, v in sorted(fixtures.items())},
  }
  with open(report['renderer'], 'rb') as f:
    report['renderer_sha256'] = hashlib.sha256(f.read()).hexdigest()
  try:
    import librosa
  except ImportError:
    report['round_trip_distance'] = None
  else:
    report['librosa'] = librosa.__version__
    report['round_trip_distance'] = {
        rep: float(cycle.vgm_dist(fixtures['melody'], cycle.vgm_cycle(
            fixtures['melody'], rep, score_rate=24.))[0])
        for rep in ('ndr', 'ndf', 'nlm', 'rawsco', 'exprsco', 'midi',
                    'seprsco', 'blndsco')}
  return report


def main():
  parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
  parser.add_argument('--out', help='also write the report to this file')
  args = parser.parse_args()
  text = json.dumps(measure(), indent=2)
  if args.out:
    with open(args.out, 'w') as f:
      f.write(text + '\n')
  print(text)


if __name__ == '__main__':
  main()
