import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from normalize_archive_paths import normalize

class Tests(unittest.TestCase):
    def test_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"chisel_2026"
            root.mkdir()
            def git(*args):
                subprocess.run(["git","-C",str(root),*args],check=True,stdout=subprocess.DEVNULL)
            git("init","-q")
            git("config","user.name","Test")
            git("config","user.email","test@example.invalid")
            txid="a"*64
            cases=[
                ("bitcoin/2026-W33/962050/aa","bitcoin/962/962050",962050),
                ("bsv/2026/aa","bsv/976/976367",976367),
                ("mvc/203248","mvc/203/203248",203248),
                ("evm/137/97514023/aa","evm/137/97514/97514023",97514023),
            ]
            rows=[]
            for old,new,h in cases:
                rel="transactions/"+old+"/"+txid+".json"
                p=root/"data"/rel
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(json.dumps({"txid":txid,"blockHeight":h}))
                rows.append({"rawPath":rel})
            index=root/"data/index/portal.index.json"
            index.parent.mkdir(parents=True)
            index.write_text(json.dumps({"transactions":rows}))
            git("add",".")
            git("commit","-qm","fixture")
            self.assertEqual(normalize(root)["moves"],4)
            self.assertEqual(normalize(root,True)["moves"],4)
            for old,new,h in cases:
                self.assertFalse((root/"data/transactions"/old/(txid+".json")).exists())
                self.assertEqual(json.loads((root/"data/transactions"/new/(txid+".json")).read_text())["blockHeight"],h)
            self.assertEqual([r["rawPath"] for r in json.loads(index.read_text())["transactions"]],
                             ["transactions/"+new+"/"+txid+".json" for old,new,h in cases])
            git("add","-A")
            self.assertEqual(normalize(root)["moves"],0)

if __name__=="__main__":
    unittest.main()
