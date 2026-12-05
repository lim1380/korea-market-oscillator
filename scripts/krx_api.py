import datetime as dt
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request


class KRXError(RuntimeError):
    def __init__(self, code, endpoint, day, http_status=None):
        self.code = code
        self.endpoint = endpoint
        self.day = day
        self.http_status = http_status

        message = f'{code}: {endpoint} {day}'

        if http_status is not None:
            message += f' HTTP {http_status}'

        super().__init__(message)


def request_rows(base, endpoint, day, key):
    try:
        if not isinstance(day, str) or not re.fullmatch(r'\d{8}', day):
            raise ValueError

        dt.datetime.strptime(day, '%Y%m%d')

    except ValueError:
        raise KRXError(
            'invalid_request_date', endpoint, 'invalid'
        ) from None

    if not key:
        raise KRXError(
            'missing_credentials', endpoint, day
        )

    req = urllib.request.Request(
        base + endpoint + '?' + urllib.parse.urlencode({'basDd': day}),
        headers={
            'AUTH_KEY': key,
            'Accept': 'application/json',
            'User-Agent': 'MarketDashboardV2/1.0'
        }
    )

    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=35) as response:
                obj = json.load(response)

        except urllib.error.HTTPError as e:
            status = e.code

            if status in (401, 403):
                code = 'authorization'

            elif status == 429:
                code = 'rate_limited'

            elif status == 408 or 500 <= status <= 599:
                code = 'server_error'

            elif status in (400, 404):
                code = 'bad_request'

            else:
                code = 'http_error'

            if code != 'server_error' or attempt == 2:
                raise KRXError(
                    code, endpoint, day, status
                ) from None

        except (OSError, http.client.HTTPException):
            code = 'network_error'

            if attempt == 2:
                raise KRXError(
                    code, endpoint, day
                ) from None

        except (json.JSONDecodeError, UnicodeDecodeError):
            raise KRXError(
                'invalid_json', endpoint, day
            ) from None

        else:
            rows = (
                obj.get('OutBlock_1')
                if isinstance(obj, dict) else None
            )

            if (
                not isinstance(rows, list)
                or any(not isinstance(r, dict) for r in rows)
            ):
                raise KRXError(
                    'schema_error', endpoint, day
                )

            missing = 0

            for row in rows:
                received = row.get('BAS_DD')

                if received is None or received == '':
                    missing += 1

                elif str(received) != day:
                    raise KRXError(
                        'date_mismatch', endpoint, day
                    )

            if missing:
                if endpoint in (
                    'sto/stk_bydd_trd',
                    'sto/ksq_bydd_trd'
                ):
                    raise KRXError(
                        'response_date_missing',
                        endpoint, day
                    )

                print(
                    'KRX optional response date missing:',
                    endpoint, day, missing, flush=True
                )

            return rows

        print(
            'KRX retry:', endpoint, day,
            code, attempt + 1, '/ 3',
            flush=True
        )

        time.sleep(2 ** attempt)
