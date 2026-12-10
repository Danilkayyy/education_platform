import os
import sys
import urllib.request


port = int(sys.argv[1])
allowed_hosts = (name.strip() for name in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(','))
host = next((name.lstrip('.') for name in allowed_hosts if name not in ('', '*')), 'localhost')
request = urllib.request.Request(
    f'http://127.0.0.1:{port}/login/',
    headers={'Host': host, 'X-Forwarded-Proto': 'https'},
)
with urllib.request.urlopen(request, timeout=3) as response:
    if response.status != 200:
        raise SystemExit(f'Unexpected health status: {response.status}')
