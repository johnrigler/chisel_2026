import datetime
import json
from pathlib import Path
import tempfile
import unittest

from refresh_archive_indexes import merge_curated

TXID = 'a' * 64
STAMP = int(datetime.datetime(2026,9,10,tzinfo=datetime.timezone.utc).timestamp())
RAW = f'data/transactions/ecash/966/966139/{TXID}.json'
SELECTED = 'data/index/selected/ecash.json'

class CuratedSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.groups = {('ecash',TXID): [RAW]}
        self.row = {'coin':'ecash','ticker':'XEC','txid':TXID,'rawPath':RAW.removeprefix('data/'),
                    'summary':{'coin':'ecash','txid':TXID,'blockTime':STAMP,'blockHeight':966139,
                               'title':'A public message'}}
        self.write(RAW, {'txid':TXID,'txidVerified':True,'blockTime':STAMP,'blockHeight':966139})
        self.write(SELECTED, {'schema':'chisel-curated-portal-selection-v1','transactions':[self.row]})

    def write(self, path, obj):
        p = self.root/path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj))

    def test_only_explicit_curated_record_and_idempotence(self):
        other = {'coin':'bsv','txid':'b'*64,'summary':{'title':'Existing'}}
        rows = [other]
        self.assertEqual(merge_curated(self.root,[RAW,SELECTED],self.groups,rows,2026),1)
        self.assertEqual(rows,[other,self.row])
        self.assertEqual(merge_curated(self.root,[RAW,SELECTED],self.groups,rows,2026),0)
        self.assertEqual(len(rows),2)

    def test_untracked_selection_ignored(self):
        rows = []
        self.assertEqual(merge_curated(self.root,[RAW],self.groups,rows,2026),0)
        self.assertEqual(rows,[])

    def test_unpreserved_rejected(self):
        with self.assertRaises(ValueError):
            merge_curated(self.root,[RAW,SELECTED],{},[],2026)

    def test_wrong_height_rejected(self):
        self.write(RAW, {'txid':TXID,'txidVerified':True,'blockTime':STAMP,'blockHeight':1})
        with self.assertRaises(ValueError):
            merge_curated(self.root,[RAW,SELECTED],self.groups,[],2026)

    def test_existing_row_enriched_preserving_other_metadata(self):
        rows=[{'coin':'ecash','txid':TXID,'extra':'keep','summary':{'other':'keep'}}]
        self.assertEqual(merge_curated(self.root,[RAW,SELECTED],self.groups,rows,2026),1)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['extra'],'keep')
        self.assertEqual(rows[0]['summary']['other'],'keep')
        self.assertEqual(rows[0]['summary']['title'],'A public message')

if __name__=='__main__':
    unittest.main()
