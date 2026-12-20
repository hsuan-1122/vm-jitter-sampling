import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from analyze import analyze, load_run, sine_metrics, timing_metrics
from collect import adc_command, decode_adc
from simulate import generate
from compare import compare

class AnalysisTests(unittest.TestCase):
    def test_timing_constant_delay_not_jitter(self):
        target=np.arange(100,dtype=np.int64)*1000000
        result=timing_metrics(target,target+50000,target+50000)
        self.assertEqual(result['centered_jitter_rms_us'],0)
        self.assertEqual(result['mean_lateness_us'],50)
        self.assertEqual(result['interval_error_rms_us'],0)

    def test_harmonic_exclusion(self):
        rng=np.random.default_rng(1);t=np.arange(50000)/1000
        y=np.sin(2*np.pi*37*t)+.1*np.sin(2*np.pi*74*t)+rng.normal(0,.01,len(t))
        m,_=sine_metrics(t,y,37,1000)
        self.assertAlmostEqual(m['sine_fit_snr_db'],37,delta=.3)
        self.assertAlmostEqual(m['sine_fit_sndr_db'],20,delta=.3)

    def test_model_theory_and_export(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as root:
            path=generate(Path(root)/'model',sigma_us=20,seconds=20)
            m=analyze(path)
            self.assertAlmostEqual(m['sine_fit_snr_db'],m['timing_proxy_snr_prediction_db'],delta=.4)
            self.assertTrue((path/'analysis/timing.png').stat().st_size>1000)
            self.assertTrue((path/'analysis/signal_fft.svg').exists())
            self.assertTrue(json.loads((path/'analysis/summary.json').read_text())['simulated'])
            csvpath=path/'samples.csv';data=csvpath.read_text();csvpath.write_text(data.replace('0,0,','1,0,',1))
            with self.assertRaises(ValueError):load_run(path)

    def test_reject_mixed_rate_comparison(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as root:
            a=generate(Path(root)/'a',rate=1000,seconds=1)
            b=generate(Path(root)/'b',rate=2000,seconds=1)
            with self.assertRaises(ValueError):compare([a,b],Path(root)/'out')

    def test_adc_protocol(self):
        self.assertEqual(adc_command(0),bytes([1,128,0]))
        self.assertEqual(adc_command(7),bytes([1,240,0]))
        self.assertEqual(decode_adc(bytes([0,3,255])),1023)
        self.assertEqual(decode_adc(bytes([0,2,0])),512)
        with self.assertRaises(ValueError):decode_adc(b'')

if __name__=='__main__':unittest.main()
