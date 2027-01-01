"""Voice status, original WAV format, catalog and ephemeral transfer tests."""
import io
import sys
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

if 'valetudo_local' not in sys.modules:
    package = types.ModuleType('valetudo_local')
    package.__path__ = [str(Path(__file__).resolve().parents[1] / 'custom_components' / 'valetudo_local')]
    sys.modules['valetudo_local'] = package

from valetudo_local.voice import (VOICE, CATALOG, PackDelivery, catalog_entries, md5_hex,
    voice_snapshot, validate_wav, wav_format, ssh_supported, voice_supported)
from valetudo_local.api import RobotInfo


def make_wav(rate=16000, channels=1, width=2):
    out = io.BytesIO()
    with wave.open(out, 'wb') as f:
        f.setnchannels(channels); f.setsampwidth(width); f.setframerate(rate)
        f.writeframes(bytes(rate * channels * width // 10))
    return out.getvalue()


class VoiceTests(unittest.TestCase):
    def test_only_capable_roborock_and_s5(self):
        def info(brand, model, caps):
            return RobotInfo('one', 'Robot', brand, model, '1', frozenset(caps))
        self.assertTrue(voice_supported(info('Roborock', 'S5', [VOICE])))
        self.assertTrue(ssh_supported(info('Roborock', 'S5', [])))
        self.assertFalse(voice_supported(info('Dreame', 'S5', [VOICE])))
        self.assertFalse(ssh_supported(info('Roborock', 'S7', [VOICE])))

    def test_wav_validation_original_rate_and_playback(self):
        self.assertEqual(wav_format(make_wav(22050)), 22050)
        validate_wav(make_wav())
        for data in (make_wav(22050), make_wav(channels=2), make_wav(width=1), b'not wav', make_wav()[:-10]):
            with self.assertRaises(ValueError):
                validate_wav(data)

    def test_catalog_same_https_host_and_checksum(self):
        host = CATALOG.rsplit('/',1)[0]
        entries = []
        for i, url in enumerate([host+'/de.pkg', 'http://cnbj2.fds.api.xiaomi.com/x.pkg', 'https://evil.test/x.pkg', 'https://user@cnbj2.fds.api.xiaomi.com/x.pkg']):
            entries.append({'voice_id':i, 'voice_title':'German', 'voice_pkg_url':url, 'voice_pkg_md5':'a'*32})
        result = catalog_entries({'voice_list':entries})
        self.assertEqual(list(result), ['0'])
        self.assertEqual(result['0']['md5'], 'a'*32)
        self.assertEqual(md5_hex(b'abc'), '900150983cd24fb0d6963f7d28e17f72')

    def test_delivery_isolated_and_expiring(self):
        d=PackDelivery()
        with patch('valetudo_local.voice.monotonic',return_value=10):
            a=d.add('one', b'a'*50); b=d.add('two', b'b'*50)
            self.assertNotEqual(a,b); self.assertEqual(d.get(a),b'a'*50)
            self.assertIsNone(d.get('guess'))
            with self.assertRaises(ValueError): d.add('one', b'a'*50)
        with patch('valetudo_local.voice.monotonic',return_value=311):
            self.assertIsNone(d.get(a)); self.assertIsNone(d.get(b))

    def test_voice_progress(self):
        self.assertEqual(voice_snapshot({'currentLanguage':'va','operationStatus':{'type':'installing','progress':50}}), {'language':'va','status':'installing','progress':50})
        self.assertIsNone(voice_snapshot({}))
