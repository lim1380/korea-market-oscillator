"""Offline synthetic test. No live market data or credentials required."""
import datetime as dt, tempfile, unittest, sys
from pathlib import Path
import numpy as np, pandas as pd
import dashboard_v2 as m

class DashboardTests(unittest.TestCase):
    def test_vcp(self):
        # Construct three successively smaller pullbacks, ending at the final pivot.
        xp=[0,10,22,35,43,55,63,75,80,89]
        yp=[80,120,90,118,100,117,110,116,113,116]
        c=np.interp(np.arange(90),xp,yp)
        vol=np.r_[np.full(40,1000.),np.full(10,500.)]
        result=m.vcp(c+.1,c-.1,c[-1],vol,c[-2]);self.assertIsNotNone(result)
        self.assertGreaterEqual(result['count'],2);self.assertTrue(all(x>y for x,y in zip(result['depth'],result['depth'][1:])));self.assertLess(result['dry'],1)
        self.assertEqual(result['status'],'VCP 후보')
        self.assertIsNone(m.vcp(np.ones(90),np.ones(90),1,np.ones(50)))
    def test_percentile(self):
        a=pd.Series(np.arange(252.));self.assertAlmostEqual(m.percentile(a).iloc[-1],100*251.5/252)
        self.assertTrue(np.isnan(m.percentile(a).iloc[-2]))
    def test_end_to_end(self):
        old=(m.DATA,m.DAYS,m.WEB)
        with tempfile.TemporaryDirectory() as t:
            m.DATA=Path(t)/'raw';m.DAYS=m.DATA/'days';m.WEB=Path(t)/'web/data';m.DAYS.mkdir(parents=True)
            dates=pd.bdate_range(end='2026-11-30',periods=520).strftime('%Y%m%d').tolist();aux={};credit={}
            for i,d in enumerate(dates):
                rows=[]
                for j in range(4):
                    market='KOSPI' if j<2 else 'KOSDAQ';code=f'{j+1:05d}0';p=1000*(1+(.002+j*.0007))**i;prev=p/(1+.002+j*.0007);rows.append({'key':market+':'+code,'market':market,'code':code,'name':'테스트'+str(j),'board':'','close':p,'open':p*.995,'high':p*1.005,'low':p*.99,'volume':1000,'value':p*1000,'cap':p*10000,'shares':10000,'change':p-prev,'pct':(p/prev-1)*100})
                m.snapshot(d,rows);aux[d]={'kospi':3000+i,'vkospi':20+i*.01,'bond':1000+i*.01};credit[d]=50+np.sin(i/10)
            m.dump(m.DATA/'aux.json',aux);m.dump(m.DATA/'credit.json',credit);m.dump(m.DATA/'metadata.json',{'date':dates[-1],'items':{r['key']:{'kind':'보통주','group':'주권'} for r in rows}})
            # Add realistic alternating daily returns to ensure both advancing/declining volume denominator remains valid.
            try:
                m.build();d=m.load(m.WEB/'dashboard.json',{});self.assertEqual(d['total'],4);self.assertEqual(d['ranked'],4);self.assertEqual(d['sessions'],520);self.assertEqual(d['stocks'][0]['rs'],99);self.assertEqual(d['stocks'][-1]['rs'],1);self.assertIsNotNone(d['fear']);self.assertEqual(len(d['components']),8);self.assertEqual(len(list((m.WEB/'charts').glob('*.json'))),4)
                m.build();self.assertFalse(m.load(m.WEB/'dashboard.json',{})['comparison_ready'])
            finally:m.DATA,m.DAYS,m.WEB=old
if __name__=='__main__':unittest.main()
