"""Verify native Windows offline protection without changing firewall policy."""
import os
from pathlib import Path
import socket
import sys

GROUP = 'Local Music Studio Offline'


def protected_programs(root):
    root = Path(root)
    return [root / 'runtime/python.exe', root / 'runtime/pythonw.exe',
            *[root / 'runtime/tools' / (name + '.exe') for name in ('ffmpeg', 'ffprobe', 'ffplay')],
            root / 'engines/ace-step/native/checkpoint-engine/ace-synth.exe']


def offline_check():
    if os.name != 'nt':
        raise RuntimeError('Native Windows offline verification requires Windows.')
    import win32com.client
    root = Path(__file__).resolve().parent
    expected = {str(p.resolve()).casefold() for p in protected_programs(root)}
    try:
        policy = win32com.client.Dispatch('HNetCfg.FwPolicy2')
        active = int(policy.CurrentProfileTypes)
        for profile in (1, 2, 4):
            enabled = policy._oleobj_.Invoke(policy._oleobj_.GetIDsOfNames('FirewallEnabled'), 0, 2, True, profile)
            if active & profile and not enabled:
                raise RuntimeError('Windows Firewall must be enabled for your current network.')
        found = set()
        for rule in policy.Rules:
            if (rule.Grouping == GROUP and rule.Enabled and rule.Direction == 2 and
                    rule.Action == 0 and int(rule.Profiles) & 7 == 7 and int(rule.Protocol) == 256 and
                    str(rule.RemoteAddresses).strip() == '*'):
                found.add(str(Path(os.path.expandvars(rule.ApplicationName)).resolve()).casefold())
        if not expected.issubset(found):
            raise RuntimeError('Offline firewall rules are missing. Run Install.cmd / Repair offline protection.')
        if str(Path(sys.executable).resolve()).casefold() not in expected:
            raise RuntimeError('Open the app with its installed Windows launcher, not a different Python.')
        with socket.socket() as connection:
            connection.settimeout(2)
            error = connection.connect_ex(('1.1.1.1', 443))
        if error != 10013:
            raise RuntimeError('The Windows outbound block could not be verified. Processing was stopped.')
        return {'interfaces': [], 'outbound_connect_errno': error,
                'method': 'Windows Firewall per-program outbound block', 'protected_programs': len(expected)}
    except RuntimeError as error:
        raise RuntimeError('Offline protection: '+str(error)) from error
    except Exception as error:
        raise RuntimeError('Windows offline protection could not be checked. Run Install.cmd to repair it.') from error


if __name__ == '__main__':
    import json
    print(json.dumps(offline_check()))
