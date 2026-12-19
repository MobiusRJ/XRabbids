"""Small shader-contract tests; no game files, GPU or installation required."""
import hashlib,pathlib,struct,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'reference-tools'))
import prepare_shaders as p
import pack_shader_cache as pack
class Contract(unittest.TestCase):
 def test_seed_hash_and_fixed_record(self):
  c=bytearray(0x838);c[:4]=bytes.fromhex('34127698');struct.pack_into('<I',c,0x20,len(c));code=bytes(range(128));struct.pack_into('<II',c,0x700,96,len(code));old=p.programs;p.programs=lambda *_: iter([('k','vs','synthetic',bytes(c),code)])
  try:
   with tempfile.TemporaryDirectory() as d:
    result=p.write_seeds('unused',d);f=(pathlib.Path(d)/'seed-programs.bin').read_bytes();a=(pathlib.Path(d)/'seed-answers.bin').read_bytes();self.assertEqual(result['programs'],1);self.assertEqual(f[:8],b'TOTKSPRG');stage,n,c1=struct.unpack_from('<III',f,16);ctl=f[60:60+0x880];body=f[60+0x880:];expected=p.code_hash(stage,c,code,n,code[96:]);self.assertEqual(f[28:60],expected);self.assertEqual(ctl[:0x838],c);self.assertEqual(ctl[0x838:],bytes(0x48));self.assertEqual(body,code+code[96:]);self.assertEqual(a[20:52],expected)
    changed=bytearray(ctl);changed[0x838:]=bytes([0xa5])*0x48;self.assertEqual(p.code_hash(stage,changed,code,n,code[96:]),expected);changed[0x80]^=1;self.assertNotEqual(p.code_hash(stage,changed,code,n,code[96:]),expected)
    long_control=bytearray(0x880);struct.pack_into('<I',long_control,0x20,0x880)
    legacy=hashlib.sha256(struct.pack('<I',stage)+long_control+struct.pack('<Q',n)+code+struct.pack('<I',len(code[96:]))+code[96:]).digest()
    self.assertEqual(p.code_hash(stage,long_control,code,n,code[96:]),legacy)
  finally:p.programs=old
 def test_pack_resume(self):
  with tempfile.TemporaryDirectory() as d:
   d=pathlib.Path(d);name='ab'*32;(d/(name+'.spv')).write_bytes(b'\x03\x02\x23\x07');n,new,bad,size=pack.pack(d,keep=False,read_workers=1);self.assertEqual((n,new,bad),(1,1,0));self.assertFalse((d/(name+'.spv')).exists());self.assertEqual(len(pack.read_pack(d/'shader-cache.pack')),1);self.assertEqual(pack.pack(d,keep=False,read_workers=1)[1],0)
if __name__=='__main__':unittest.main()
