"""Pitch regression tests in Hz; no recordings/models needed."""
import unittest
import numpy as np
from pitch_smoothing import smooth_pitch_slips
class PitchSmoothing(unittest.TestCase):
 def test_short_octave_excursion_only(self):
  f=np.full(100,220.,dtype=np.float32);f[40:43]*=2
  smooth,m=smooth_pitch_slips(f)
  np.testing.assert_allclose(smooth,220);self.assertEqual(m['changed_frames'],3)
  self.assertEqual(m['corrected_slips'],1);self.assertEqual(f[41],440)
 def test_vibrato_is_bit_identical(self):
  t=np.arange(400)*.01;f=(220*2**((.8*np.sin(2*np.pi*6*t))/12)).astype(np.float32)
  smooth,m=smooth_pitch_slips(f)
  np.testing.assert_array_equal(smooth,f);self.assertEqual(m['changed_frames'],0)
 def test_slides_and_note_changes_preserved(self):
  for f in [np.geomspace(110,440,100),np.r_[np.full(50,220.),np.full(50,330.)],np.r_[np.full(40,220.),np.full(10,440.),np.full(50,220.)]]:
   np.testing.assert_array_equal(smooth_pitch_slips(f)[0],f)
 def test_unvoiced_boundaries_not_bridged(self):
  f=np.full(100,220.);f[40:43]=440;f[39]=0;f[70:80]=0
  np.testing.assert_array_equal(smooth_pitch_slips(f)[0],f)
  np.testing.assert_array_equal(smooth_pitch_slips(np.zeros(100))[0],np.zeros(100))
 def test_small_detuning_not_quantized(self):
  f=np.full(100,226.);f[40:43]=240
  np.testing.assert_array_equal(smooth_pitch_slips(f)[0],f)
 def test_invalid_tracks_rejected(self):
  for f in [[220,float('nan')],[-2,220],[[220,220]]]:
   with self.assertRaises(ValueError):smooth_pitch_slips(f)
if __name__=='__main__':unittest.main()
