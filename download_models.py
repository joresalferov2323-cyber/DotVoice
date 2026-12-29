from pathlib import Path
import hashlib, urllib.request, tarfile, zipfile, shutil, tempfile, argparse
ROOT=Path(__file__).resolve().parent
URL='https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-small-zipformer-ru-2024-09-18.tar.bz2'
HASHES={
'encoder.int8.onnx':'75653125bf3621d86a2b140ffd84a1c3b7610fc8cd49f2b6d70cf5786be0d085',
'decoder.onnx':'8537bd782f59c94b509ea501976942563e61d437373917a7736252b869e3bb2d',
'joiner.int8.onnx':'a93e0afc2c82e94d366157b4a8b5f4cba6973ddea8f36ac94010b430be7823f1',
'tokens.txt':'93bbbc0bae6b78c0bbb743d4aa9fded3bb5ff3aac5f0200e3a769a5a05e0fdf6',
'bpe.model':'c7a756aeb3550417d6b2ed3efde9a7aa3eea54787d4eac011e9cce6090c9c64a',
}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def download(url,p):
    with urllib.request.urlopen(url,timeout=60) as r,p.open('wb') as f:shutil.copyfileobj(r,f)
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--vosk',action='store_true',help='also install the optional Russian Vosk fallback')
    a=parser.parse_args()
    target=ROOT/'zipformer_model';target.mkdir(exist_ok=True)
    if not all((target/n).is_file() and sha(target/n)==h for n,h in HASHES.items()):
        with tempfile.TemporaryDirectory() as td:
            archive=Path(td)/'model.tar.bz2';download(URL,archive)
            with tarfile.open(archive,'r:bz2') as z:
                for n,h in HASHES.items():
                    members=[m for m in z.getmembers() if m.isfile() and Path(m.name).name==n]
                    if len(members)!=1:raise RuntimeError('unexpected model archive')
                    data=z.extractfile(members[0]).read()
                    if hashlib.sha256(data).hexdigest()!=h:raise RuntimeError(f'hash mismatch: {n}')
                    (target/n).write_bytes(data)
    if a.vosk:
        with tempfile.TemporaryDirectory() as td:
            archive=Path(td)/'vosk.zip'
            download('https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip',archive)
            if sha(archive)!='961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4':raise RuntimeError('Vosk archive hash mismatch')
            with zipfile.ZipFile(archive) as z:
                for item in z.infolist():
                    name=Path(item.filename)
                    if name.is_absolute() or '..' in name.parts or not name.parts or name.parts[0]!='vosk-model-small-ru-0.22':raise RuntimeError('unexpected path')
                    if not item.is_dir():
                        dest=ROOT/name;dest.parent.mkdir(parents=True,exist_ok=True)
                        with z.open(item) as f,dest.open('wb') as out:shutil.copyfileobj(f,out)
    print('Models ready')
if __name__=='__main__':main()
