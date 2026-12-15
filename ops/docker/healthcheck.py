import http.client
import os
import sys


port = int(sys.argv[1])
allowed_hosts = (name.strip() for name in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(','))
host = next((name.lstrip('.') for name in allowed_hosts if name not in ('', '*')), 'localhost')
connection = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
try:
    connection.request('GET', '/health/ready/', headers={'Host': host, 'X-Forwarded-Proto': 'https'})
    with connection.getresponse() as response:
        if response.status != 200:
            raise SystemExit(f'Unexpected health status: {response.status}')
finally:
    connection.close()
