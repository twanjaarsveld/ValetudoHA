"""An in-process authenticated SSH server (no actual robots or private keys)."""
import asyncio
import io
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
                if cmd.startswith('if [ -x /usr/bin/uart_test ]'):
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
                    self.played.append(await proc.stdin.read());proc.exit(0)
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

    async def test_reject_wrong_host_and_path(self):
        with self.assertRaises(asyncssh.HostKeyNotVerifiable):
            await ssh_audio.check(self.coordinator,{**self.settings,'host_key':asyncssh.generate_private_key('ssh-rsa').export_public_key().decode()})
        with self.assertRaises(ValueError):
            await ssh_audio.replace_sound(self.coordinator,self.settings,'../foo.wav',wav_data(1))
        self.assertEqual(self.sounds,{'start.wav':wav_data(1),'charging.wav':wav_data(2)})
