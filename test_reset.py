import unittest
from unittest.mock import patch
import manager as m

class ResetTests(unittest.TestCase):
    def setUp(self):
        self.start=int(m.dt.datetime(2026,12,13,12,tzinfo=m.local(0).tzinfo).timestamp())
        self.db={'logs':[], **{n:dict(on=True) for n in ('Codex','Codex2')}}
        for mock in (patch.object(m,'state',self.db),patch.object(m,'save'),
                     patch.object(m,'work'),patch.dict(m.os.environ,{},clear=True)):
            mock.start()
            self.addCleanup(mock.stop)
        m.work.iterdir.return_value=[]
        send=patch.object(m,'send',return_value=True)
        self.send=send.start()
        self.addCleanup(send.stop)

    def sample(self,n,seconds,used=0,reset=None,weekly=10):
        t=self.start+seconds
        if reset is None:reset=t+18000
        with patch.object(m,'now',return_value=t),patch.object(m,'check',return_value=(used,reset,weekly,None)):
            return m.tick(n)

    def test_usage_hours_kst(self):
        opening=self.start-3600
        for name in ('Claude','Codex','Codex2'):
            self.db[name]={'on':True}
            for offset in (-21601,-21600,-1,0,43200):
                with self.subTest(name=name,offset=offset), patch.object(m,'now',return_value=opening+offset), patch.object(m,'check',return_value=(1,opening+86400,10,None)) as check:
                    delay=m.tick(name)
                    if -21600<=offset<0:
                        check.assert_not_called()
                        self.assertEqual(delay,-offset)
                    else:
                        check.assert_called_once_with(name)
        self.send.assert_not_called()

    def test_two_accounts(self):
        for n in ('Codex','Codex2'):
            self.assertEqual(self.sample(n,-60,50,self.start),230)
            self.assertEqual(self.sample(n,170),10)
            self.assertTrue(self.db[n]['idle'])
            self.assertIsNone(self.db[n]['reset'])
            self.assertEqual(self.db[n]['lastReset'],self.start)
            self.assertEqual(self.sample(n,180),15)
            self.assertEqual(self.db[n]['attempt'],self.start+180)
            self.sample(n,195)
            self.sample(n,495)
        self.assertEqual([c.args[0] for c in self.send.call_args_list],['Codex','Codex2'])

    def test_fixed_even_if_rounded_zero(self):
        self.db['Codex']['lastReset']=self.start-500
        self.assertEqual(self.sample('Codex',0),10)
        self.sample('Codex',10,reset=self.start+18000)
        self.assertFalse(self.db['Codex']['idle'])
        self.assertEqual(self.db['Codex']['reset'],self.start+18000)
        self.send.assert_not_called()

    def test_migrate_and_recheck(self):
        self.db['Codex']['lastReset']=self.start+17900
        self.sample('Codex',0)
        self.sample('Codex',10)
        self.assertEqual(self.db['Codex']['lastReset'],self.start)
        self.sample('Codex',180)
        self.send.assert_not_called()
        self.sample('Codex',190,1)
        self.send.assert_not_called()

    def test_no_send(self):
        for t in (-7200,-7190,39600,39610):
            self.sample('Codex',t)
        for t in (0,10,300,310):
            self.sample('Codex2',t,weekly=100)
        self.send.assert_not_called()

if __name__=='__main__':unittest.main()
