"""Download the published AI4AY examples, verify checksums, and unpack locally."""
from pathlib import Path
import hashlib,json,os,tempfile,urllib.request,zipfile

ROOT=Path(__file__).resolve().parents[1]

def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def main():
    receipt=json.loads((ROOT/'examples/release.json').read_text(encoding='utf8'))
    archive=ROOT/'examples'/receipt['filename'];folder=archive.with_suffix('')
    if not archive.exists():
        print(f'Downloading {receipt["filename"]} ({receipt["bytes"]/1024**2:.1f} MiB)',flush=True)
        request=urllib.request.Request(receipt['url'],headers={'User-Agent':'AI4AY'})
        temporary=archive.with_suffix('.download')
        try:
            with urllib.request.urlopen(request,timeout=60) as response,temporary.open('wb') as out:
                received=0;reported=0
                while chunk:=response.read(1024*1024):
                    out.write(chunk);received+=len(chunk)
                    if received-reported>=16*1024**2:
                        print(f'{received/1024**2:.0f} / {receipt["bytes"]/1024**2:.0f} MiB',flush=True);reported=received
            if sha256(temporary)!=receipt['sha256']:raise ValueError('Archive checksum mismatch')
            os.replace(temporary,archive)
        finally:temporary.unlink(missing_ok=True)
    if sha256(archive)!=receipt['sha256']:raise ValueError('Archive checksum mismatch')
    if folder.exists():
        hashes=json.loads((folder/'SHA256SUMS.json').read_text(encoding='utf8'))
        if all((folder/n).is_file() and sha256(folder/n)==digest for n,digest in hashes.items()):
            print(folder/'index.html');return
        raise ValueError('Existing examples have changed; move them before downloading a fresh copy')
    with tempfile.TemporaryDirectory(prefix='ai4ay-examples-',dir=archive.parent) as temp:
        target=Path(temp)
        with zipfile.ZipFile(archive) as z:
            if sum(p.file_size for p in z.infolist())>2*1024**3:raise ValueError('Unexpected archive size')
            hashes=json.loads(z.read('SHA256SUMS.json'))
            if len(z.namelist())!=len(set(z.namelist())) or set(z.namelist())!=set(hashes)|{'SHA256SUMS.json'}:raise ValueError('Unexpected archive contents')
            for name in z.namelist():
                if not (target/name).resolve().is_relative_to(target.resolve()):raise ValueError('Unsafe archive path')
            z.extractall(target)
        for name,digest in hashes.items():
            if sha256(target/name)!=digest:raise ValueError('File checksum mismatch: '+name)
        folder.mkdir()
        for path in target.iterdir():path.rename(folder/path.name)
    print(folder/'index.html')

if __name__=='__main__':main()
