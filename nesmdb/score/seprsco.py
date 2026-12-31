"""exprsco <-> seprsco (separated score).

A seprsco is ``(rate, nsamps, score)`` where ``score`` is a
``(nframes, 4) uint8`` array of MIDI note numbers only: the four voices stay
separate but velocity and timbre are discarded.  The conversion is
intentionally lossy; ``seprsco_to_exprsco`` restores a fixed velocity of 15
(0 for triangle, which has no volume control).
"""

import numpy as np


def exprsco_to_seprsco(exprsco):
  rate, nsamps, score = exprsco

  seprsco = score[:, :, 0]

  return (rate, nsamps, seprsco)


def seprsco_to_exprsco(seprsco):
  rate, nsamps, score = seprsco

  score_len = score.shape[0]

  exprsco = np.zeros((score_len, 4, 3), dtype=np.uint8)

  exprsco[:, :, 0] = score
  
  exprsco[:, :, 1] = 15
  exprsco[:, 2, 1] = 0

  return (rate, nsamps, exprsco)
