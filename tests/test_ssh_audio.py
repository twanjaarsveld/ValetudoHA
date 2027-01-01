"""An in-process authenticated SSH server (no actual robots or private keys)."""
import asyncio
import io
import subprocess
import tempfile
import sys
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import asyncssh

if 'valetudo_local' not in sys.modules:
    package = types.ModuleType('valetudo_local')
    package.__path__ = [str(Path(__file__).resolve().parents[1] / 'custom_components' / 'valetudo_local')]
    sys.modules['valetudo_local'] = package

from valetudo_local import ssh_audio


def wav_data(sample):
    buffer=io.BytesIO()
    with wave.open(buffer,'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(16000);out.writeframes(bytes([sample,0])*10)
    return buffer.getvalue()


class SSHTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.key=asyncssh.generate_private_key('ssh-rsa')
        self.host=asyncssh.generate_private_key('ssh-rsa')
        self.sounds={'start.wav':wav_data(1),'charging.wav':wav_data(2)}
        self.played=[]
        allowed=self.key.convert_to_public()
        class Server(asyncssh.SSHServer):
            def begin_auth(self, username): return True
            def public_key_auth_supported(self): return True
            def validate_public_key(self, username, key): return username=='root' and key==allowed
        async def handler(proc):
            try:
                cmd=proc.command
                if cmd.startswith('test -d /mnt/data/rockrobo/sounds'):
                    proc.exit(0)
                elif cmd.startswith('cd '):
                    proc.stdout.write(b'start.wav\ncharging.wav\n');proc.exit(0)
                elif cmd.startswith('test -f'):
                    for n,v in self.sounds.items():
                        if cmd.endswith("/"+n+"'"):
                            proc.stdout.write(v);proc.exit(0);return
                    proc.exit(1)
                elif cmd.startswith("p='"):
                    data=await proc.stdin.read()
                    for n in self.sounds:
                        if cmd.startswith("p='/mnt/data/rockrobo/sounds/"+n+"'"):
                            self.sounds[n]=data;proc.exit(0);return
                    proc.exit(1)
                elif cmd.startswith('umask 077'):
                    self.played.append(await proc.stdin.read());proc.stdout.write(b"VALHA:PLAYER:uart_test:0\n");proc.exit(0)
                else: proc.exit(1)
            except Exception:
                proc.exit(1)
        self.srv=await asyncssh.create_server(Server,'127.0.0.1',0,server_host_keys=[self.host],process_factory=handler,encoding=None)
        self.port=patch.object(ssh_audio,'SSH_PORT',self.srv.get_port());self.port.start()
        self.addCleanup(self.port.stop)
        class Client:
            url='http://127.0.0.1'
            async def verify(_, ident):
                if ident!='robot-one': raise ValueError('wrong robot')
        self.coordinator=types.SimpleNamespace(client=Client(),info=types.SimpleNamespace(system_id='robot-one'))
        self.settings={'private_key':self.key.export_private_key().decode(),'host_key':self.host.export_public_key().decode()}

    async def asyncTearDown(self):
        self.srv.close();await self.srv.wait_closed()

    async def test_pinned_key_probe_replace_and_play(self):
        probe=await ssh_audio.probe(self.coordinator)
        self.assertEqual(probe['fingerprint'],self.host.get_fingerprint())
        await ssh_audio.check(self.coordinator,self.settings)
        self.assertEqual(await ssh_audio.list_sounds(self.coordinator,self.settings),['charging.wav','start.wav'])
        self.assertEqual(await ssh_audio.read_sound(self.coordinator,self.settings,'start.wav'),wav_data(1))
        await ssh_audio.replace_sound(self.coordinator,self.settings,'start.wav',wav_data(9))
        self.assertEqual(self.sounds,{'start.wav':wav_data(9),'charging.wav':wav_data(2)})
        await ssh_audio.play(self.coordinator,self.settings,wav_data(3))
        self.assertEqual(self.played,[wav_data(3)])
        large = io.BytesIO()
        with wave.open(large,'wb') as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(16000);out.writeframes(bytes(16000*2*15))
        await ssh_audio.play(self.coordinator,self.settings,large.getvalue())
        self.assertEqual(self.played[-1],large.getvalue())

    async def test_reject_wrong_host_and_path(self):
        with self.assertRaises(asyncssh.HostKeyNotVerifiable):
            await ssh_audio.check(self.coordinator,{**self.settings,'host_key':asyncssh.generate_private_key('ssh-rsa').export_public_key().decode()})
        with self.assertRaises(ValueError):
            await ssh_audio.replace_sound(self.coordinator,self.settings,'../foo.wav',wav_data(1))
        self.assertEqual(self.sounds,{'start.wav':wav_data(1),'charging.wav':wav_data(2)})


class PlaybackShellTests(unittest.TestCase):
    def test_player_fallback_and_cleanup(self):
        # Execute the very shell script used on the S5 (not just a mocked SSH response).
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); first=root/'sox'; second=root/'uart_test'; tmp=root/'recording.wav'
            first.write_text('#!/bin/sh\necho "Device or resource busy" >&2\nexit 1\n');first.chmod(0o700)
            second.write_text('#!/bin/sh\n[ "$1" = "-e" ] && [ -s "$2" ]\n');second.chmod(0o700)
            data=wav_data(7)
            players=(("sox",str(first),("{file}","-d")),("uart_test",str(second),("-e","{file}")))
            with patch.object(ssh_audio,'PLAYERS',players):
                result=subprocess.run(['sh','-c',ssh_audio._player_script(str(tmp),len(data))],input=data,capture_output=True)
            self.assertEqual(result.returncode,0)
            self.assertIn(b'VALHA:PLAYER:sox:1',result.stdout)
            self.assertIn(b'VALHA:PLAYER:uart_test:0',result.stdout)
            self.assertFalse(tmp.exists())

    def test_missing_player_and_failed_transfer_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d)/'audio.wav';data=wav_data(1)
            with patch.object(ssh_audio,'PLAYERS',()):
                result=subprocess.run(['sh','-c',ssh_audio._player_script(str(tmp),len(data))],input=data,capture_output=True)
                self.assertEqual(result.returncode,43)
                with self.assertRaisesRegex(ssh_audio.PlaybackError,'No supported audio player'):
                    ssh_audio._playback_result(types.SimpleNamespace(exit_status=result.returncode,stdout=result.stdout,stderr=result.stderr))
                result=subprocess.run(['sh','-c',ssh_audio._player_script(str(tmp),len(data)+1)],input=data,capture_output=True)
                self.assertEqual(result.returncode,42)
                self.assertFalse(tmp.exists())

    def test_specific_errors_do_not_echo_remote_output(self):
        result=types.SimpleNamespace(exit_status=44,stdout=b'VALHA:PLAYER:uart_test:1\nprivate_key=secret',stderr=b'private_key=secret; Device or resource busy')
        with self.assertRaises(ssh_audio.PlaybackError) as err:
            ssh_audio._playback_result(result)
        self.assertIn('uart_test exit 1',str(err.exception));self.assertIn('busy',str(err.exception));self.assertNotIn('secret',str(err.exception))
