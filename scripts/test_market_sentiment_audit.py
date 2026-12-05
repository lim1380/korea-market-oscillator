import copy
import datetime as dt
import unittest
from validate_market_sentiment import audit_market_sentiment, COMPONENTS


def fixture():
    dates = [(dt.date(2023, 1, 1) + dt.timedelta(days=i)).strftime('%Y%m%d') for i in range(799)]
    m = {'score': 40.0, 'week': 40.0, 'month': 40.0, 'year_avg': 40.0,
         'history': [{'date': d, 'score': None if i < 503 else 40.0} for i, d in enumerate(dates)],
         'components': [{'name': n, 'score': 40.0, 'observations': 252} for n in sorted(COMPONENTS)]}
    return {'history': [{'date': d} for d in dates],
            'market_sentiment': {'KOSPI': copy.deepcopy(m), 'KOSDAQ': copy.deepcopy(m)}}


class MarketSentimentAuditTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(audit_market_sentiment(fixture()), [])

    def test_missing_market(self):
        d = fixture(); del d['market_sentiment']['KOSPI']
        self.assertTrue(audit_market_sentiment(d))

    def test_date_mismatch(self):
        d = fixture(); d['market_sentiment']['KOSPI']['history'][-1]['date'] = '20990101'
        self.assertTrue(audit_market_sentiment(d))

    def test_bad_component(self):
        d = fixture(); d['market_sentiment']['KOSDAQ']['components'][0]['observations'] = 251
        self.assertTrue(audit_market_sentiment(d))

    def test_bad_score(self):
        d = fixture(); d['market_sentiment']['KOSPI']['score'] = 101
        self.assertTrue(audit_market_sentiment(d))

    def test_component_mean(self):
        d = fixture(); d['market_sentiment']['KOSPI']['components'][0]['score'] = 80.0
        self.assertTrue(audit_market_sentiment(d))

    def test_week_mismatch(self):
        d = fixture(); d['market_sentiment']['KOSDAQ']['week'] = 50.0
        self.assertTrue(audit_market_sentiment(d))

    def test_year_average_mismatch(self):
        d = fixture(); d['market_sentiment']['KOSPI']['year_avg'] = 50.0
        self.assertTrue(audit_market_sentiment(d))

    def test_rounding_tolerance(self):
        d = fixture(); m = d['market_sentiment']['KOSPI']; m['year_avg'] = 40.1
        self.assertEqual(audit_market_sentiment(d), [])


if __name__ == '__main__':
    unittest.main()
