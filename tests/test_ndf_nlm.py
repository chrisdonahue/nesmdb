"""NDF <-> NLM: redundancy removal, volatile fields, documented lossiness."""

import pytest

import synth
from nesmdb.vgm import ndf_nlm, ndf_to_ndr, ndf_to_nlm, ndr_to_ndf, nlm_to_ndf, vgm_to_ndr


def nlm_of(commands):
  vgm = synth.build_vgm(commands)
  return ndf_to_nlm(ndr_to_ndf(vgm_to_ndr(vgm)))


def replay_registers(ndr):
  """Replay an NDR's APU writes and return the final ``{reg: value}`` state."""
  regs = {}
  for comm in ndr:
    if comm[0] == 'apu':
      regs[int(comm[1], 16)] = int(comm[2], 16)
  return regs


class TestSyntax:
  def test_clock_is_carried_through_unchanged(self, melody_vgm):
    nlm = ndf_to_nlm(ndr_to_ndf(vgm_to_ndr(melody_vgm)))
    assert nlm[0] == ('clock', synth.NTSC_CLOCK)

  def test_commands_are_two_tuples(self, melody_vgm):
    nlm = ndf_to_nlm(ndr_to_ndf(vgm_to_ndr(melody_vgm)))
    for comm in nlm[1:]:
      assert len(comm) == 2
      assert isinstance(comm[0], str)
      assert isinstance(comm[1], int)

  def test_waits_use_the_short_name(self, melody_vgm):
    nlm = ndf_to_nlm(ndr_to_ndf(vgm_to_ndr(melody_vgm)))
    assert [c for c in nlm if c[0] == 'w'] == [
        ('w', 735), ('w', 2000), ('w', 898), ('w', 1)]

  def test_function_names_are_channel_underscore_function(self, melody_vgm):
    nlm = ndf_to_nlm(ndr_to_ndf(vgm_to_ndr(melody_vgm)))
    for name, _ in nlm[1:]:
      if name == 'w':
        continue
      ch, func = name.split('_')
      assert ch in ['p1', 'p2', 'tr', 'no', 'dm', 'ch', 'fc']
      assert len(func) == 2


class TestFiltering:
  def test_unchanged_fields_are_dropped(self):
    # Writing the same volume twice must only appear once.
    nlm = nlm_of([synth.apu(0x15, 0x01),
                  synth.apu(0x00, 0x0f), synth.wait(1),
                  synth.apu(0x00, 0x0f), synth.wait(1)])
    assert [c for c in nlm if c[0] == 'p1_vo'] == [('p1_vo', 15)]

  def test_changed_fields_are_kept(self):
    nlm = nlm_of([synth.apu(0x15, 0x01),
                  synth.apu(0x00, 0x0f), synth.wait(1),
                  synth.apu(0x00, 0x0a), synth.wait(1)])
    assert [c for c in nlm if c[0] == 'p1_vo'] == [('p1_vo', 15), ('p1_vo', 10)]

  @pytest.mark.parametrize('func', ndf_nlm._DELETE)
  def test_deleted_functions_never_appear(self, func):
    nlm = nlm_of(synth.all_channel_commands(include_filtered=False))
    assert not [c for c in nlm if c[0] == func]

  @pytest.mark.parametrize('func', ndf_nlm._VOLATILE)
  def test_volatile_functions_survive_repetition(self, func):
    """Length-counter loads and channel enables retrigger, so repeats matter."""
    ch, fn = func.split('_')
    if ch == 'ch':
      writes = [synth.apu(0x15, 0x0f), synth.wait(1)] * 3
      expected_min = 3
    elif ch == 'fc':
      writes = [synth.apu(0x17, 0x00), synth.wait(1)] * 3
      expected_min = 3
    else:
      reg = {'p1': 0x03, 'p2': 0x07, 'tr': 0x0b, 'no': 0x0f}[ch]
      writes = [synth.apu(0x15, 0x0f)] + [synth.apu(reg, 0x08), synth.wait(1)] * 3
      expected_min = 3
    nlm = nlm_of(writes)
    assert len([c for c in nlm if c[0] == func]) >= expected_min

  def test_sweeping_channels_keep_every_timer_low_write(self):
    # p1_tl is normally deduplicated, but must be preserved while the sweep
    # unit is enabled because the sweep rewrites the timer behind the scenes.
    writes = [synth.apu(0x15, 0x01), synth.apu(0x01, 0x8f)]
    writes += [synth.apu(0x02, 0x40), synth.wait(1)] * 3
    nlm = nlm_of(writes)
    assert len([c for c in nlm if c[0] == 'p1_tl']) == 3

  def test_non_sweeping_channels_deduplicate_timer_low(self):
    writes = [synth.apu(0x15, 0x01), synth.apu(0x01, 0x08)]
    writes += [synth.apu(0x02, 0x40), synth.wait(1)] * 3
    nlm = nlm_of(writes)
    assert len([c for c in nlm if c[0] == 'p1_tl']) == 1

  def test_nlm_is_not_longer_than_the_ndf_it_came_from(self, melody_vgm):
    ndf = ndr_to_ndf(vgm_to_ndr(melody_vgm))
    assert len(ndf_to_nlm(ndf)) <= len(ndf)


class TestRoundTrip:
  @pytest.mark.parametrize('commands', [
      synth.simple_melody_commands(),
      synth.all_channel_commands(include_filtered=False),
  ])
  def test_waits_are_preserved_exactly(self, commands):
    vgm = synth.build_vgm(commands)
    ndr = vgm_to_ndr(vgm)
    ndf = ndr_to_ndf(ndr)
    ndr2 = ndf_to_ndr(nlm_to_ndf(ndf_to_nlm(ndf)))
    assert [c for c in ndr2 if c[0] == 'wait'] == \
        [c for c in ndr if c[0] == 'wait']

  def test_lossiness_is_confined_to_the_deleted_functions(self):
    """The NLM round trip may lose exactly two bits, and nothing else.

    ``_DELETE`` drops the DMC enable bit of 0x15 (``ch_dm``) and the
    IRQ-inhibit bit of 0x17 (``fc_iq``).  Redundant writes -- a write that
    sets a field to the value it already holds -- are also elided, so the
    invariant is over the resulting *register file*, not the command list.
    """
    vgm = synth.build_vgm(synth.all_channel_commands(include_filtered=False))
    ndr = vgm_to_ndr(vgm)
    ndf = ndr_to_ndf(ndr)
    ndr2 = ndf_to_ndr(nlm_to_ndf(ndf_to_nlm(ndf)))

    before = replay_registers(ndr)
    after = replay_registers(ndr2)

    for reg in sorted(set(before) | set(after)):
      expected = before.get(reg, 0)
      if reg == 0x15:
        expected &= ~0x10        # DMC enable dropped
      elif reg == 0x17:
        expected &= ~0x40        # IRQ inhibit dropped
      assert after.get(reg, 0) == expected, \
          'register 0x{:02x}: {} -> {}'.format(reg, expected, after.get(reg))

  def test_register_write_order_is_preserved(self):
    """Surviving writes must stay in their original relative order."""
    vgm = synth.build_vgm(synth.all_channel_commands(include_filtered=False))
    ndr = vgm_to_ndr(vgm)
    ndr2 = ndf_to_ndr(nlm_to_ndf(ndf_to_nlm(ndr_to_ndf(ndr))))
    before = [c[1] for c in ndr if c[0] == 'apu']
    after = [c[1] for c in ndr2 if c[0] == 'apu']
    # after is a subsequence of before
    it = iter(before)
    assert all(reg in it for reg in after), (before, after)

  def test_nlm_round_trip_is_stable(self, melody_vgm):
    ndf = ndr_to_ndf(vgm_to_ndr(melody_vgm))
    nlm = ndf_to_nlm(ndf)
    assert ndf_to_nlm(nlm_to_ndf(nlm)) == nlm

  def test_unknown_ndf_command_is_rejected(self):
    with pytest.raises(NotImplementedError):
      ndf_to_nlm([('clock', synth.NTSC_CLOCK), ('bogus',)])


class TestNlmToNdf:
  def test_atom_grouping_is_rebuilt(self):
    nlm = [('clock', synth.NTSC_CLOCK),
           ('p1_vo', 15), ('p1_du', 3), ('p1_tl', 64), ('w', 1)]
    ndf = [c for c in nlm_to_ndf(nlm) if c[0] == 'apu']
    # vo and du share register offset 0 (one atom); tl is offset 2 (next atom).
    assert [(c[2], c[4], c[5]) for c in ndf] == [
        ('vo', 0, 0), ('du', 0, 0), ('tl', 1, 2)]

  def test_repeating_a_function_starts_a_new_atom(self):
    nlm = [('clock', synth.NTSC_CLOCK),
           ('p1_vo', 15), ('p1_vo', 7), ('w', 1)]
    ndf = [c for c in nlm_to_ndf(nlm) if c[0] == 'apu']
    assert [c[4] for c in ndf] == [0, 1]

  def test_wait_resets_atom_state(self):
    nlm = [('clock', synth.NTSC_CLOCK),
           ('p1_vo', 15), ('p1_tl', 1), ('w', 1), ('p1_vo', 7)]
    ndf = [c for c in nlm_to_ndf(nlm) if c[0] == 'apu']
    assert [c[4] for c in ndf] == [0, 1, 0]
