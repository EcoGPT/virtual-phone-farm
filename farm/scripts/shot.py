#!/usr/bin/env python3
"""shot.py <out.jpg>: grab a real JPEG via screen.screenshot RPC (avoids black PNG screenshots)."""
import os, sys, json, base64, subprocess
here = os.path.dirname(os.path.abspath(__file__))
out = sys.argv[1]
raw = subprocess.run(['python3','-I', os.path.join(here,'vq.py'), 'rpc', 'screen.screenshot', '{}'], capture_output=True, text=True).stdout
j = json.loads(raw); r = j.get('result', {})
open(out,'wb').write(base64.b64decode(r['data']))
print(out, r.get('bytes'))
