import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def submit(data):
    url = os.getenv("COMMITSENSE_URL", "http://127.0.0.1:8000")
    request = Request(url.rstrip('/') + '/predict', data=json.dumps(data).encode(),
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=45) as response:
        return json.load(response)


def run(stream, send=submit):
    diff = stream.read(12289)
    if not diff.strip():
        raise ValueError('Нет изменений. Проверьте git diff --cached')
    if len(diff.encode()) > 12288:
        raise ValueError('Патч больше 12 КиБ. Выберите один файл')
    return send({'diff': diff})['title']


def main():
    try:
        print(run(sys.stdin))
    except HTTPError as err:
        sys.exit(f'HTTP {err.code}: запрос отклонён')
    except (OSError, ValueError) as err:
        sys.exit(str(err))


if __name__ == '__main__':
    main()
