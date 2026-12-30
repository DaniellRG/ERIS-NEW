"""Exercise the real Windows PowerShell filter without reading the PC's notifications."""
import json
import os
import subprocess

import pytest

from core.bar_notices import FILTER, POWERSHELL

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell only")

FAKE = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$listener = [pscustomobject]@{}
$listener | Add-Member ScriptMethod GetAccessStatus { 'Allowed' }
function Toast($id, $when) {
    $n = [pscustomobject]@{
        AppInfo = @{AppUserModelId=$id}
        CreationTime = [DateTimeOffset]::FromUnixTimeMilliseconds($when)
    }
    $n | Add-Member ScriptProperty Notification {
        if ($this.AppInfo.AppUserModelId -ne 'chosen' -or !$request.preview) { throw 'Private' }
        $v = [pscustomobject]@{}
        $v | Add-Member ScriptMethod GetBinding { $this }
        $v | Add-Member ScriptMethod GetTextElements { @(@{Text='¡Hola!'}, @{Text='Qué tal'}) }
        return @{Visual=$v}
    }
    return $n
}
function Read-Toasts {
    Toast 'chosen' 100
    Toast 'other' 120
}
"""


def test_only_fresh_allowed_toasts_leave_the_reader_and_only_when_requested():
    args = [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", FAKE + FILTER]
    request = dict(apps=["chosen"], after=80, until=130, preview=False)
    requests = [request, dict(request, preview=True), dict(request, after=100),
                dict(request, apps=["ch*"]), dict(request, until=99)]
    result = subprocess.run(args, input=b"".join((json.dumps(x) + "\n").encode() for x in requests),
                            timeout=12, capture_output=True)
    assert result.returncode == 0 and not result.stderr
    assert [json.loads(line) for line in result.stdout.splitlines()] == [
        {"id": "chosen"}, {"id": "chosen", "text": "¡Hola! Qué tal"}, {}, {}, {}]
