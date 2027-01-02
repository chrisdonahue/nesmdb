import pytest

import synth


@pytest.fixture
def melody_vgm():
  """A short, well-formed NTSC VGM exercising all wait forms and pulse 1."""
  return synth.build_vgm(synth.simple_melody_commands())


@pytest.fixture
def all_channel_vgm():
  """A VGM touching every channel plus filtered expansion-chip writes.

  Must be run through ``vgm_simplify`` before ``vgm_to_ndr``.
  """
  return synth.build_vgm(synth.all_channel_commands())


@pytest.fixture
def all_channel_plain_vgm():
  """Same channels, but with no expansion-chip writes, so NDR-parseable."""
  return synth.build_vgm(synth.all_channel_commands(include_filtered=False))


@pytest.fixture
def renderer_reset():
  """Undo any process-wide renderer override a test installs."""
  from nesmdb import renderer
  before = renderer.get_renderer()
  yield renderer
  renderer.set_renderer(before)


@pytest.fixture(scope='session')
def score_ndf():
  """NDF for a four-note melody long enough to downsample meaningfully."""
  from nesmdb.vgm import ndr_to_ndf, vgm_to_ndr
  vgm = synth.build_vgm(synth.score_melody_commands())
  return ndr_to_ndf(vgm_to_ndr(vgm))


@pytest.fixture(scope='session')
def score_rawsco(score_ndf):
  from nesmdb.score import ndf_to_rawsco
  return ndf_to_rawsco(score_ndf)


@pytest.fixture(scope='session')
def score_exprsco(score_rawsco):
  from nesmdb.score import rawsco_to_exprsco
  return rawsco_to_exprsco(score_rawsco)
