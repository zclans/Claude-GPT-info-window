import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import manager as m

class HistoryTests(unittest.TestCase):
    def test_retention(self):
        now=2000000000
        cutoff=now-90*86400
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'usage_history.sqlite'
            with patch.object(m,'history_path',path),patch.object(m,'now',return_value=now-300):
                def sample(t):
                    return {'checked':t,'used':17,'weekly':42,'reset':None,'weeklyReset':t+400}
                m.record_usage([('Claude',sample(t)) for t in (cutoff-1,cutoff,cutoff+1)])
                with patch.object(m,'now',return_value=now):
                    m.record_usage([])
                    m.record_usage([('Codex',sample(cutoff-1))])
                    with closing(sqlite3.connect(path)) as db:
                        self.assertEqual(db.execute('select checked_at from usage_history').fetchall(),[(cutoff+1,)])

    def test_only_successful_checks(self):
        now=2000000000
        names=['Claude','Codex','Codex2']
        state={n:{'on':True} for n in names}
        state['logs']=[]
        with tempfile.TemporaryDirectory() as folder, patch.object(m,'history_path',Path(folder)/'history.sqlite'), \
             patch.object(m,'now',return_value=now),patch.object(m,'state',state),patch.object(m,'names',names), \
             patch.object(m,'save'),patch.object(m,'history_enabled',True),patch.object(m,'check',return_value=(12,now+123,34,now+456)) as lookup:
            for n in names:m.tick(n)
            m.report('Codex','status only')
            m.maintain_history()
            lookup.side_effect=RuntimeError()
            with self.assertRaises(RuntimeError):m.tick('Codex2')
            state['Claude']['on']=False
            m.tick('Claude')
            with closing(sqlite3.connect(m.history_path)) as db:
                rows=db.execute('select * from usage_history order by service').fetchall()
                self.assertEqual(rows,[(now,n,12,34,now+123,now+456) for n in names])

if __name__=='__main__':unittest.main()
