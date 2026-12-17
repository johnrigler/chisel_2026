
import unittest
from relocate_v2_catalog_2026 import index_map,migrate
from copy import deepcopy
class TestRows(unittest.TestCase):
 def test_five_coins_preserve_format(self):
  rows=[];groups={}
  for coin,physical,chain,height,fmt in (
      ('mvc','mvc',0,202198,'json'),('bsv','bsv',0,976666,'tx'),('bitcoin','bitcoin',0,979000,'json'),('ecash','xec',0,966139,'json'),('evm','evm',137,98415976,'json')):
   ident='ab'*32
   old='transactions/'+coin+('/'+str(chain) if chain else '')+f'/legacy/{height}/{ident}.{fmt}'
   target=physical+('/'+str(chain) if chain else '')+f'/{height//1000}/{height}/{ident}.{fmt}'
   groups[target]=[['data/'+old,'100644','a'*40]]
   rows.append(dict(coin=coin,chainId=chain,txid='0x'+ident if chain else ident,rawPath=old,summary=dict(blockHeight=height,title='Original')))
  r=index_map(dict(year=2026,schema='chisel-archive-v2-relocation-plan-v1',issues={},groups=groups))
  self.assertEqual(migrate(rows,r),5)
  self.assertEqual([x['rawPath'] for x in rows],list(groups))
  self.assertTrue(all(x['archivePathBase']=='root' and x['summary']['title']=='Original' for x in rows))
 def test_invalid_path_or_wrong_hash(self):
  x=dict(coin='bsv',txid='ab'*32,rawPath='transactions/bsv/0/0/'+'ab'*32+'.json',summary=dict(blockHeight=0))
  wrong='bsv/0/0/'+'cd'*32+'.json'
  with self.assertRaises(ValueError):migrate([x],{'data/'+x['rawPath']:wrong})
  with self.assertRaises(ValueError):migrate([{**x,'rawPath':'../../escape'}],{})
