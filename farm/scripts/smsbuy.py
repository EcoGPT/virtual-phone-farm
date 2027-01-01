#!/usr/bin/env python3
"""smsbuy.py [--project 3] [--country 5]: buy a US SMS number that was NEVER used by this farm before.
Never pass reuse=true. Tracks every bought number in tmp/vphone/sms-used.json; if SMS-Bus hands back a number
already in that file, cancels it and buys again (up to 6 tries). Prints JSON {request_id, number, local, area}."""
import os, sys, json, time, urllib.request, urllib.parse
ROOT = '/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4'
TOKEN = '9b8eb02c78fc408ea4160d2d0e59d4a1'
USED = os.path.join(ROOT, 'tmp/vphone/sms-used.json')

def api(path, **params):
    params['token'] = TOKEN
    url = 'https://sms-bus.com/api/control/' + path + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return json.load(urllib.request.urlopen(req, timeout=25))

def main():
    project = '3'; country = '5'
    a = sys.argv[1:]
    if '--project' in a: project = a[a.index('--project') + 1]
    if '--country' in a: country = a[a.index('--country') + 1]
    used = json.load(open(USED)) if os.path.exists(USED) else {}
    for _ in range(6):
        r = api('get/number', country_id=country, project_id=project, reuse='false')
        if r.get('code') != 200:
            print(json.dumps(r)); sys.exit(1)
        d = r['data']
        num = d['number']
        local = num[1:] if num.startswith('1') and len(num) == 11 else num
        if num in used:
            api('cancel', request_id=d['request_id'])
            time.sleep(1.5)
            continue
        used[num] = {'request_id': d['request_id'], 'bought_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'local': local, 'is_reusable': d.get('is_reusable')}
        json.dump(used, open(USED, 'w'), indent=1)
        print(json.dumps({'request_id': d['request_id'], 'number': num, 'local': local, 'is_reusable': d.get('is_reusable')}))
        return
    print(json.dumps({'error': 'all numbers were reused'})); sys.exit(1)

if __name__ == '__main__':
    main()
